import type { ReliabilityMetric } from '@derech/contracts';

export type MetricTrendTone = 'improvement' | 'deterioration' | 'neutral';

export interface MetricTrendPresentation {
  label: string;
  accessibilityLabel: string;
  tone: MetricTrendTone;
}

export function presentMetricTrend(
  metric: ReliabilityMetric,
): MetricTrendPresentation | undefined {
  if (
    metric.value === null
    || metric.trend === undefined
    || !Number.isFinite(metric.trend)
  ) return undefined;

  const trend = metric.trend === 0 ? 0 : metric.trend;
  if (trend === 0) {
    return {
      label: 'ללא שינוי לעומת התקופה הקודמת',
      accessibilityLabel: `${metric.label}: ללא שינוי לעומת התקופה הקודמת`,
      tone: 'neutral',
    };
  }

  const rising = trend > 0;
  const arrow = rising ? '▲' : '▼';
  const directionLabel = rising ? 'עלייה' : 'ירידה';
  const amount = `${Math.abs(trend).toLocaleString('he-IL', {
    maximumFractionDigits: 2,
  })}${unitSuffix(metric.unit)}`;
  const tone = trendTone(metric.trendDirection, rising);
  const assessment = tone === 'improvement'
    ? 'שיפור'
    : tone === 'deterioration'
      ? 'הרעה'
      : directionLabel;

  return {
    label: `${assessment} · ${arrow} ${amount} לעומת התקופה הקודמת`,
    accessibilityLabel: `${metric.label}: ${assessment}, ${directionLabel} של ${amount} לעומת התקופה הקודמת`,
    tone,
  };
}

function trendTone(
  direction: ReliabilityMetric['trendDirection'],
  rising: boolean,
): MetricTrendTone {
  if (!direction) return 'neutral';
  const improvement = direction === 'higher_is_better' ? rising : !rising;
  return improvement ? 'improvement' : 'deterioration';
}

function unitSuffix(unit: ReliabilityMetric['unit']): string {
  if (unit === 'percent') return ' נק׳ אחוז';
  if (unit === 'minutes') return ' דק׳';
  return '';
}
