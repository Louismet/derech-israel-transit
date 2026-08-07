import { describe, expect, it } from 'vitest';

import {
  formatWeekdays,
  formatIsraelTime,
  israelWeekday,
  isValidDepartureTime,
  nextIsraeliOccurrence,
  normalizeWeekdays,
  weeklyReminderSlots,
} from './journey-schedule';

describe('saved journey scheduling', () => {
  it('normalizes and formats Israeli weekdays', () => {
    expect(normalizeWeekdays([4, 0, 4, 2, 9])).toEqual([0, 2, 4]);
    expect(formatWeekdays([0, 1, 2, 3, 4])).toBe('א׳–ה׳');
    expect(formatWeekdays([0, 1, 2, 3, 4, 5, 6])).toBe('כל יום');
  });

  it('validates twenty-four-hour times', () => {
    expect(isValidDepartureTime('07:05')).toBe(true);
    expect(isValidDepartureTime('23:59')).toBe(true);
    expect(isValidDepartureTime('24:00')).toBe(false);
    expect(isValidDepartureTime('7:05')).toBe(false);
  });

  it('finds the next weekday using Israel time in winter', () => {
    const from = new Date('2026-01-04T05:30:00.000Z'); // Sunday 07:30 in Israel
    expect(nextIsraeliOccurrence([0], '08:00', from)?.toISOString()).toBe('2026-01-04T06:00:00.000Z');
    expect(nextIsraeliOccurrence([0], '07:00', from)?.toISOString()).toBe('2026-01-11T05:00:00.000Z');
  });

  it('uses the daylight-saving offset in summer', () => {
    const from = new Date('2026-07-05T04:30:00.000Z'); // Sunday 07:30 in Israel
    expect(nextIsraeliOccurrence([0], '08:00', from)?.toISOString()).toBe('2026-07-05T05:00:00.000Z');
  });

  it('derives clock and weekday from Israel rather than the runtime zone', () => {
    const instant = new Date('2026-07-05T21:30:00.000Z');
    expect(formatIsraelTime(instant)).toBe('00:30');
    expect(israelWeekday(instant)).toBe(1);
  });

  it('moves reminders across midnight without changing the selected journey day', () => {
    expect(weeklyReminderSlots([0, 2], '08:00')).toEqual([
      { weekday: 0, hour: 7, minute: 45 },
      { weekday: 2, hour: 7, minute: 45 },
    ]);
    expect(weeklyReminderSlots([0], '00:05')).toEqual([
      { weekday: 6, hour: 23, minute: 50 },
    ]);
  });
});
