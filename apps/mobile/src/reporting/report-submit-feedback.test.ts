import { describe, expect, it } from 'vitest';

import {
  activeReportsLoadFeedback,
  confirmationApiErrorFeedback,
  distantLocationFeedback,
  expiredConfirmationFeedback,
  inaccurateLocationFeedback,
  locationFailureFeedback,
  offlineConfirmationFeedback,
  outsideReportWindowFeedback,
  reportApiErrorFeedback,
} from './report-submit-feedback';

describe('report submission feedback', () => {
  it('provides a settings action only when location permission is blocked', () => {
    expect(locationFailureFeedback('permission_blocked').action).toBe('open_settings');
    expect(locationFailureFeedback('permission_denied').action).toBeUndefined();
    expect(locationFailureFeedback('unavailable').title).toBe('לא התקבל מיקום מדויק');
  });

  it('explains the measured accuracy and distance limits', () => {
    expect(inaccurateLocationFeedback(142.7).detail).toContain('143 מטר');
    expect(distantLocationFeedback(312.4).detail).toContain('312 מטר');
  });

  it('distinguishes the non-arrival time window', () => {
    expect(outsideReportWindowFeedback(true).detail).toContain('5 עד 20 דקות');
    expect(outsideReportWindowFeedback(false).detail).toContain('15 דקות');
  });

  it('locks an already reported journey but not a temporary rate limit', () => {
    expect(reportApiErrorFeedback({ status: 409 }).locksSubmission).toBe(true);
    expect(reportApiErrorFeedback({ status: 429 }).locksSubmission).toBeUndefined();
  });

  it('dismisses only confirmation targets that cannot be acted on again', () => {
    expect(confirmationApiErrorFeedback({ status: 404 }).dismissesReport).toBe(true);
    expect(confirmationApiErrorFeedback({ status: 409 }).dismissesReport).toBe(true);
    expect(confirmationApiErrorFeedback({ status: 410 }).dismissesReport).toBe(true);
    expect(confirmationApiErrorFeedback({ status: 429 }).dismissesReport).toBeUndefined();
  });

  it('keeps confirmation expiry and offline handling explicit', () => {
    expect(expiredConfirmationFeedback().dismissesReport).toBe(true);
    expect(offlineConfirmationFeedback().detail).toContain('לא נשמר לתור');
    expect(confirmationApiErrorFeedback({ status: 503 }).title).toContain('אימות המכשיר');
  });

  it('never exposes an English or mixed technical error to the Hebrew UI', () => {
    const technical = new Error('Network failed for requestId ABC-123');

    expect(reportApiErrorFeedback(technical).detail).toBe('אירעה תקלה זמנית. נסו שוב.');
    expect(confirmationApiErrorFeedback(technical).detail).toBe('אירעה תקלה זמנית. נסו שוב כל עוד הדיווח עדיין מופיע.');
    expect(activeReportsLoadFeedback(technical).detail).not.toContain('Network');
  });
});
