import { describe, expect, it } from 'vitest';

import {
  distantLocationFeedback,
  inaccurateLocationFeedback,
  locationFailureFeedback,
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
});
