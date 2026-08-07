import type { ReportConfirmationSubmission, ReportSubmission } from '@derech/contracts';

export function reportSubmissionCanonical(submission: ReportSubmission): string {
  return [
    'report.submit',
    submission.journeyPointId,
    submission.type,
    canonicalTimestamp(submission.occurredAt),
    submission.location.latitude.toFixed(6),
    submission.location.longitude.toFixed(6),
    submission.horizontalAccuracyMeters.toFixed(1),
    submission.expectedAt ? canonicalTimestamp(submission.expectedAt) : '',
  ].join('\n');
}

export function reportConfirmationCanonical(
  reportId: string,
  submission: ReportConfirmationSubmission,
): string {
  return [
    'report.confirm',
    reportId,
    submission.agrees ? '1' : '0',
    canonicalTimestamp(submission.occurredAt),
    submission.location.latitude.toFixed(6),
    submission.location.longitude.toFixed(6),
    submission.horizontalAccuracyMeters.toFixed(1),
  ].join('\n');
}

function canonicalTimestamp(value: string): string {
  return new Date(value).toISOString();
}
