import type { Coordinate, PlaceSearchItem, SavedPlace } from '@derech/contracts';
import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { ActivityIndicator, Platform, Pressable, ScrollView, TextInput, View } from 'react-native';

import { api } from '@/api/client';
import { Icon } from '@/components/icon';
import { PrimaryButton } from '@/components/primary-button';
import { Text } from '@/components/text';
import { TransitMap } from '@/components/transit-map/index';
import { TravelTimePicker } from '@/components/travel-time-picker';
import { useSavedPlaces } from '@/hooks/use-saved-places';
import { useStorage } from '@/hooks/use-storage';
import { usePlaceSearch } from '@/hooks/use-transit-data';
import { usePassengerLocation } from '@/location/passenger-location';
import { resultsParams } from '@/navigation/results-link';
import {
  buildTravelTimeRequest,
  initialTravelTime,
  travelTimeModeOptions,
  type TravelTimeMode,
} from '@/navigation/travel-time';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

const currentLocationLabel = 'המיקום שלי';
const fixtureDestination: Coordinate = { latitude: 32.0542, longitude: 34.7519 };

type Field = 'origin' | 'destination';

export function PlanScreen() {
  const params = useLocalSearchParams<{ focus?: Field }>();
  const passengerLocation = usePassengerLocation();
  const [origin, setOrigin] = useState(currentLocationLabel);
  const [originCoordinate, setOriginCoordinate] = useState<Coordinate | undefined>(passengerLocation.coordinate);
  const [destination, setDestination] = useState(api.localFixtureMode ? 'יפו העתיקה' : '');
  const [destinationCoordinate, setDestinationCoordinate] = useState<Coordinate | undefined>(
    api.localFixtureMode ? fixtureDestination : undefined,
  );
  const [originPlace, setOriginPlace] = useState<PlaceSearchItem>();
  const [destinationPlace, setDestinationPlace] = useState<PlaceSearchItem>();
  const [searchField, setSearchField] = useState<Field>(params.focus === 'origin' ? 'origin' : 'destination');
  const [submittedSearch, setSubmittedSearch] = useState<string>();
  const [travelTimeMode, setTravelTimeMode] = useState<TravelTimeMode>('now');
  const [travelTime, setTravelTime] = useState(initialTravelTime);
  const [travelTimeError, setTravelTimeError] = useState<string>();
  const [accessibilityPreference] = useStorage('settings.accessibility', false);
  const placeSearch = usePlaceSearch(submittedSearch);
  const savedPlaces = useSavedPlaces();
  const focusedPlace = searchField === 'origin' ? originPlace : destinationPlace;
  const ready = Boolean(originCoordinate && destinationCoordinate);

  function submitPlaceSearch(field: Field) {
    const query = field === 'origin' ? origin : destination;
    if (query.trim().length < 2 || (field === 'origin' && query === currentLocationLabel)) return;
    setSearchField(field);
    setSubmittedSearch(query);
  }

  function applyPlace(field: Field, label: string, coordinate?: Coordinate, place?: PlaceSearchItem) {
    if (field === 'origin') {
      setOrigin(label);
      setOriginCoordinate(coordinate);
      setOriginPlace(place);
    } else {
      setDestination(label);
      setDestinationCoordinate(coordinate);
      setDestinationPlace(place);
    }
  }

  function selectPlace(place: PlaceSearchItem) {
    applyPlace(searchField, place.label, place.coordinate, place);
    setSubmittedSearch(undefined);
  }

  function applySavedPlace(place: SavedPlace, field: Field) {
    applyPlace(field, place.label, place.coordinate, {
      id: place.id,
      label: place.label,
      address: place.address ?? place.label,
      coordinate: place.coordinate,
    });
    setSubmittedSearch(undefined);
  }

  async function selectCurrentLocation() {
    const located = await passengerLocation.locate();
    if (!located.ok) return;
    applyPlace('origin', currentLocationLabel, located.coordinate);
    setSubmittedSearch(undefined);
  }

  function swapEndpoints() {
    setOrigin(destination);
    setOriginCoordinate(destinationCoordinate);
    setOriginPlace(destinationPlace);
    setDestination(origin);
    setDestinationCoordinate(originCoordinate);
    setDestinationPlace(originPlace);
    setSubmittedSearch(undefined);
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
      params: resultsParams({
        origin: { label: origin, coordinate: originCoordinate },
        destination: { label: destination, coordinate: destinationCoordinate },
        departureAt: travelRequest.departureAt,
        arriveBy: travelRequest.arriveBy,
        accessible: accessibilityPreference,
      }),
    });
  }

  return (
    <ScrollView
      contentInsetAdjustmentBehavior="automatic"
      keyboardShouldPersistTaps="handled"
      contentContainerStyle={{ padding: 18, paddingTop: Platform.OS === 'web' ? 82 : 18, paddingBottom: 40, gap: 16 }}>
      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 10 }}>
        <View style={{
          flex: 1,
          backgroundColor: colors.surface,
          borderRadius: 20,
          borderCurve: 'continuous',
          paddingHorizontal: 16,
          paddingVertical: 4,
          boxShadow: '0 3px 18px rgba(31, 45, 37, 0.07)',
        }}>
          <EndpointField
            autoFocus={searchField === 'origin'}
            dotStyle={{ borderRadius: 99, backgroundColor: colors.primary }}
            label="נקודת מוצא"
            onChangeText={(value) => applyPlace('origin', value)}
            onFocus={() => setSearchField('origin')}
            onSubmit={() => submitPlaceSearch('origin')}
            placeholder="מאיפה יוצאים?"
            value={origin}
          />
          <View style={{ height: 1, backgroundColor: colors.separator }} />
          <EndpointField
            autoFocus={searchField === 'destination'}
            dotStyle={{ borderRadius: 3, backgroundColor: colors.red }}
            label="יעד"
            onChangeText={(value) => applyPlace('destination', value)}
            onFocus={() => setSearchField('destination')}
            onSubmit={() => submitPlaceSearch('destination')}
            placeholder="לאן נוסעים?"
            value={destination}
          />
        </View>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="החלפה בין נקודת המוצא ליעד"
          onPress={swapEndpoints}
          style={({ pressed }) => ({
            width: 46,
            height: 46,
            borderRadius: 99,
            alignItems: 'center',
            justifyContent: 'center',
            backgroundColor: colors.primarySoft,
            opacity: pressed ? 0.72 : 1,
          })}
        >
          <Icon name="swap" size={20} color={colors.primary} />
        </Pressable>
      </View>

      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 16, flexWrap: 'wrap' }}>
        <Pressable
          accessibilityRole="button"
          disabled={passengerLocation.locating}
          onPress={() => void selectCurrentLocation()}
          style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 6, paddingVertical: 5 }}
        >
          <Icon name="locate" size={15} color={colors.primary} />
          <Text style={{ color: colors.primary, fontSize: 14, fontFamily: fonts.bold }}>
            {passengerLocation.locating ? 'מאתרים את המיקום…' : 'שימוש במיקום הנוכחי'}
          </Text>
        </Pressable>
        {focusedPlace && !savedPlaces.isSaved(focusedPlace.id) ? (
          <Pressable
            accessibilityRole="button"
            onPress={() => savedPlaces.save(focusedPlace)}
            style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 6, paddingVertical: 5 }}
          >
            <Icon name="saved" size={14} color={colors.primary} />
            <Text style={{ color: colors.primary, fontFamily: fonts.bold, fontSize: 13 }}>
              שמירת {focusedPlace.label} כמקום
            </Text>
          </Pressable>
        ) : null}
      </View>
      {passengerLocation.message ? (
        <Text accessibilityRole="alert" selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right' }}>
          {passengerLocation.message}
        </Text>
      ) : null}

      {submittedSearch ? (
        <View style={{ backgroundColor: colors.surface, borderRadius: 20, borderCurve: 'continuous', padding: 16, gap: 10 }}>
          <Text selectable style={{ color: colors.label, fontFamily: fonts.black, textAlign: 'right' }}>
            {searchField === 'origin' ? 'בחירת נקודת מוצא' : 'בחירת יעד'}
          </Text>
          {placeSearch.isLoading ? <ActivityIndicator color={colors.primary} /> : null}
          {placeSearch.data?.results.map((place) => (
            <Pressable
              key={place.id}
              accessibilityRole="button"
              onPress={() => selectPlace(place)}
              style={({ pressed }) => ({
                borderTopWidth: 1,
                borderTopColor: colors.separator,
                paddingTop: 10,
                gap: 3,
                opacity: pressed ? 0.72 : 1,
              })}
            >
              <Text selectable style={{ color: colors.label, fontFamily: fonts.bold, textAlign: 'right' }}>{place.label}</Text>
              <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right' }}>{place.address}</Text>
            </Pressable>
          ))}
          {placeSearch.data && !placeSearch.data.results.length ? (
            <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right' }}>לא נמצאו תוצאות מתאימות בישראל</Text>
          ) : null}
          {placeSearch.error ? (
            <Text accessibilityRole="alert" selectable style={{ color: colors.red, textAlign: 'right' }}>{placeSearch.error.message}</Text>
          ) : null}
          {placeSearch.data ? (
            <Text selectable style={{ color: colors.secondaryLabel, fontSize: 10, textAlign: 'left' }}>
              נתוני מקומות: {placeSearch.data.attribution === 'Google Maps' ? 'מפות Google' : placeSearch.data.attribution}
            </Text>
          ) : null}
        </View>
      ) : null}

      {savedPlaces.places.length ? (
        <View style={{ gap: 10 }}>
          <Text selectable style={{ color: colors.label, fontSize: 17, fontFamily: fonts.black, textAlign: 'right' }}>מקומות שמורים</Text>
          {savedPlaces.places.slice(0, 5).map((place) => (
            <View
              key={place.id}
              style={{
                flexDirection: 'row-reverse',
                alignItems: 'center',
                gap: 8,
                backgroundColor: colors.surface,
                borderRadius: 16,
                borderCurve: 'continuous',
                paddingHorizontal: 14,
                paddingVertical: 10,
              }}
            >
              <Pressable
                accessibilityRole="button"
                accessibilityLabel={`בחירת ${place.label} כ${searchField === 'origin' ? 'נקודת מוצא' : 'יעד'}`}
                onPress={() => applySavedPlace(place, searchField)}
                style={{ flex: 1, paddingVertical: 4 }}
              >
                <Text selectable numberOfLines={1} style={{ color: colors.label, fontFamily: fonts.bold, textAlign: 'right' }}>{place.label}</Text>
              </Pressable>
              <Pressable accessibilityRole="button" accessibilityLabel={`${place.label} כנקודת מוצא`} onPress={() => applySavedPlace(place, 'origin')} style={{ padding: 6 }}>
                <Text style={{ color: colors.primary, fontSize: 12, fontFamily: fonts.bold }}>כמוצא</Text>
              </Pressable>
              <Pressable accessibilityRole="button" accessibilityLabel={`${place.label} כיעד`} onPress={() => applySavedPlace(place, 'destination')} style={{ padding: 6 }}>
                <Text style={{ color: colors.primary, fontSize: 12, fontFamily: fonts.bold }}>כיעד</Text>
              </Pressable>
              <Pressable accessibilityRole="button" accessibilityLabel={`מחיקת ${place.label}`} onPress={() => savedPlaces.remove(place.id)} style={{ padding: 6 }}>
                <Text style={{ color: colors.red, fontSize: 12, fontFamily: fonts.bold }}>מחיקה</Text>
              </Pressable>
            </View>
          ))}
        </View>
      ) : null}

      <TransitMap
        height={165}
        origin={originCoordinate}
        destination={destinationCoordinate}
        passenger={passengerLocation.coordinate}
        overlayTitle={ready ? 'המוצא והיעד מוכנים' : 'בחרו מוצא ויעד'}
        overlayDetail="המסלול יוצג לאחר החיפוש"
      />

      <View style={{ gap: 10 }}>
        <Text selectable style={{ color: colors.label, fontFamily: fonts.black, textAlign: 'right' }}>מתי רוצים לנסוע?</Text>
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
                  backgroundColor: selected ? colors.primary : colors.surface,
                  borderRadius: 999,
                  paddingHorizontal: 14,
                  paddingVertical: 9,
                  borderWidth: 1,
                  borderColor: selected ? colors.primary : colors.separator,
                }}
              >
                <Text style={{ color: selected ? colors.white : colors.primary, fontSize: 13, fontFamily: fonts.bold }}>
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
          <Text accessibilityRole="alert" selectable style={{ color: colors.red, fontFamily: fonts.bold, textAlign: 'right' }}>
            {travelTimeError}
          </Text>
        ) : null}
      </View>

      <PrimaryButton disabled={!ready} onPress={openResults}>מצאו מסלול אמין</PrimaryButton>
      <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
        אפשר לבחור מה חשוב במסלול — מהירות, החלפות, הליכה או נגישות — במסך התוצאות.
      </Text>
    </ScrollView>
  );
}

