import type { ActivePassengerReport } from '@derech/contracts';

export const MAXIMUM_ACTIVE_REPORT_JOURNEYS = 32;

export function activeReportIsFresh(
  report: ActivePassengerReport,
  now = new Date(),
): boolean {
  const expiresAt = Date.parse(report.expiresAt);
  return Number.isFinite(expiresAt) && expiresAt > now.getTime();
}

export function boundedJourneyPointIds(journeyPointIds: string[]): string[] {
  return [...new Set(journeyPointIds)]
    .filter((value) => value.length >= 3 && value.length <= 128)
    .sort()
    .slice(0, MAXIMUM_ACTIVE_REPORT_JOURNEYS);
}

export function activeReportsByJourney(
  reports: ActivePassengerReport[] | undefined,
  now = new Date(),
): Map<string, ActivePassengerReport> {
  const result = new Map<string, ActivePassengerReport>();
  for (const report of reports ?? []) {
    if (!activeReportIsFresh(report, now)) continue;
    if (!result.has(report.journeyPointId)) {
      result.set(report.journeyPointId, report);
    }
  }
  return result;
}

export function prioritizedActiveReports(
  reports: ActivePassengerReport[] | undefined,
  focusReportId: string | undefined,
  now = new Date(),
): ActivePassengerReport[] {
  const visible = (reports ?? []).filter((report) => activeReportIsFresh(report, now));
  if (!focusReportId) return visible;
  return [...visible].sort((left, right) => {
    if (left.id === focusReportId) return -1;
    if (right.id === focusReportId) return 1;
    return 0;
  });
}
