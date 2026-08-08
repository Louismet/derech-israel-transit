import { describe, expect, it } from 'vitest';

import {
  detailedReportAvailable,
  quickReportAvailability,
  quickReportType,
  reportTypeAvailable,
  reportTypeParam,
} from './quick-report';

const scheduledAt = '2026-08-07T08:00:00+03:00';
const atMinute = (minute: number) => new Date(`2026-08-07T08:${String(minute).padStart(2, '0')}:00+03:00`);

describe('quick report actions', () => {
  it('only accepts the two reviewed quick-action parameters', () => {
    expect(quickReportType('arrived')).toBe('arrived');
    expect(quickReportType(['did_not_arrive', 'arrived'])).toBe('did_not_arrive');
    expect(quickReportType('completely_full')).toBeUndefined();
    expect(quickReportType(undefined)).toBeUndefined();
  });

  it('allowlists every reviewed report type for the detailed report screen', () => {
    expect(reportTypeParam('completely_full')).toBe('completely_full');
    expect(reportTypeParam(['accessibility_problem', 'arrived'])).toBe('accessibility_problem');
    expect(reportTypeParam('route_changed')).toBe('route_changed');
    expect(reportTypeParam('made_up')).toBeUndefined();
    expect(reportTypeParam({ type: 'arrived' })).toBeUndefined();
  });

  it('matches the server arrival and non-arrival time gates', () => {
    expect(quickReportAvailability({ scheduledAt }, new Date('2026-08-07T07:49:59+03:00'))).toEqual([]);
    expect(quickReportAvailability({ scheduledAt }, new Date('2026-08-07T07:50:00+03:00'))).toEqual([
      { type: 'arrived', enabled: true, label: 'הגיע' },
      { type: 'did_not_arrive', enabled: false, label: 'לא הגיע · זמין אחרי 5 דק׳' },
    ]);
    expect(quickReportAvailability({ scheduledAt }, atMinute(5))).toEqual([
      { type: 'arrived', enabled: true, label: 'הגיע' },
      { type: 'did_not_arrive', enabled: true, label: 'לא הגיע' },
    ]);
    expect(quickReportAvailability({ scheduledAt }, atMinute(16))).toEqual([
      { type: 'did_not_arrive', enabled: true, label: 'לא הגיע' },
    ]);
    expect(quickReportAvailability({ scheduledAt }, atMinute(20))).toHaveLength(1);
    expect(quickReportAvailability({ scheduledAt }, new Date('2026-08-07T08:20:01+03:00'))).toEqual([]);
  });

  it('fails closed for an invalid scheduled time', () => {
    expect(quickReportAvailability({ scheduledAt: 'invalid' })).toEqual([]);
    expect(detailedReportAvailable({ scheduledAt: 'invalid' })).toBe(false);
  });

  it('opens detailed issues only inside the common server report window', () => {
    expect(detailedReportAvailable(
      { scheduledAt },
      new Date('2026-08-07T07:49:59+03:00'),
    )).toBe(false);
    expect(detailedReportAvailable(
      { scheduledAt },
      new Date('2026-08-07T07:50:00+03:00'),
    )).toBe(true);
    expect(detailedReportAvailable({ scheduledAt }, atMinute(15))).toBe(true);
    expect(detailedReportAvailable(
      { scheduledAt },
      new Date('2026-08-07T08:15:01+03:00'),
    )).toBe(false);
  });

  it('applies the exact server window to the final selected report type', () => {
    expect(reportTypeAvailable({ scheduledAt }, 'arrived', atMinute(15))).toBe(true);
    expect(reportTypeAvailable({ scheduledAt }, 'arrived', new Date('2026-08-07T08:15:01+03:00'))).toBe(false);
    expect(reportTypeAvailable({ scheduledAt }, 'did_not_arrive', atMinute(4))).toBe(false);
    expect(reportTypeAvailable({ scheduledAt }, 'did_not_arrive', atMinute(5))).toBe(true);
    expect(reportTypeAvailable({ scheduledAt }, 'completely_full', atMinute(16))).toBe(false);
  });
});
