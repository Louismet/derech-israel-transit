import type { ActivePassengerReport } from '@derech/contracts';

export function activeReportStatusLabel(status: ActivePassengerReport['agreementStatus']): string {
  if (status === 'supported') return 'אומת בידי כמה נוסעים';
  if (status === 'disputed') return 'יש עדויות סותרות';
  return 'ממתין לאישור נוסף';
}

export function confirmationCountLabel(count: number): string {
  if (count <= 0) return 'עדיין אין אישור עצמאי';
  if (count === 1) return 'נוסע נוסף אחד אישר';
  return `${count} נוסעים נוספים אישרו`;
}
