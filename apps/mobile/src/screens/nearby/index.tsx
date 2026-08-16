import { router } from 'expo-router';
import { useMemo, useState } from 'react';
import { ActivityIndicator, Platform, Pressable, ScrollView, TextInput, View } from 'react-native';

import { ArrivalRow } from '@/components/arrival-row';
import { Icon } from '@/components/icon';
import { MoreLink } from '@/components/more-link';
import { JourneyAlertButton } from '@/components/journey-alert-button';
import { JourneyQuickReportActions } from '@/components/journey-quick-report-actions';
import { OfflineDataNotice } from '@/components/offline-data-notice';
import { ErrorState, LoadingState } from '@/components/screen-state';
import { SectionCard } from '@/components/section-card';
import { Text } from '@/components/text';
import { modeCopy } from '@/content/he';
import { arrivalWithoutLiveEvidence, useOnlineStatus } from '@/hooks/use-connectivity';
import {
  useActiveReportCandidates,
  useNearby,
  useStopSearch,
} from '@/hooks/use-transit-data';
import { useFavoriteStops } from '@/hooks/use-favorite-stops';
import { usePassengerLocation } from '@/location/passenger-location';
import { activeReportsByJourney } from '@/reporting/active-report-candidates';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';
import { formatDistance } from '@/utils/format';

