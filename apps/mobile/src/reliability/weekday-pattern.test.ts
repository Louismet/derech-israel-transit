import type { WeekdayReliability } from '@derech/contracts';
import { describe, expect, it } from 'vitest';

import {
  presentWeekdayReliability,
  WEEKDAY_PATTERN_EXPLANATION,
} from './weekday-pattern';

describe('weekday reliability presentation', () => {
  it('orders the Israeli week from Sunday through Saturday', () => {
    const presentation = presentWeekdayReliability([
      weekday({ weekday: 6 }),
      weekday({ weekday: 0 }),
      weekday({ weekday: 3 }),
    ]);

    expect(presentation.map((item) => item.dayLabel))
      .toEqual(['יום ראשון', 'יום רביעי', 'שבת']);
  });

  it('states the denominator, delay sample, coverage and learning gate', () => {
    const [presentation] = presentWeekdayReliability([
      weekday({
        observedPercent: 91.7,
        medianDelayMinutes: 6.2,
        coveragePercent: 95.5,
        sampleSize: 202,
        measurementStatus: 'learning',
      }),
    ]);

    expect(presentation.observedLabel).toContain('מתוך המדגם שנפתר');
    expect(presentation.delayLabel).toContain('6.2 דקות');
    expect(presentation.receiptLabel).toContain('202 נסיעות מתוכננות');
    expect(presentation.receiptLabel).toContain('95.5% כיסוי ראיות');
    expect(presentation.statusLabel).toBe('ללמידה בלבד');
    expect(presentation.accessibilityLabel).toContain('יום רביעי');
  });

  it('keeps an empty weekday honest and rejects a single-week prediction claim', () => {
    const [presentation] = presentWeekdayReliability([
      weekday({
        weekday: 5,
        observedPercent: null,
        medianDelayMinutes: null,
        coveragePercent: 0,
        sampleSize: 0,
        measurementStatus: 'learning',
      }),
    ]);

    expect(presentation.statusLabel).toBe('אין מדגם');
    expect(presentation.observedLabel).toBe('אין מספיק נסיעות שנפתרו');
    expect(presentation.delayLabel).toBe('אין מדגם איחור רשמי');
    expect(WEEKDAY_PATTERN_EXPLANATION).toContain('לא תחזית לשבוע הבא');
    expect(WEEKDAY_PATTERN_EXPLANATION).toContain('יום אחד שלא פעל אינו יוצר דפוס');
  });
});

function weekday(
  overrides: Partial<WeekdayReliability> = {},
): WeekdayReliability {
  return {
    weekday: 3,
    observedPercent: 94,
    medianDelayMinutes: 4.1,
    coveragePercent: 96,
    sampleSize: 120,
    measurementStatus: 'eligible',
    ...overrides,
  };
}
