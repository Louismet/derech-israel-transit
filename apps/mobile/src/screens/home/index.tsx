import type { Coordinate, ItineraryPreference, PlaceSearchItem, SavedJourney, SavedPlace } from '@derech/contracts';
import { Link, router, useLocalSearchParams } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Platform, Pressable, ScrollView, Text, TextInput, View } from 'react-native';

import { api } from '@/api/client';
import { ArrivalRow } from '@/components/arrival-row';
import { OfflineDataNotice } from '@/components/offline-data-notice';
import { PrimaryButton } from '@/components/primary-button';
import { SectionCard } from '@/components/section-card';
import { TransitMap } from '@/components/transit-map/index';
import { TravelTimePicker } from '@/components/travel-time-picker';
import { arrivalWithoutLiveEvidence, useOnlineStatus } from '@/hooks/use-connectivity';
import { useActiveJourney } from '@/hooks/use-active-journey';
import { useNearby, usePlaceSearch } from '@/hooks/use-transit-data';
import { useFavoriteStops } from '@/hooks/use-favorite-stops';
import { useFavoriteLines } from '@/hooks/use-favorite-lines';
import { useSavedJourneys } from '@/hooks/use-saved-journeys';
import { useSavedPlaces } from '@/hooks/use-saved-places';
import { useStorage } from '@/hooks/use-storage';
import { usePassengerLocation } from '@/location/passenger-location';
import { routePreferenceOptions } from '@/navigation/route-preferences';
import {
  buildTravelTimeRequest,
  initialTravelTime,
  travelTimeModeOptions,
  type TravelTimeMode,
} from '@/navigation/travel-time';
import { cancelSavedJourneyReminders } from '@/notifications/saved-journey-reminders';
import { formatWeekdays, nextIsraeliOccurrence } from '@/saved/journey-schedule';
import { colors } from '@/theme/colors';
import { formatClock, formatDistance } from '@/utils/format';

const fixtureDestination: Coordinate = { latitude: 32.0542, longitude: 34.7519 };

