import type { IsraelWeekday, WeekdayReliability } from '@derech/contracts';

const weekdayLabels: Record<IsraelWeekday, string> = {
  0: 'יום ראשון',
  1: 'יום שני',
  2: 'יום שלישי',
  3: 'יום רביעי',
  4: 'יום חמישי',
  5: 'יום שישי',
  6: 'שבת',
};

export const WEEKDAY_PATTERN_EXPLANATION =
  'זהו חתך תיאורי של 28 הימים האחרונים, לא תחזית לשבוע הבא. יום אחד שלא פעל אינו יוצר דפוס.';

export interface WeekdayReliabilityPresentation {
  weekday: IsraelWeekday;
  dayLabel: string;
  observedPercent: number | null;
  observedLabel: string;
  delayLabel: string;
  receiptLabel: string;
  statusLabel: string;
  eligible: boolean;
  accessibilityLabel: string;
}

export function presentWeekdayReliability(
  items: WeekdayReliability[] | undefined,
): WeekdayReliabilityPresentation[] {
  return [...(items ?? [])]
    .filter((item) => Number.isInteger(item.weekday) && item.weekday >= 0 && item.weekday <= 6)
    .sort((left, right) => left.weekday - right.weekday)
    .map(presentWeekday);
}

function presentWeekday(item: WeekdayReliability): WeekdayReliabilityPresentation {
  const dayLabel = weekdayLabels[item.weekday];
  const observedLabel = item.observedPercent === null
    ? 'אין מספיק נסיעות שנפתרו'
    : `${formatNumber(item.observedPercent)}% נסיעות שפעלו מתוך המדגם שנפתר`;
  const delayLabel = item.medianDelayMinutes === null
    ? 'אין מדגם איחור רשמי'
    : `איחור חציוני שנצפה: ${formatNumber(item.medianDelayMinutes)} דקות`;
  const receiptLabel = item.sampleSize === 0
    ? 'אין נסיעות מתוכננות במדגם'
    : `${item.sampleSize.toLocaleString('he-IL')} נסיעות מתוכננות · ${formatNumber(item.coveragePercent)}% כיסוי ראיות`;
  const eligible = item.measurementStatus === 'eligible';
  const statusLabel = item.sampleSize === 0
    ? 'אין מדגם'
    : eligible ? 'מדגם זמין' : 'ללמידה בלבד';
  return {
    weekday: item.weekday,
    dayLabel,
    observedPercent: item.observedPercent,
    observedLabel,
    delayLabel,
    receiptLabel,
    statusLabel,
    eligible,
    accessibilityLabel: [
      dayLabel,
      statusLabel,
      observedLabel,
      delayLabel,
      receiptLabel,
    ].join('. '),
  };
}

function formatNumber(value: number): string {
  return value.toLocaleString('he-IL', { maximumFractionDigits: 1 });
}
