import type { Arrival, ReportType } from '@derech/contracts';

export type QuickReportType = Extract<ReportType, 'arrived' | 'did_not_arrive'>;

const ARRIVAL_EARLY_MINUTES = 10;
const ARRIVAL_LATE_MINUTES = 15;
const NON_ARRIVAL_START_MINUTES = 5;
const NON_ARRIVAL_END_MINUTES = 20;

export interface QuickReportAvailability {
  type: QuickReportType;
  enabled: boolean;
  label: string;
}

export function quickReportType(value: unknown): QuickReportType | undefined {
  const normalized = Array.isArray(value) ? value[0] : value;
  return normalized === 'arrived' || normalized === 'did_not_arrive'
    ? normalized
    : undefined;
}

export function quickReportAvailability(
  arrival: Pick<Arrival, 'scheduledAt'>,
  now = new Date(),
): QuickReportAvailability[] {
  const scheduledAt = new Date(arrival.scheduledAt);
  if (Number.isNaN(scheduledAt.getTime())) return [];
  const minutesAfterSchedule = (now.getTime() - scheduledAt.getTime()) / 60_000;
  if (
    minutesAfterSchedule < -ARRIVAL_EARLY_MINUTES
    || minutesAfterSchedule > NON_ARRIVAL_END_MINUTES
  ) return [];

  const actions: QuickReportAvailability[] = [];
  if (minutesAfterSchedule <= ARRIVAL_LATE_MINUTES) {
    actions.push({ type: 'arrived', enabled: true, label: 'הגיע' });
  }
  actions.push({
    type: 'did_not_arrive',
    enabled: minutesAfterSchedule >= NON_ARRIVAL_START_MINUTES,
    label: minutesAfterSchedule >= NON_ARRIVAL_START_MINUTES
      ? 'לא הגיע'
      : 'לא הגיע · זמין אחרי 5 דק׳',
  });
  return actions;
}
