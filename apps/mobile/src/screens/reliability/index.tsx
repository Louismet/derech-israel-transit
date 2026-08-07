import { useLocalSearchParams } from 'expo-router';
import { Platform, Pressable, ScrollView, Text, View } from 'react-native';

import { OfflineDataNotice } from '@/components/offline-data-notice';
import { ErrorState, LoadingState } from '@/components/screen-state';
import { MetricCard } from '@/components/metric-card';
import { SectionCard } from '@/components/section-card';
import { reportCopy } from '@/content/he';
import { useOnlineStatus } from '@/hooks/use-connectivity';
import { useFavoriteLines } from '@/hooks/use-favorite-lines';
import { useIssuePatterns, useNearby, useReliability } from '@/hooks/use-transit-data';
import { usePassengerLocation } from '@/location/passenger-location';
import { colors } from '@/theme/colors';

export function ReliabilityScreen() {
  const params = useLocalSearchParams<{ routeId?: string }>();
  const online = useOnlineStatus();
  const passengerLocation = usePassengerLocation();
  const nearby = useNearby(params.routeId ? undefined : passengerLocation.coordinate);
  const routeId = params.routeId
    ?? nearby.data?.flatMap((point) => point.arrivals).find((arrival) => arrival.routeId)?.routeId;
  const query = useReliability(routeId);
  const issues = useIssuePatterns(routeId);
  const favoriteLines = useFavoriteLines();
  const data = query.data;
  return (
    <ScrollView
      contentInsetAdjustmentBehavior="automatic"
      contentContainerStyle={{ padding: 18, paddingTop: Platform.OS === 'web' ? 82 : 18, paddingBottom: 40, gap: 16 }}>
      <OfflineDataNotice
        online={online}
        updatedAt={Math.max(nearby.dataUpdatedAt, query.dataUpdatedAt, issues.dataUpdatedAt) || undefined}
      />
      {!params.routeId && !passengerLocation.coordinate ? (
        <SectionCard title="אמינות הקווים לידך">
          <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right', lineHeight: 20 }}>
            בחרו מיקום כדי לזהות קו סמוך. המיקום אינו נשמר כהיסטוריה.
          </Text>
          <Pressable
            accessibilityRole="button"
            disabled={passengerLocation.locating}
            onPress={() => void passengerLocation.locate()}
            style={{ paddingVertical: 8 }}
          >
            <Text style={{ color: colors.primary, fontWeight: '900', textAlign: 'right' }}>
              {passengerLocation.locating ? 'מאתרים את המיקום…' : 'בחירת המיקום הנוכחי'}
            </Text>
          </Pressable>
          {passengerLocation.message ? (
            <Text accessibilityRole="alert" selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right' }}>
              {passengerLocation.message}
            </Text>
          ) : null}
        </SectionCard>
      ) : null}
      {nearby.isLoading || query.isLoading || issues.isLoading ? <LoadingState label="מחשבים תמונת אמינות…" /> : null}
      {nearby.error && !nearby.data ? <ErrorState message={nearby.error.message} retry={() => void nearby.refetch()} /> : null}
      {query.error && !query.data ? <ErrorState message={query.error.message} retry={() => void query.refetch()} /> : null}
      {issues.error && !issues.data ? <ErrorState message={issues.error.message} retry={() => void issues.refetch()} /> : null}
      {data ? (
        <>
          <SectionCard eyebrow={`${data.operator} · ${data.periodLabel}`}>
            <View style={{ flexDirection: 'row-reverse', alignItems: 'center', justifyContent: 'space-between' }}>
              <View>
                <Text selectable style={{ color: colors.label, fontSize: 31, fontWeight: '900', textAlign: 'right' }}>קו {data.lineLabel}</Text>
                <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right' }}>{data.sampleSize.toLocaleString('he-IL')} נסיעות מתוכננות</Text>
              </View>
              <View style={{ backgroundColor: colors.primarySoft, borderRadius: 999, width: 72, height: 72, alignItems: 'center', justifyContent: 'center' }}>
                <Text selectable style={{ color: colors.primary, fontWeight: '900', fontSize: 18 }}>{data.coveragePercent}%</Text>
                <Text style={{ color: colors.primary, fontSize: 10 }}>כיסוי</Text>
              </View>
            </View>
            <Pressable accessibilityRole="button" onPress={() => favoriteLines.toggle(data)} style={{ alignSelf: 'flex-end', paddingVertical: 6 }}>
              <Text style={{ color: colors.primary, fontWeight: '900', textAlign: 'right' }}>
                {favoriteLines.isFavorite(data.lineId) ? 'הסרת הקו מהשמורים' : 'שמירת הקו'}
              </Text>
            </Pressable>
          </SectionCard>

          <View style={{ flexDirection: 'row-reverse', flexWrap: 'wrap', gap: 10 }}>
            {data.metrics.map((metric) => <MetricCard key={metric.label} metric={metric} />)}
          </View>

          <SectionCard title="מה קורה בשעות העומס?" eyebrow="אחוז נסיעות שנצפו">
            <View style={{ height: 160, flexDirection: 'row', alignItems: 'flex-end', gap: 9, paddingTop: 10 }}>
              {data.byHour.map((point) => (
                <View key={point.hour} style={{ flex: 1, alignItems: 'center', gap: 6 }}>
                  <Text selectable style={{ color: colors.secondaryLabel, fontSize: 10 }}>{point.observedPercent === null ? '—' : `${point.observedPercent}%`}</Text>
                  <View style={{ width: '100%', height: Math.max(25, (point.observedPercent ?? 0) * 1.1), backgroundColor: point.observedPercent === null ? colors.separator : point.observedPercent < 92 ? colors.amber : colors.primary, borderRadius: 7, borderCurve: 'continuous' }} />
                  <Text selectable style={{ color: colors.secondaryLabel, fontSize: 10, fontVariant: ['tabular-nums'] }}>{point.hour}:00</Text>
                </View>
              ))}
            </View>
          </SectionCard>

          <SectionCard title="מה המספרים לא אומרים">
            <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 21, textAlign: 'right' }}>
              “לא נצפה” אינו בהכרח “לא פעל”. רק נסיעות עם ראיות מספיקות נכנסות לתוויות חזקות. הכיסוי מוצג כדי שלא נסתיר חורים במידע.
            </Text>
            {data.measurementStatus === 'learning' ? (
              <Text selectable style={{ color: colors.amber, fontWeight: '800', lineHeight: 21, textAlign: 'right' }}>
                המדגם עדיין בלמידה. אין להסיק ממנו ציון לקו עד שהכיסוי וגודל המדגם יגדלו.
              </Text>
            ) : null}
          </SectionCard>

          {issues.data?.patterns.length ? (
            <SectionCard
              title="דפוסים שנוסעים תיעדו"
              eyebrow={`${issues.data.periodLabel} · לפי תחנה ונסיעה`}
            >
              {issues.data.patterns.slice(0, 5).map((pattern) => (
                <View
                  key={pattern.id}
                  style={{
                    borderTopWidth: 1,
                    borderTopColor: colors.separator,
                    paddingTop: 12,
                    gap: 5,
                  }}
                >
                  <View style={{ flexDirection: 'row-reverse', justifyContent: 'space-between', gap: 12 }}>
                    <Text selectable style={{ color: colors.label, fontWeight: '800', textAlign: 'right', flex: 1 }}>
                      {reportCopy[pattern.reportType].label} · {pattern.stopName}
                    </Text>
                    <Text
                      selectable
                      style={{
                        color: pattern.measurementStatus === 'eligible' ? colors.primary : colors.amber,
                        fontWeight: '800',
                        fontSize: 12,
                      }}
                    >
                      {pattern.measurementStatus === 'eligible' ? 'דפוס מאומת' : 'עדיין בלמידה'}
                    </Text>
                  </View>
                  <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right', lineHeight: 20 }}>
                    {pattern.corroboratedIncidents} {pattern.corroboratedIncidents === 1 ? 'אירוע' : 'אירועים'} עם אישורים עצמאיים מתוך {pattern.affectedJourneys} נסיעות שונות
                    {pattern.peakHour === null ? '' : ` · שכיח יותר סביב ${pattern.peakHour}:00`}
                  </Text>
                </View>
              ))}
              <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
                דיווח יחיד לעולם לא יוצר דפוס. אירועים חוזרים נספרים רק פעם אחת לכל רכב ותחנה.
              </Text>
            </SectionCard>
          ) : null}
        </>
      ) : null}
    </ScrollView>
  );
}
