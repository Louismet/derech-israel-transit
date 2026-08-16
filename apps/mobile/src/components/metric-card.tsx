import type { ReliabilityMetric } from '@derech/contracts';
import { View } from 'react-native';

import { Text } from '@/components/text';
import { presentMetricTrend } from '@/reliability/metric-trend';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

export function MetricCard({ metric }: { metric: ReliabilityMetric }) {
  const suffix = metric.unit === 'percent' ? '%' : metric.unit === 'minutes' ? ' דק׳' : '';
  const value = metric.value === null ? '—' : `${metric.value}${suffix}`;
  const trend = presentMetricTrend(metric);
  const trendColor = trend?.tone === 'improvement'
    ? colors.primary
    : trend?.tone === 'deterioration'
      ? colors.amber
      : colors.secondaryLabel;
  return (
    <View style={{ flex: 1, minWidth: 140, backgroundColor: colors.elevated, padding: 15, gap: 6, borderRadius: 18, borderCurve: 'continuous' }}>
      <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right', writingDirection: 'rtl' }}>{metric.label}</Text>
      <Text selectable style={{ color: colors.label, fontSize: 25, fontFamily: fonts.black, textAlign: 'right', writingDirection: 'rtl', fontVariant: ['tabular-nums'] }}>
        {value}
      </Text>
      {trend ? (
        <Text
          accessibilityLabel={trend.accessibilityLabel}
          selectable
          style={{ color: trendColor, fontSize: 11, lineHeight: 17, textAlign: 'right', writingDirection: 'rtl' }}
        >
          {trend.label}
        </Text>
      ) : null}
    </View>
  );
}
