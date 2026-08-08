import type { Arrival, ReportType } from '@derech/contracts';

export type QuickReportType = Extract<ReportType, 'arrived' | 'did_not_arrive'>;

const REPORT_TYPES = [
  'arrived',
  'did_not_arrive',
  'passed_without_stopping',
  'completely_full',
  'wrong_prediction',
  'wrong_stop_or_platform',
  'route_changed',
  'accessibility_problem',
] as const satisfies readonly ReportType[];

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
  const normalized = reportTypeParam(value);
  return normalized === 'arrived' || normalized === 'did_not_arrive'
    ? normalized
    : undefined;
}

export function reportTypeParam(value: unknown): ReportType | undefined {
  const normalized = Array.isArray(value) ? value[0] : value;
  return typeof normalized === 'string'
    && (REPORT_TYPES as readonly string[]).includes(normalized)
    ? normalized as ReportType
    : undefined;
}

export function detailedReportAvailable(
  arrival: Pick<Arrival, 'scheduledAt'>,
  now = new Date(),
) {
  const minutesAfterSchedule = minutesFromSchedule(arrival, now);
  return minutesAfterSchedule !== undefined
    && minutesAfterSchedule >= -ARRIVAL_EARLY_MINUTES
    && minutesAfterSchedule <= ARRIVAL_LATE_MINUTES;
}

export function reportTypeAvailable(
  arrival: Pick<Arrival, 'scheduledAt'>,
  type: ReportType,
  now = new Date(),
) {
  if (type === 'did_not_arrive') {
    return quickReportAvailability(arrival, now)
      .some((action) => action.type === type && action.enabled);
  }
  return detailedReportAvailable(arrival, now);
}

export function quickReportAvailability(
  arrival: Pick<Arrival, 'scheduledAt'>,
  now = new Date(),
): QuickReportAvailability[] {
  const minutesAfterSchedule = minutesFromSchedule(arrival, now);
  if (minutesAfterSchedule === undefined) return [];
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

function minutesFromSchedule(arrival: Pick<Arrival, 'scheduledAt'>, now: Date) {
  const scheduledAt = new Date(arrival.scheduledAt);
  if (Number.isNaN(scheduledAt.getTime()) || Number.isNaN(now.getTime())) return undefined;
  return (now.getTime() - scheduledAt.getTime()) / 60_000;
}
