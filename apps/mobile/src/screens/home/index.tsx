import type { Coordinate, PlaceSearchItem } from '@derech/contracts';
import { Link, router } from 'expo-router';
import { useState } from 'react';
import { ActivityIndicator, Platform, Pressable, ScrollView, Text, TextInput, View } from 'react-native';

import { api } from '@/api/client';
import { ArrivalRow } from '@/components/arrival-row';
import { OfflineDataNotice } from '@/components/offline-data-notice';
import { PrimaryButton } from '@/components/primary-button';
import { SectionCard } from '@/components/section-card';
import { TransitMap } from '@/components/transit-map/index';
import { arrivalWithoutLiveEvidence, useOnlineStatus } from '@/hooks/use-connectivity';
import { useNearby, usePlaceSearch } from '@/hooks/use-transit-data';
import { useFavoriteStops } from '@/hooks/use-favorite-stops';
import { usePassengerLocation } from '@/location/passenger-location';
import { colors } from '@/theme/colors';
import { formatDistance } from '@/utils/format';

const fixtureDestination: Coordinate = { latitude: 32.0542, longitude: 34.7519 };

export function HomeScreen() {
  const passengerLocation = usePassengerLocation();
  const [origin, setOrigin] = useState('המיקום שלי');
  const [originCoordinate, setOriginCoordinate] = useState<Coordinate | undefined>(passengerLocation.coordinate);
  const [destination, setDestination] = useState(api.fixtureMode ? 'יפו העתיקה' : '');
  const [destinationCoordinate, setDestinationCoordinate] = useState<Coordinate | undefined>(
    api.fixtureMode ? fixtureDestination : undefined,
  );
  const [searchField, setSearchField] = useState<'origin' | 'destination'>('destination');
  const [submittedSearch, setSubmittedSearch] = useState<string>();
  const nearby = useNearby(passengerLocation.coordinate);
  const placeSearch = usePlaceSearch(submittedSearch);
  const { favorites } = useFavoriteStops();
  const online = useOnlineStatus();
  const firstArrival = nearby.data?.[0]?.arrivals[0];

  function submitPlaceSearch(field: 'origin' | 'destination') {
    const query = field === 'origin' ? origin : destination;
    if (query.trim().length < 2 || (field === 'origin' && query === 'המיקום שלי')) return;
    setSearchField(field);
    setSubmittedSearch(query);
  }

  function selectPlace(place: PlaceSearchItem) {
    if (searchField === 'origin') {
      setOrigin(place.label);
      setOriginCoordinate(place.coordinate);
    } else {
      setDestination(place.label);
      setDestinationCoordinate(place.coordinate);
    }
    setSubmittedSearch(undefined);
  }

  async function selectCurrentLocation() {
    const located = await passengerLocation.locate();
    if (!located) return;
    setOrigin('המיקום שלי');
    setOriginCoordinate(located.coordinate);
    setSubmittedSearch(undefined);
  }

  function openResults() {
    if (!originCoordinate || !destinationCoordinate) return;
    router.push({
      pathname: '/results',
      params: {
        originLat: String(originCoordinate.latitude),
        originLon: String(originCoordinate.longitude),
        destinationLat: String(destinationCoordinate.latitude),
        destinationLon: String(destinationCoordinate.longitude),
        originLabel: origin,
        destinationLabel: destination,
      },
    });
  }

  return (
    <ScrollView
      contentInsetAdjustmentBehavior="automatic"
      keyboardShouldPersistTaps="handled"
      contentContainerStyle={{ padding: 18, paddingTop: Platform.OS === 'web' ? 82 : 18, paddingBottom: 40, gap: 18 }}>
      <View style={{ gap: 6 }}>
        <Text selectable style={{ color: colors.primary, fontSize: 13, fontWeight: '900', textAlign: 'right' }}>
          התחבורה הציבורית, עם הוכחות
        </Text>
        <Text selectable style={{ color: colors.label, fontSize: 29, lineHeight: 35, fontWeight: '900', textAlign: 'right' }}>
          לא רק מתי אמור להגיע.{`\n`}מה באמת קורה בדרך.
        </Text>
      </View>

      <OfflineDataNotice online={online} updatedAt={nearby.dataUpdatedAt || undefined} />

      <SectionCard>
        <View style={{ gap: 10 }}>
          <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 11 }}>
            <View style={{ width: 11, height: 11, borderRadius: 99, backgroundColor: colors.primary }} />
            <TextInput
              accessibilityLabel="נקודת מוצא"
              value={origin}
              onChangeText={(value) => {
                setOrigin(value);
                setOriginCoordinate(undefined);
              }}
              placeholder="מאיפה יוצאים?"
              placeholderTextColor={colors.secondaryLabel}
              returnKeyType="search"
              onSubmitEditing={() => submitPlaceSearch('origin')}
              style={{ flex: 1, minHeight: 48, color: colors.label, fontSize: 16, textAlign: 'right', writingDirection: 'rtl' }}
            />
            <Pressable accessibilityRole="button" onPress={() => submitPlaceSearch('origin')} style={{ padding: 8 }}>
              <Text style={{ color: colors.primary, fontWeight: '800' }}>חיפוש</Text>
            </Pressable>
          </View>
          <View style={{ height: 1, backgroundColor: colors.separator }} />
          <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 11 }}>
            <View style={{ width: 11, height: 11, borderRadius: 3, backgroundColor: colors.red }} />
            <TextInput
              accessibilityLabel="יעד"
              value={destination}
              onChangeText={(value) => {
                setDestination(value);
                setDestinationCoordinate(undefined);
              }}
              placeholder="לאן נוסעים?"
              placeholderTextColor={colors.secondaryLabel}
              returnKeyType="search"
              onSubmitEditing={() => submitPlaceSearch('destination')}
              style={{ flex: 1, minHeight: 48, color: colors.label, fontSize: 16, textAlign: 'right', writingDirection: 'rtl' }}
            />
            <Pressable accessibilityRole="button" onPress={() => submitPlaceSearch('destination')} style={{ padding: 8 }}>
              <Text style={{ color: colors.primary, fontWeight: '800' }}>חיפוש</Text>
            </Pressable>
          </View>
        </View>
        <Pressable
          accessibilityRole="button"
          disabled={passengerLocation.locating}
          onPress={() => void selectCurrentLocation()}
          style={{ alignSelf: 'flex-end', paddingVertical: 5 }}
        >
          <Text style={{ color: colors.primary, fontWeight: '800', textAlign: 'right' }}>
            {passengerLocation.locating ? 'מאתרים את המיקום…' : 'שימוש במיקום הנוכחי'}
          </Text>
        </Pressable>
        {passengerLocation.message ? (
          <Text accessibilityRole="alert" selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right' }}>
            {passengerLocation.message}
          </Text>
        ) : null}
        {submittedSearch ? (
          <View style={{ backgroundColor: colors.elevated, borderRadius: 16, padding: 12, gap: 9 }}>
            <Text selectable style={{ color: colors.label, fontWeight: '900', textAlign: 'right' }}>
              {searchField === 'origin' ? 'בחירת נקודת מוצא' : 'בחירת יעד'}
            </Text>
            {placeSearch.isLoading ? <ActivityIndicator color={colors.primary} /> : null}
            {placeSearch.data?.results.map((place) => (
              <Pressable
                key={place.id}
                accessibilityRole="button"
                onPress={() => selectPlace(place)}
                style={{ borderTopWidth: 1, borderTopColor: colors.separator, paddingTop: 9, gap: 3 }}
              >
                <Text selectable style={{ color: colors.label, fontWeight: '800', textAlign: 'right' }}>{place.label}</Text>
                <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right' }}>{place.address}</Text>
              </Pressable>
            ))}
            {placeSearch.data && !placeSearch.data.results.length ? (
              <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right' }}>לא נמצאו תוצאות מתאימות בישראל</Text>
            ) : null}
            {placeSearch.error ? (
              <Text selectable style={{ color: colors.red, textAlign: 'right' }}>{placeSearch.error.message}</Text>
            ) : null}
            {placeSearch.data ? (
              <Text selectable style={{ color: colors.secondaryLabel, fontSize: 10, textAlign: 'left' }}>
                נתוני מקומות: {placeSearch.data.attribution}
              </Text>
            ) : null}
          </View>
        ) : null}
        <PrimaryButton disabled={!originCoordinate || !destinationCoordinate} onPress={openResults}>מצאו מסלול אמין</PrimaryButton>
        <View style={{ flexDirection: 'row-reverse', gap: 8, flexWrap: 'wrap' }}>
          {['הכי מהיר', 'פחות החלפות', 'פחות הליכה', 'נגיש'].map((label) => (
            <View key={label} style={{ backgroundColor: colors.primarySoft, borderRadius: 999, paddingHorizontal: 11, paddingVertical: 7 }}>
              <Text style={{ color: colors.primary, fontSize: 12, fontWeight: '700' }}>{label}</Text>
            </View>
          ))}
        </View>
      </SectionCard>

      <TransitMap
        height={165}
        origin={originCoordinate}
        destination={destinationCoordinate}
        passenger={passengerLocation.coordinate}
        overlayTitle={originCoordinate && destinationCoordinate ? 'המוצא והיעד מוכנים' : 'בחרו מוצא ויעד'}
        overlayDetail="המסלול יוצג לאחר החיפוש"
      />

      {firstArrival ? (
        <SectionCard title="היציאה הקרובה אליך" eyebrow={nearby.data?.[0] ? formatDistance(nearby.data[0].distanceMeters) : undefined}>
          <ArrivalRow arrival={arrivalWithoutLiveEvidence(firstArrival, online)} />
          <Link href="/(tabs)/(nearby)" asChild>
            <Pressable><Text style={{ color: colors.primary, fontWeight: '800', textAlign: 'right' }}>כל התחנות בסביבה ←</Text></Pressable>
          </Link>
        </SectionCard>
      ) : null}

      {favorites.length ? (
        <SectionCard title="תחנות שמורות" eyebrow="נשמרות רק במכשיר שלך">
          {favorites.slice(0, 4).map((favorite, index) => (
            <View key={favorite.id} style={{ gap: 4 }}>
              {index ? <View style={{ height: 1, backgroundColor: colors.separator }} /> : null}
              <Text selectable style={{ color: colors.label, fontWeight: '800', textAlign: 'right' }}>
                {favorite.name}
              </Text>
              {favorite.secondaryName ? (
                <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right' }}>
                  {favorite.secondaryName}
                </Text>
              ) : null}
            </View>
          ))}
          <Link href="/(tabs)/(nearby)" asChild>
            <Pressable>
              <Text style={{ color: colors.primary, fontWeight: '800', textAlign: 'right' }}>
                פתיחת התחנות בסביבה
              </Text>
            </Pressable>
          </Link>
        </SectionCard>
      ) : null}

      <SectionCard eyebrow="שקיפות מובנית">
        <Text selectable style={{ color: colors.label, fontSize: 16, lineHeight: 24, textAlign: 'right' }}>
          זמן ירוק אינו הבטחה. בכל שורה נראה אם הרכב זוהה, מתי התקבל האות האחרון ומה נוסעים אחרים ראו.
        </Text>
        <Link href="/settings" asChild>
          <Pressable><Text style={{ color: colors.primary, fontWeight: '800', textAlign: 'right' }}>איך אנחנו קובעים אמינות?</Text></Pressable>
        </Link>
      </SectionCard>
    </ScrollView>
  );
}
