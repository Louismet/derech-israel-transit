import { Platform, Pressable, ScrollView, Text, View } from 'react-native';

import { ArrivalRow } from '@/components/arrival-row';
import { JourneyAlertButton } from '@/components/journey-alert-button';
import { OfflineDataNotice } from '@/components/offline-data-notice';
import { ErrorState, LoadingState } from '@/components/screen-state';
import { SectionCard } from '@/components/section-card';
import { arrivalWithoutLiveEvidence, useOnlineStatus } from '@/hooks/use-connectivity';
import { useNearby } from '@/hooks/use-transit-data';
import { useFavoriteStops } from '@/hooks/use-favorite-stops';
import { colors } from '@/theme/colors';
import { formatDistance } from '@/utils/format';

export function NearbyScreen() {
  const query = useNearby();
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
      <OfflineDataNotice online={online} updatedAt={query.dataUpdatedAt || undefined} />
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
          <View style={{ gap: 2 }}>
            {point.arrivals.map((arrival, index) => {
              const displayArrival = arrivalWithoutLiveEvidence(arrival, online);
              return (
                <View key={arrival.id}>
                  {index ? <View style={{ height: 1, backgroundColor: colors.separator }} /> : null}
                  <ArrivalRow arrival={displayArrival} />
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
