import type { ReliabilityMetric } from '@derech/contracts';
import { Text, View } from 'react-native';

import { colors } from '@/theme/colors';

export function MetricCard({ metric }: { metric: ReliabilityMetric }) {
  const suffix = metric.unit === 'percent' ? '%' : metric.unit === 'minutes' ? ' דק׳' : '';
  const value = metric.value === null ? '—' : `${metric.value}${suffix}`;
  return (
    <View style={{ flex: 1, minWidth: 140, backgroundColor: colors.elevated, padding: 15, gap: 6, borderRadius: 18, borderCurve: 'continuous' }}>
      <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right' }}>{metric.label}</Text>
      <Text selectable style={{ color: colors.label, fontSize: 25, fontWeight: '900', textAlign: 'right', fontVariant: ['tabular-nums'] }}>
        {value}
      </Text>
      {metric.value !== null && metric.trend !== undefined ? (
        <Text selectable style={{ color: metric.trend > 0 ? colors.primary : colors.secondaryLabel, fontSize: 11, textAlign: 'right' }}>
          {metric.trend > 0 ? '▲' : '▼'} {Math.abs(metric.trend)} לעומת התקופה הקודמת
        </Text>
      ) : null}
    </View>
  );
}
