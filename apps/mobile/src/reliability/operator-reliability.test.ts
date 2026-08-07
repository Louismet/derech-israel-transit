import type { OperatorReliabilityItem, OperatorReliabilitySummary } from '@derech/contracts';
import { describe, expect, it } from 'vitest';

import {
  filterOperatorReliability,
  presentOperatorReliability,
} from './operator-reliability';

describe('operator reliability presentation', () => {
  it('filters modes without creating a quality ranking', () => {
    const summary = {
      operators: [operator({ operatorId: 'bus', mode: 'bus' }), operator({ operatorId: 'rail', mode: 'rail' })],
    } as OperatorReliabilitySummary;

    expect(filterOperatorReliability(summary, 'rail').map((item) => item.operatorId))
      .toEqual(['rail']);
    expect(filterOperatorReliability(summary, 'all').map((item) => item.operatorId))
      .toEqual(['bus', 'rail']);
  });

  it('discloses sample, coverage and unknown outcomes beside the metrics', () => {
    expect(presentOperatorReliability(operator()).scopeLabel)
      .toBe('40 נסיעות מתוכננות · 75% כיסוי ראיות · 10 ללא הכרעה');
  });

  it('keeps a sparse operator visibly in learning', () => {
    expect(presentOperatorReliability(operator({ measurementStatus: 'learning' })).statusLabel)
      .toBe('עדיין בלמידה');
  });
});

function operator(
  overrides: Partial<OperatorReliabilityItem> = {},
): OperatorReliabilityItem {
  return {
    operatorId: 'operator-1',
    operatorName: 'מפעיל',
    mode: 'bus',
    sampleSize: 40,
    coveragePercent: 75,
    measurementStatus: 'eligible',
    unknownCount: 10,
    conflictingCount: 0,
    metrics: [
      { label: 'נסיעות שפעלו', value: 90, unit: 'percent' },
      { label: 'איחור ממוצע', value: 3, unit: 'minutes' },
    ],
    ...overrides,
  };
}
