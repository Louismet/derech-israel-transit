import { router } from 'expo-router';
import { Platform, Pressable, ScrollView, Text, View } from 'react-native';

import { ArrivalRow } from '@/components/arrival-row';
import { JourneyAlertButton } from '@/components/journey-alert-button';
import { JourneyQuickReportActions } from '@/components/journey-quick-report-actions';
import { OfflineDataNotice } from '@/components/offline-data-notice';
import { ErrorState, LoadingState } from '@/components/screen-state';
import { SectionCard } from '@/components/section-card';
import { arrivalWithoutLiveEvidence, useOnlineStatus } from '@/hooks/use-connectivity';
import { useNearby } from '@/hooks/use-transit-data';
import { useFavoriteStops } from '@/hooks/use-favorite-stops';
import { usePassengerLocation } from '@/location/passenger-location';
import { colors } from '@/theme/colors';
import { formatDistance } from '@/utils/format';

export function NearbyScreen() {
  const passengerLocation = usePassengerLocation();
  const query = useNearby(passengerLocation.coordinate);
  const favorites = useFavoriteStops();
  const online = useOnlineStatus();
  return (
    <ScrollView
      contentInsetAdjustmentBehavior="automatic"
      contentContainerStyle={{ padding: 18, paddingTop: Platform.OS === 'web' ? 82 : 18, paddingBottom: 40, gap: 16 }}>
      <View style={{ backgroundColor: colors.primarySoft, padding: 14, borderRadius: 18, borderCurve: 'continuous' }}>
        <Text selectable style={{ color: colors.primary, lineHeight: 20, textAlign: 'right' }}>
          כל זמן מסומן לפי מקור. “לוח זמנים” אינו רכב שנצפה.
        </Text>
      </View>
      <Pressable
        accessibilityRole="button"
        disabled={passengerLocation.locating}
        onPress={() => void passengerLocation.locate()}
        style={{ alignSelf: 'flex-end', paddingVertical: 7, paddingHorizontal: 4 }}
      >
        <Text style={{ color: colors.primary, fontWeight: '900', textAlign: 'right' }}>
          {passengerLocation.locating
            ? 'מאתרים את המיקום…'
            : passengerLocation.coordinate ? 'עדכון המיקום והתחנות' : 'הצגת תחנות לידי'}
        </Text>
      </Pressable>
      {passengerLocation.message ? (
        <Text accessibilityRole="alert" selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right' }}>
          {passengerLocation.message}
        </Text>
      ) : null}
      <OfflineDataNotice online={online} updatedAt={query.dataUpdatedAt || undefined} />
      {!passengerLocation.coordinate && !passengerLocation.locating ? (
        <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right' }}>
          המיקום נדרש רק כדי לחשב אילו תחנות קרובות. הוא אינו נשמר כהיסטוריה.
        </Text>
      ) : null}
      {query.isLoading ? <LoadingState label="מאתרים תחנות ורכבות…" /> : null}
      {query.error && !query.data ? <ErrorState message={query.error.message} retry={() => void query.refetch()} /> : null}
      {query.data?.map((point) => (
        <SectionCard key={point.id} title={point.name} eyebrow={`${formatDistance(point.distanceMeters)} · ${point.secondaryName ?? ''}`}>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={favorites.isFavorite(point.id) ? `הסרת ${point.name} מהמועדפים` : `שמירת ${point.name} במועדפים`}
            onPress={() => favorites.toggle(point)}
            style={{ alignSelf: 'flex-end', paddingVertical: 5 }}
          >
            <Text style={{ color: colors.primary, fontWeight: '800', fontSize: 12 }}>
              {favorites.isFavorite(point.id) ? 'תחנה שמורה · הסרה' : 'שמירת התחנה'}
            </Text>
          </Pressable>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={`פתיחת ${point.name} וכל היציאות הקרובות`}
            onPress={() => router.push({ pathname: '/stop/[pointId]', params: { pointId: point.id } })}
            style={{ alignSelf: 'flex-end', paddingVertical: 5 }}
          >
            <Text style={{ color: colors.blue, fontSize: 12, fontWeight: '800' }}>
              פתיחת התחנה וכל היציאות ←
            </Text>
          </Pressable>
          <View style={{ gap: 2 }}>
            {point.arrivals.map((arrival, index) => {
              const displayArrival = arrivalWithoutLiveEvidence(arrival, online);
              return (
                <View key={arrival.id}>
                  {index ? <View style={{ height: 1, backgroundColor: colors.separator }} /> : null}
                  <ArrivalRow arrival={displayArrival} />
                  <JourneyQuickReportActions arrival={arrival} online={online} />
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
