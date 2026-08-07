import type {
  OperatorReliabilityItem,
  OperatorReliabilitySummary,
  ReliabilityMetric,
} from '@derech/contracts';

export type OperatorModeFilter = 'all' | OperatorReliabilityItem['mode'];

export interface OperatorReliabilityPresentation {
  statusLabel: string;
  scopeLabel: string;
  operationMetric?: ReliabilityMetric;
  delayMetric?: ReliabilityMetric;
}

export function filterOperatorReliability(
  summary: OperatorReliabilitySummary | undefined,
  mode: OperatorModeFilter,
): OperatorReliabilityItem[] {
  if (!summary) return [];
  return summary.operators.filter((item) => mode === 'all' || item.mode === mode);
}

export function presentOperatorReliability(
  item: OperatorReliabilityItem,
): OperatorReliabilityPresentation {
  return {
    statusLabel: item.measurementStatus === 'eligible' ? 'מדגם כשיר' : 'עדיין בלמידה',
    scopeLabel: [
      `${item.sampleSize.toLocaleString('he-IL')} נסיעות מתוכננות`,
      `${item.coveragePercent.toLocaleString('he-IL')}% כיסוי ראיות`,
      `${item.unknownCount.toLocaleString('he-IL')} ללא הכרעה`,
    ].join(' · '),
    operationMetric: item.metrics.find((metric) => metric.unit === 'percent'),
    delayMetric: item.metrics.find((metric) => metric.unit === 'minutes'),
  };
}
