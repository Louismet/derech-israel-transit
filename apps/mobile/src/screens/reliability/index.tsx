import { Platform, ScrollView, Text, View } from 'react-native';

import { ErrorState, LoadingState } from '@/components/screen-state';
import { MetricCard } from '@/components/metric-card';
import { SectionCard } from '@/components/section-card';
import { useNearby, useReliability } from '@/hooks/use-transit-data';
import { colors } from '@/theme/colors';

export function ReliabilityScreen() {
  const nearby = useNearby();
  const routeId = nearby.data?.flatMap((point) => point.arrivals).find((arrival) => arrival.routeId)?.routeId;
  const query = useReliability(routeId);
  const data = query.data;
  return (
    <ScrollView
      contentInsetAdjustmentBehavior="automatic"
      contentContainerStyle={{ padding: 18, paddingTop: Platform.OS === 'web' ? 82 : 18, paddingBottom: 40, gap: 16 }}>
      {nearby.isLoading || query.isLoading ? <LoadingState label="מחשבים תמונת אמינות…" /> : null}
      {nearby.error ? <ErrorState message={nearby.error.message} retry={() => void nearby.refetch()} /> : null}
      {query.error ? <ErrorState message={query.error.message} retry={() => void query.refetch()} /> : null}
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
        </>
      ) : null}
    </ScrollView>
  );
}
