import { useLocalSearchParams } from 'expo-router';
import { useMemo } from 'react';
import { Platform, Pressable, RefreshControl, ScrollView, View } from 'react-native';

import { ArrivalRow } from '@/components/arrival-row';
import { JourneyAlertButton } from '@/components/journey-alert-button';
import { JourneyQuickReportActions } from '@/components/journey-quick-report-actions';
import { OfflineDataNotice } from '@/components/offline-data-notice';
import { ErrorState, LoadingState } from '@/components/screen-state';
import { SectionCard } from '@/components/section-card';
import { Text } from '@/components/text';
import { modeCopy } from '@/content/he';
import {
  stopDeparturesWithoutLiveEvidence,
  useOnlineStatus,
} from '@/hooks/use-connectivity';
import { useFavoriteStops } from '@/hooks/use-favorite-stops';
import { useActiveReportCandidates, useStopDepartures } from '@/hooks/use-transit-data';
import { activeReportsByJourney } from '@/reporting/active-report-candidates';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

export function StopScreen() {
  const params = useLocalSearchParams<{ pointId?: string | string[] }>();
  const pointId = Array.isArray(params.pointId) ? params.pointId[0] : params.pointId;
  const query = useStopDepartures(pointId);
  const online = useOnlineStatus();
  const favorites = useFavoriteStops();
  const data = query.data
    ? stopDeparturesWithoutLiveEvidence(query.data, online)
    : undefined;
  const visibleJourneyPointIds = useMemo(
    () => query.data?.arrivals.map((arrival) => arrival.journeyPointId) ?? [],
    [query.data],
  );
  const activeReports = useActiveReportCandidates(
    online ? visibleJourneyPointIds : [],
  );
  const activeReportsByJourneyPoint = useMemo(
    () => activeReportsByJourney(online ? activeReports.data : undefined),
    [activeReports.data, online],
  );

  return (
    <ScrollView
      contentInsetAdjustmentBehavior="automatic"
      contentContainerStyle={{
        gap: 16,
        padding: 18,
        paddingBottom: 40,
        paddingTop: Platform.OS === 'web' ? 82 : 18,
      }}
      refreshControl={(
        <RefreshControl
          refreshing={query.isFetching && !query.isLoading}
          onRefresh={() => void query.refetch()}
          tintColor={colors.primary}
        />
      )}
    >
      <OfflineDataNotice online={online} updatedAt={query.dataUpdatedAt || undefined} />
      {!pointId ? <ErrorState message="מזהה התחנה חסר" /> : null}
      {query.isLoading ? <LoadingState label="טוענים את התחנה והיציאות הקרובות…" /> : null}
      {query.error && !query.data ? (
        <ErrorState message={query.error.message} retry={() => void query.refetch()} />
      ) : null}

      {data ? (
        <>
          <SectionCard
            eyebrow={data.point.modes.map((mode) => modeCopy[mode]).join(' · ')}
            title={data.point.name}
          >
            {data.point.secondaryName ? (
              <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right' }}>
                {data.point.secondaryName}
              </Text>
            ) : null}
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={
                favorites.isFavorite(data.point.id)
                  ? `הסרת ${data.point.name} מהמועדפים`
                  : `שמירת ${data.point.name} במועדפים`
              }
              onPress={() => favorites.toggle(data.point)}
              style={{ alignSelf: 'flex-end', paddingVertical: 6 }}
            >
              <Text style={{ color: colors.primary, fontSize: 13, fontFamily: fonts.black }}>
                {favorites.isFavorite(data.point.id) ? 'תחנה שמורה · הסרה' : 'שמירת התחנה במכשיר'}
              </Text>
            </Pressable>
            <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
              הדף נפתח בלי לבקש את מיקומך. זמני לוח, אות חי, דיווחי נוסעים וחיזוי מסומנים בנפרד.
            </Text>
          </SectionCard>

          <SectionCard title="היציאות הקרובות" eyebrow="מתעדכן אוטומטית כל 30 שניות">
            {data.arrivals.length ? (
              <View style={{ gap: 2 }}>
                {data.arrivals.map((arrival, index) => (
                  <View key={arrival.journeyPointId}>
                    {index ? <View style={{ backgroundColor: colors.separator, height: 1 }} /> : null}
                    <ArrivalRow arrival={arrival} />
                    <JourneyQuickReportActions
                      activeReport={activeReportsByJourneyPoint.get(arrival.journeyPointId)}
                      arrival={query.data!.arrivals[index]}
                      online={online}
                    />
                    <JourneyAlertButton arrival={query.data!.arrivals[index]} online={online} />
                  </View>
                ))}
              </View>
            ) : (
              <View style={{ backgroundColor: colors.primarySoft, borderRadius: 16, gap: 5, padding: 14 }}>
                <Text selectable style={{ color: colors.label, fontFamily: fonts.bold, textAlign: 'right' }}>
                  לא נמצאו יציאות מתוכננות בשעתיים הקרובות
                </Text>
                <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
                  זה אינו מעיד שהשירות בוטל. ייתכן שאין שירות בחלון הזמן או שהמידע הרשמי טרם עודכן.
                </Text>
              </View>
            )}
          </SectionCard>
        </>
      ) : null}
    </ScrollView>
  );
}
