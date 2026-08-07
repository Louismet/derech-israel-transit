import { describe, expect, it } from 'vitest';

import {
  buildTravelTimeRequest,
  formatIsraelDateInput,
  formatIsraelTimeInput,
  initialTravelTime,
  updateIsraelDate,
  updateIsraelTime,
} from './travel-time';

describe('travel-time', () => {
  it('does not send an artificial time for now', () => {
    expect(buildTravelTimeRequest('now', new Date('2026-08-07T08:00:00Z'))).toEqual({});
  });

  it('builds departure and arrival-by requests without changing the instant', () => {
    const now = new Date('2026-08-07T08:00:00Z');
    const selected = new Date('2026-08-07T10:30:00Z');
    expect(buildTravelTimeRequest('depart_at', selected, now)).toEqual({
      departureAt: '2026-08-07T10:30:00.000Z',
      arriveBy: false,
    });
    expect(buildTravelTimeRequest('arrive_by', selected, now)).toEqual({
      departureAt: '2026-08-07T10:30:00.000Z',
      arriveBy: true,
    });
  });

  it('rejects past dates and dates more than 30 days ahead', () => {
    const now = new Date('2026-08-07T08:00:00Z');
    expect(buildTravelTimeRequest('depart_at', new Date('2026-08-07T07:58:00Z'), now).error).toContain('עתידי');
    expect(buildTravelTimeRequest('depart_at', new Date('2026-09-07T08:01:00Z'), now).error).toContain('30');
  });

  it('formats and edits Israel wall time in winter and summer', () => {
    const winter = new Date('2026-01-04T06:00:00Z');
    const summer = new Date('2026-07-05T05:00:00Z');
    expect(formatIsraelDateInput(winter)).toBe('2026-01-04');
    expect(formatIsraelTimeInput(winter)).toBe('08:00');
    expect(formatIsraelTimeInput(summer)).toBe('08:00');
    expect(updateIsraelDate(summer, '2026-07-06')?.toISOString()).toBe('2026-07-06T05:00:00.000Z');
    expect(updateIsraelTime(winter, '09:15')?.toISOString()).toBe('2026-01-04T07:15:00.000Z');
  });

  it('rejects invalid calendar and daylight-saving wall times', () => {
    expect(updateIsraelDate(new Date('2026-08-07T08:00:00Z'), '2026-02-30')).toBeUndefined();
    expect(updateIsraelTime(new Date('2026-03-27T00:00:00Z'), '02:30')).toBeUndefined();
  });

  it('defaults to a rounded time about 30 minutes ahead', () => {
    expect(initialTravelTime(new Date('2026-08-07T08:02:00Z')).toISOString()).toBe('2026-08-07T08:35:00.000Z');
  });
});