export function HomeScreen() {
  const params = useLocalSearchParams<{ savedJourneyRef?: string }>();
  const handledSavedJourneyRef = useRef<string | undefined>(undefined);
  const passengerLocation = usePassengerLocation();
  const activeJourney = useActiveJourney();
  const [origin, setOrigin] = useState('המיקום שלי');
  const [originCoordinate, setOriginCoordinate] = useState<Coordinate | undefined>(passengerLocation.coordinate);
  const [destination, setDestination] = useState(api.localFixtureMode ? 'יפו העתיקה' : '');
  const [destinationCoordinate, setDestinationCoordinate] = useState<Coordinate | undefined>(
    api.localFixtureMode ? fixtureDestination : undefined,
  );
  const [originPlace, setOriginPlace] = useState<PlaceSearchItem>();
  const [destinationPlace, setDestinationPlace] = useState<PlaceSearchItem>();
  const [searchField, setSearchField] = useState<'origin' | 'destination'>('destination');
  const [submittedSearch, setSubmittedSearch] = useState<string>();
  const [routePreference, setRoutePreference] = useState<ItineraryPreference>('recommended');
  const [travelTimeMode, setTravelTimeMode] = useState<TravelTimeMode>('now');
  const [travelTime, setTravelTime] = useState(initialTravelTime);
  const [travelTimeError, setTravelTimeError] = useState<string>();
  const [accessibilityPreference] = useStorage('settings.accessibility', false);
  const nearby = useNearby(passengerLocation.coordinate);
  const placeSearch = usePlaceSearch(submittedSearch);
  const { favorites } = useFavoriteStops();
  const favoriteLines = useFavoriteLines();
  const savedPlaces = useSavedPlaces();
  const savedJourneys = useSavedJourneys();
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
      setOriginPlace(place);
    } else {
      setDestination(place.label);
      setDestinationCoordinate(place.coordinate);
      setDestinationPlace(place);
    }
    setSubmittedSearch(undefined);
  }

  async function selectCurrentLocation() {
    const located = await passengerLocation.locate();
    if (!located.ok) return;
    setOrigin('המיקום שלי');
    setOriginCoordinate(located.coordinate);
    setOriginPlace(undefined);
    setSubmittedSearch(undefined);
  }

  function applySavedPlace(place: SavedPlace, field: 'origin' | 'destination') {
    const item: PlaceSearchItem = {
      id: place.id,
      label: place.label,
      address: place.address ?? place.label,
      coordinate: place.coordinate,
    };
    if (field === 'origin') {
      setOrigin(place.label);
      setOriginCoordinate(place.coordinate);
      setOriginPlace(item);
    } else {
      setDestination(place.label);
      setDestinationCoordinate(place.coordinate);
      setDestinationPlace(item);
    }
    setSubmittedSearch(undefined);
  }

  function openSavedJourney(journey: SavedJourney) {
    const departure = nextIsraeliOccurrence(journey.weekdays, journey.departureTime);
    if (!departure) return;
    router.push({
      pathname: '/results',
      params: {
        originLat: String(journey.origin.coordinate.latitude),
        originLon: String(journey.origin.coordinate.longitude),
        destinationLat: String(journey.destination.coordinate.latitude),
        destinationLon: String(journey.destination.coordinate.longitude),
        originLabel: journey.origin.label,
        destinationLabel: journey.destination.label,
        departureAt: departure.toISOString(),
        arriveBy: String(journey.arriveBy ?? false),
        accessible: String(journey.accessible),
        preference: journey.preference ?? 'recommended',
      },
    });
  }

  useEffect(() => {
    const reference = params.savedJourneyRef;
    if (!reference || handledSavedJourneyRef.current === reference) return;
    handledSavedJourneyRef.current = reference;
    const journey = savedJourneys.journeys.find(
      (candidate) => candidate.notificationReference === reference,
    );
    if (!journey) return;
    const departure = nextIsraeliOccurrence(journey.weekdays, journey.departureTime);
    if (!departure) return;
    router.replace({
      pathname: '/results',
      params: {
        originLat: String(journey.origin.coordinate.latitude),
        originLon: String(journey.origin.coordinate.longitude),
        destinationLat: String(journey.destination.coordinate.latitude),
        destinationLon: String(journey.destination.coordinate.longitude),
        originLabel: journey.origin.label,
        destinationLabel: journey.destination.label,
        departureAt: departure.toISOString(),
        arriveBy: String(journey.arriveBy ?? false),
        accessible: String(journey.accessible),
        preference: journey.preference ?? 'recommended',
      },
    });
  }, [params.savedJourneyRef, savedJourneys.journeys]);

  async function removeSavedJourney(journey: SavedJourney) {
    await cancelSavedJourneyReminders(journey.reminderNotificationIds);
    savedJourneys.remove(journey.id);
  }

  function openResults() {
    if (!originCoordinate || !destinationCoordinate) return;
    const travelRequest = buildTravelTimeRequest(travelTimeMode, travelTime);
    if (travelRequest.error) {
      setTravelTimeError(travelRequest.error);
      return;
    }
    setTravelTimeError(undefined);
    router.push({
      pathname: '/results',
      params: {
        originLat: String(originCoordinate.latitude),
        originLon: String(originCoordinate.longitude),
        destinationLat: String(destinationCoordinate.latitude),
        destinationLon: String(destinationCoordinate.longitude),
        originLabel: origin,
        destinationLabel: destination,
        departureAt: travelRequest.departureAt,
        arriveBy: String(travelRequest.arriveBy ?? false),
        preference: routePreference,
        accessible: String(accessibilityPreference || routePreference === 'accessible'),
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

      <Link href="/service-alerts" asChild>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="פתיחת שיבושים ועדכונים רשמיים"
          style={({ pressed }) => ({
            backgroundColor: colors.blueSoft,
            borderRadius: 20,
            borderCurve: 'continuous',
            padding: 16,
            gap: 5,
            opacity: pressed ? 0.82 : 1,
          })}
        >
          <Text style={{ color: colors.blue, fontSize: 17, fontWeight: '900', textAlign: 'right' }}>
            שיבושים ועדכונים רשמיים ←
          </Text>
          <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
            הודעות פעילות לכל הארץ, בנפרד מזמני אמת ומדיווחי נוסעים
          </Text>
        </Pressable>
      </Link>

      {activeJourney.snapshot ? (
        <SectionCard title="המשך הנסיעה" eyebrow="נשמרה רק במכשיר">
          <Text selectable style={{ color: colors.label, fontSize: 17, fontWeight: '900', textAlign: 'right' }}>
            {activeJourney.snapshot.originLabel} ← {activeJourney.snapshot.destinationLabel}
          </Text>
          <Text selectable style={{ color: colors.primary, fontWeight: '800', textAlign: 'right' }}>
            שלב {Math.min(activeJourney.currentStep + 1, activeJourney.snapshot.itinerary.legs.length)} מתוך {activeJourney.snapshot.itinerary.legs.length}
            {activeJourney.updatedAt ? ` · נשמרה ב־${formatClock(activeJourney.updatedAt)}` : ''}
          </Text>
          <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 19, textAlign: 'right' }}>
            המסלול השמור אינו כולל מיקום מדויק או מידע חי. כדי לבדוק עדכונים או לחשב מחדש, צריך לבחור שוב יעד עם חיבור לרשת.
          </Text>
          <PrimaryButton secondary onPress={() => router.push('/active-trip')}>
            המשך מהמקום שבו עצרתי
          </PrimaryButton>
        </SectionCard>
      ) : null}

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
                setOriginPlace(undefined);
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
                setDestinationPlace(undefined);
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
        {originPlace || destinationPlace ? (
          <View style={{ alignItems: 'flex-end', gap: 6 }}>
            {originPlace ? (
              <Pressable
                accessibilityRole="button"
                disabled={savedPlaces.isSaved(originPlace.id)}
                onPress={() => savedPlaces.save(originPlace)}
                style={{ paddingVertical: 4 }}
              >
                <Text style={{ color: colors.primary, fontWeight: '800', fontSize: 12, textAlign: 'right' }}>
                  {savedPlaces.isSaved(originPlace.id) ? 'נקודת המוצא שמורה' : `שמירת ${originPlace.label} כמקום`}
                </Text>
              </Pressable>
            ) : null}
            {destinationPlace ? (
              <Pressable
                accessibilityRole="button"
                disabled={savedPlaces.isSaved(destinationPlace.id)}
                onPress={() => savedPlaces.save(destinationPlace)}
                style={{ paddingVertical: 4 }}
              >
                <Text style={{ color: colors.primary, fontWeight: '800', fontSize: 12, textAlign: 'right' }}>
                  {savedPlaces.isSaved(destinationPlace.id) ? 'היעד שמור' : `שמירת ${destinationPlace.label} כמקום`}
                </Text>
              </Pressable>
            ) : null}
          </View>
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
                נתוני מקומות: {placeSearch.data.attribution === 'Google Maps' ? 'מפות Google' : placeSearch.data.attribution}
              </Text>
            ) : null}
          </View>
        ) : null}
        {savedPlaces.places.length ? (
          <View style={{ backgroundColor: colors.elevated, borderRadius: 16, padding: 12, gap: 10 }}>
            <Text selectable style={{ color: colors.label, fontWeight: '900', textAlign: 'right' }}>מקומות שמורים</Text>
            {savedPlaces.places.slice(0, 5).map((place) => (
              <View key={place.id} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8 }}>
                <Text selectable numberOfLines={1} style={{ flex: 1, color: colors.label, fontWeight: '800', textAlign: 'right' }}>{place.label}</Text>
                <Pressable accessibilityRole="button" onPress={() => applySavedPlace(place, 'origin')} style={{ padding: 6 }}>
                  <Text style={{ color: colors.primary, fontSize: 12, fontWeight: '800' }}>כמוצא</Text>
                </Pressable>
                <Pressable accessibilityRole="button" onPress={() => applySavedPlace(place, 'destination')} style={{ padding: 6 }}>
                  <Text style={{ color: colors.primary, fontSize: 12, fontWeight: '800' }}>כיעד</Text>
                </Pressable>
                <Pressable accessibilityRole="button" accessibilityLabel={`מחיקת ${place.label}`} onPress={() => savedPlaces.remove(place.id)} style={{ padding: 6 }}>
                  <Text style={{ color: colors.red, fontSize: 12, fontWeight: '800' }}>מחיקה</Text>
                </Pressable>
              </View>
            ))}
          </View>
        ) : null}
        <View style={{ gap: 8 }}>
          <Text selectable style={{ color: colors.label, fontWeight: '900', textAlign: 'right' }}>מתי רוצים לנסוע?</Text>
          <View accessibilityRole="radiogroup" style={{ flexDirection: 'row-reverse', gap: 8, flexWrap: 'wrap' }}>
            {travelTimeModeOptions.map((item) => {
              const selected = travelTimeMode === item.value;
              return (
                <Pressable
                  key={item.value}
                  accessibilityRole="radio"
                  aria-checked={selected}
                  accessibilityState={{ checked: selected }}
                  onPress={() => {
                    setTravelTimeMode(item.value);
                    setTravelTimeError(undefined);
                  }}
                  style={{
                    backgroundColor: selected ? colors.primary : colors.primarySoft,
                    borderRadius: 999,
                    paddingHorizontal: 11,
                    paddingVertical: 8,
                    borderWidth: 1,
                    borderColor: selected ? colors.primary : colors.separator,
                  }}
                >
                  <Text style={{ color: selected ? colors.white : colors.primary, fontSize: 12, fontWeight: '800' }}>
                    {item.label}
                  </Text>
                </Pressable>
              );
            })}
          </View>
          {travelTimeMode !== 'now' ? (
            <TravelTimePicker
              value={travelTime}
              onChange={(value) => {
                setTravelTime(value);
                setTravelTimeError(undefined);
              }}
            />
          ) : null}
          {travelTimeError ? (
            <Text accessibilityRole="alert" selectable style={{ color: colors.red, fontWeight: '800', textAlign: 'right' }}>
              {travelTimeError}
            </Text>
          ) : null}
        </View>
        <View accessibilityRole="radiogroup" style={{ flexDirection: 'row-reverse', gap: 8, flexWrap: 'wrap' }}>
          {routePreferenceOptions.map((item) => {
            const selected = routePreference === item.value;
            return (
              <Pressable
                key={item.value}
                accessibilityRole="radio"
                aria-checked={selected}
                accessibilityState={{ checked: selected }}
                onPress={() => setRoutePreference(item.value)}
                style={{
                  backgroundColor: selected ? colors.primary : colors.primarySoft,
                  borderRadius: 999,
                  paddingHorizontal: 11,
                  paddingVertical: 8,
                  borderWidth: 1,
                  borderColor: selected ? colors.primary : colors.separator,
                }}
              >
                <Text style={{ color: selected ? colors.white : colors.primary, fontSize: 12, fontWeight: '800' }}>
                  {item.label}
                </Text>
              </Pressable>
            );
          })}
        </View>
        {routePreference === 'accessible' ? (
          <Text selectable style={{ color: colors.amber, fontSize: 11, lineHeight: 16, textAlign: 'right' }}>
            נעדיף מסלולים עם נתוני נגישות טובים יותר. המידע הרשמי עשוי להיות חלקי, ולכן נציג את הציון ולא הבטחה.
          </Text>
        ) : null}
        <PrimaryButton disabled={!originCoordinate || !destinationCoordinate} onPress={openResults}>מצאו מסלול אמין</PrimaryButton>
      </SectionCard>

      <TransitMap
        height={165}
        origin={originCoordinate}
        destination={destinationCoordinate}
        passenger={passengerLocation.coordinate}
        overlayTitle={originCoordinate && destinationCoordinate ? 'המוצא והיעד מוכנים' : 'בחרו מוצא ויעד'}
        overlayDetail="המסלול יוצג לאחר החיפוש"
      />

      {savedJourneys.journeys.length ? (
        <SectionCard title="נסיעות קבועות" eyebrow="המסלול מחושב מחדש בכל פתיחה">
          {savedJourneys.journeys.map((journey, index) => {
            const departure = nextIsraeliOccurrence(journey.weekdays, journey.departureTime);
            return (
              <View key={journey.id} style={{ gap: 8 }}>
                {index ? <View style={{ height: 1, backgroundColor: colors.separator }} /> : null}
                <Pressable accessibilityRole="button" onPress={() => openSavedJourney(journey)} style={{ gap: 4, paddingVertical: 4 }}>
                  <Text selectable style={{ color: colors.label, fontWeight: '900', textAlign: 'right' }}>{journey.title}</Text>
                  <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right' }}>
                    {journey.origin.label} ← {journey.destination.label}
                  </Text>
                  <Text selectable style={{ color: colors.primary, fontSize: 12, fontWeight: '800', textAlign: 'right' }}>
                    {formatWeekdays(journey.weekdays)} · {journey.arriveBy ? 'הגעה עד' : 'יציאה'} {journey.departureTime}
                    {departure ? ` · ${journey.arriveBy ? 'שעת היעד הבאה' : 'היציאה הבאה'} ${formatClock(departure.toISOString())}` : ''}
                  </Text>
                </Pressable>
                <Pressable accessibilityRole="button" accessibilityLabel={`מחיקת הנסיעה ${journey.title}`} onPress={() => void removeSavedJourney(journey)} style={{ alignSelf: 'flex-end', paddingVertical: 4 }}>
                  <Text style={{ color: colors.red, fontSize: 12, fontWeight: '800' }}>מחיקת הנסיעה</Text>
                </Pressable>
              </View>
            );
          })}
        </SectionCard>
      ) : null}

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
              <Pressable
                accessibilityRole="button"
                accessibilityLabel={`פתיחת ${favorite.name} והיציאות הקרובות`}
                onPress={() => router.push({ pathname: '/stop/[pointId]', params: { pointId: favorite.id } })}
                style={{ gap: 4, paddingVertical: 5 }}
              >
                <Text selectable style={{ color: colors.label, fontWeight: '800', textAlign: 'right' }}>
                  {favorite.name}
                </Text>
                {favorite.secondaryName ? (
                  <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right' }}>
                    {favorite.secondaryName}
                  </Text>
                ) : null}
                <Text style={{ color: colors.primary, fontSize: 12, fontWeight: '800', textAlign: 'right' }}>
                  כל היציאות הקרובות ←
                </Text>
              </Pressable>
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

      {favoriteLines.lines.length ? (
        <SectionCard title="קווים שמורים" eyebrow="גישה מהירה למדדי האמינות">
          <View style={{ flexDirection: 'row-reverse', flexWrap: 'wrap', gap: 9 }}>
            {favoriteLines.lines.map((line) => (
              <Pressable
                key={line.id}
                accessibilityRole="button"
                onPress={() => router.push({ pathname: '/(tabs)/(reliability)', params: { routeId: line.id } })}
                style={{ backgroundColor: colors.primarySoft, borderRadius: 16, paddingHorizontal: 14, paddingVertical: 10, gap: 2 }}
              >
                <Text style={{ color: colors.primary, fontWeight: '900', textAlign: 'right' }}>קו {line.label}</Text>
                <Text style={{ color: colors.secondaryLabel, fontSize: 11, textAlign: 'right' }}>{line.operator}</Text>
              </Pressable>
            ))}
          </View>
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