function EndpointField({
  autoFocus,
  dotStyle,
  label,
  onChangeText,
  onFocus,
  onSubmit,
  placeholder,
  value,
}: {
  autoFocus: boolean;
  dotStyle: { borderRadius: number; backgroundColor: string };
  label: string;
  onChangeText: (value: string) => void;
  onFocus: () => void;
  onSubmit: () => void;
  placeholder: string;
  value: string;
}) {
  return (
    <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 12 }}>
      <View style={{ width: 11, height: 11, ...dotStyle }} />
      <TextInput
        accessibilityLabel={label}
        autoFocus={autoFocus}
        onChangeText={onChangeText}
        onFocus={onFocus}
        onSubmitEditing={onSubmit}
        placeholder={placeholder}
        placeholderTextColor={colors.secondaryLabel}
        returnKeyType="search"
        style={{ flex: 1, minHeight: 52, color: colors.label, fontFamily: fonts.medium, fontSize: 17, textAlign: 'right', writingDirection: 'rtl' }}
        value={value}
      />
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={`חיפוש ${label}`}
        hitSlop={8}
        onPress={onSubmit}
        style={({ pressed }) => ({ padding: 8, opacity: pressed ? 0.6 : 1 })}
      >
        <Icon name="search" size={19} color={colors.primary} />
      </Pressable>
    </View>
  );
}