export function NearbyScreen() {
  const [stopSearchTerm, setStopSearchTerm] = useState('');
  const passengerLocation = usePassengerLocation();
  const query = useNearby(passengerLocation.coordinate);
  const stopSearch = useStopSearch(stopSearchTerm);
  const favorites = useFavoriteStops();
  const online = useOnlineStatus();
  const visibleJourneyPointIds = useMemo(
    () => query.data?.flatMap((point) => (
      point.arrivals.map((arrival) => arrival.journeyPointId)
    )) ?? [],
    [query.data],
  );
  const activeReports = useActiveReportCandidates(
    online ? visibleJourneyPointIds : [],
  );
  const activeReportsByJourneyPoint = useMemo(
    () => activeReportsByJourney(online ? activeReports.data : undefined),
    [activeReports.data, online],
  );
  const normalizedStopSearch = stopSearchTerm.trim().replace(/\s+/g, ' ');
  return (
    <ScrollView
      contentInsetAdjustmentBehavior="automatic"
      keyboardShouldPersistTaps="handled"
      contentContainerStyle={{ padding: 18, paddingTop: Platform.OS === 'web' ? 82 : 18, paddingBottom: 40, gap: 16 }}>
      <View style={{ backgroundColor: colors.primarySoft, padding: 14, borderRadius: 18, borderCurve: 'continuous' }}>
        <Text selectable style={{ color: colors.primary, lineHeight: 20, textAlign: 'right' }}>
          כל זמן מסומן לפי מקור. “לוח זמנים” אינו רכב שנצפה.
        </Text>
      </View>
      <SectionCard title="חיפוש תחנה בכל הארץ" eyebrow="לא דורש מיקום">
        <View style={{
          flexDirection: 'row-reverse',
          alignItems: 'center',
          gap: 10,
          backgroundColor: colors.elevated,
          borderColor: colors.separator,
          borderRadius: 15,
          borderCurve: 'continuous',
          borderWidth: 1,
          paddingHorizontal: 14,
        }}>
          <Icon name="search" size={18} color={colors.secondaryLabel} />
          <TextInput
            accessibilityLabel="חיפוש לפי שם תחנה, עיר או מספר תחנה"
            autoCorrect={false}
            onChangeText={setStopSearchTerm}
            placeholder="שם תחנה, עיר או מספר תחנה"
            placeholderTextColor={colors.secondaryLabel}
            returnKeyType="search"
            style={{
              color: colors.label,
              flex: 1,
              fontFamily: fonts.medium,
              fontSize: 16,
              minHeight: 50,
              textAlign: 'right',
              writingDirection: 'rtl',
            }}
            value={stopSearchTerm}
          />
        </View>
        <Text selectable style={{ color: colors.secondaryLabel, fontSize: 11, lineHeight: 17, textAlign: 'right' }}>
          החיפוש משתמש רק בקטלוג התחנות הציבורי. מיקום הנוסע אינו נשלח עם החיפוש.
        </Text>
        {stopSearch.isFetching && !stopSearch.data ? (
          <ActivityIndicator color={colors.primary} />
        ) : null}
        {stopSearch.error ? (
          <Text accessibilityRole="alert" selectable style={{ color: colors.red, textAlign: 'right' }}>
            {stopSearch.error.message}
          </Text>
        ) : null}
        {stopSearch.data?.results.map((point, index) => (
          <View key={point.id} style={{ gap: 8 }}>
            {index ? <View style={{ backgroundColor: colors.separator, height: 1 }} /> : null}
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={`פתיחת ${point.name} והיציאות הקרובות`}
              onPress={() => router.push({ pathname: '/stop/[pointId]', params: { pointId: point.id } })}
              style={({ pressed }) => ({ gap: 4, opacity: pressed ? 0.72 : 1, paddingVertical: 5 })}
            >
              <Text selectable style={{ color: colors.label, fontSize: 15, fontFamily: fonts.black, textAlign: 'right' }}>
                {point.name}
              </Text>
              <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right' }}>
                {Array.from(new Set([
                  point.secondaryName,
                  ...point.modes.map((mode) => modeCopy[mode]),
                ].filter((value): value is string => Boolean(value))))
                  .join(' · ')}
              </Text>
              <MoreLink size={12}>כל היציאות הקרובות</MoreLink>
            </Pressable>
          </View>
        ))}
        {normalizedStopSearch.length >= 2 && stopSearch.data && !stopSearch.data.results.length ? (
          <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 20, textAlign: 'right' }}>
            לא נמצאה תחנה מתאימה. נסו שם קצר יותר, עיר או מספר תחנה.
          </Text>
        ) : null}
        {stopSearch.data?.results.length ? (
          <Text selectable style={{ color: colors.secondaryLabel, fontSize: 10, textAlign: 'right' }}>
            מקור: {stopSearch.data.attribution}
          </Text>
        ) : null}
      </SectionCard>
      <Pressable
        accessibilityRole="button"
        disabled={passengerLocation.locating}
        onPress={() => void passengerLocation.locate()}
        style={{ alignSelf: 'flex-end', paddingVertical: 7, paddingHorizontal: 4 }}
      >
        <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 7 }}>
          <Icon name="nearby" size={17} color={colors.primary} />
          <Text style={{ color: colors.primary, fontSize: 14, fontFamily: fonts.bold }}>
            {passengerLocation.locating
              ? 'מאתרים את המיקום…'
              : passengerLocation.coordinate ? 'עדכון המיקום והתחנות' : 'הצגת תחנות לידי'}
          </Text>
        </View>
      </Pressable>
      {passengerLocation.message ? (
        <Text accessibilityRole="alert" selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right' }}>
          {passengerLocation.message}
        </Text>
      ) : null}
      <OfflineDataNotice
        online={online}
        updatedAt={Math.max(query.dataUpdatedAt, stopSearch.dataUpdatedAt) || undefined}
      />
      {!passengerLocation.coordinate && !passengerLocation.locating ? (
        <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right' }}>
          המיקום נדרש רק כדי לחשב אילו תחנות קרובות. הוא אינו נשמר כהיסטוריה.
        </Text>
      ) : null}
      {query.isLoading ? <LoadingState label="מאתרים תחנות ורכבות…" /> : null}
      {query.error && !query.data ? <ErrorState message={query.error.message} retry={() => void query.refetch()} /> : null}
      {query.data?.map((point) => (
        <SectionCard key={point.id} title={point.name} eyebrow={`${formatDistance(point.distanceMeters)} · ${point.secondaryName ?? ''}`}>
          <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={favorites.isFavorite(point.id) ? `הסרת ${point.name} מהמועדפים` : `שמירת ${point.name} במועדפים`}
              onPress={() => favorites.toggle(point)}
              style={({ pressed }) => ({
                flexDirection: 'row-reverse',
                alignItems: 'center',
                gap: 6,
                backgroundColor: favorites.isFavorite(point.id) ? colors.primarySoft : colors.elevated,
                borderColor: favorites.isFavorite(point.id) ? colors.primarySoft : colors.separator,
                borderRadius: 999,
                borderWidth: 1,
                paddingHorizontal: 12,
                paddingVertical: 8,
                opacity: pressed ? 0.72 : 1,
              })}
            >
              <Icon name="saved" size={13} color={colors.primary} />
              <Text style={{ color: colors.primary, fontFamily: fonts.bold, fontSize: 12 }}>
                {favorites.isFavorite(point.id) ? 'שמורה' : 'שמירת התחנה'}
              </Text>
            </Pressable>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={`פתיחת ${point.name} וכל היציאות הקרובות`}
              onPress={() => router.push({ pathname: '/stop/[pointId]', params: { pointId: point.id } })}
            >
              <MoreLink size={12}>פתיחת התחנה וכל היציאות</MoreLink>
            </Pressable>
          </View>
          <View style={{ gap: 2 }}>
            {point.arrivals.map((arrival, index) => {
              const displayArrival = arrivalWithoutLiveEvidence(arrival, online);
              return (
                <View key={arrival.id}>
                  {index ? <View style={{ height: 1, backgroundColor: colors.separator }} /> : null}
                  <ArrivalRow arrival={displayArrival} />
                  <JourneyQuickReportActions
                    activeReport={activeReportsByJourneyPoint.get(arrival.journeyPointId)}
                    arrival={arrival}
                    online={online}
                  />
                  <JourneyAlertButton arrival={arrival} online={online} />
                </View>
              );
            })}
          </View>
        </SectionCard>
      ))}
    </ScrollView>
  );
}
