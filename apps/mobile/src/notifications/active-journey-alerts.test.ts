import type { Itinerary, NavigationLeg } from '@derech/contracts';
import { describe, expect, it } from 'vitest';

import { buildJourneyAlertMoments } from './active-journey-alert-plan';

function leg(overrides: Partial<NavigationLeg>): NavigationLeg {
  return {
    id: 'leg',
    mode: 'walk',
    from: 'המוצא',
    to: 'היעד',
    departureAt: '2026-08-07T08:00:00.000Z',
    arrivalAt: '2026-08-07T08:10:00.000Z',
    durationMinutes: 10,
    status: 'scheduled_only',
    instruction: 'לכו לתחנה',
    ...overrides,
  };
}

const itinerary: Itinerary = {
  id: 'route',
  label: 'recommended',
  departureAt: '2026-08-07T08:00:00.000Z',
  arrivalAt: '2026-08-07T08:40:00.000Z',
  durationMinutes: 40,
  walkingMinutes: 10,
  transfers: 1,
  transferRisk: 'low',
  reason: 'בדיקה',
  legs: [
    leg({ id: 'walk', arrivalAt: '2026-08-07T08:10:00.000Z' }),
    leg({
      id: 'bus',
      mode: 'bus',
      line: '18',
      from: 'התחנה',
      departureAt: '2026-08-07T08:12:00.000Z',
      arrivalAt: '2026-08-07T08:40:00.000Z',
      instruction: 'עלו על קו 18',
    }),
  ],
};

describe('active journey alerts', () => {
  it('creates leave, transfer and arrival moments without duplicate board alerts', () => {
    const moments = buildJourneyAlertMoments(itinerary, new Date('2026-08-07T07:55:00.000Z'));
    expect(moments.map((moment) => moment.key)).toEqual([
      'walk:leave',
      'walk:transfer',
      'bus:arrive',
    ]);
    expect(moments[1].at.toISOString()).toBe('2026-08-07T08:07:00.000Z');
  });

  it('drops moments that have already passed', () => {
    const moments = buildJourneyAlertMoments(itinerary, new Date('2026-08-07T08:11:00.000Z'));
    expect(moments.map((moment) => moment.key)).toEqual(['bus:arrive']);
  });
});
