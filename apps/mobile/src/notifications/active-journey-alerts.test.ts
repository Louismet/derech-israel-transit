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
    instruction: 'המשיכו לפי המסלול',
    ...overrides,
  };
}

const itinerary: Itinerary = {
  id: 'route',
  label: 'recommended',
  departureAt: '2026-08-07T08:00:00.000Z',
  arrivalAt: '2026-08-07T08:55:00.000Z',
  durationMinutes: 55,
  walkingMinutes: 13,
  transfers: 1,
  transferRisk: 'high',
  reason: 'בדיקה',
  transferMargins: [{
    fromLegId: 'bus-1',
    toLegId: 'rail',
    availableMinutes: 7,
    walkingMinutes: 3,
    safetyBufferMinutes: 3,
    slackMinutes: 1,
    risk: 'high',
  }],
  minimumTransferSlackMinutes: 1,
  legs: [
    leg({ id: 'walk', to: 'תחנת מרכז', arrivalAt: '2026-08-07T08:10:00.000Z' }),
    leg({
      id: 'bus-1', mode: 'bus', line: '18', from: 'תחנת מרכז', to: 'מסוף העיר',
      departureAt: '2026-08-07T08:12:00.000Z', arrivalAt: '2026-08-07T08:25:00.000Z',
      durationMinutes: 13, instruction: 'עלו על קו 18',
    }),
    leg({
      id: 'transfer-walk', from: 'מסוף העיר', to: 'רציף 4',
      departureAt: '2026-08-07T08:25:00.000Z', arrivalAt: '2026-08-07T08:28:00.000Z',
      durationMinutes: 3, instruction: 'לכו לרציף 4',
    }),
    leg({
      id: 'rail', mode: 'rail', from: 'רציף 4', to: 'תחנת היעד',
      departureAt: '2026-08-07T08:32:00.000Z', arrivalAt: '2026-08-07T08:50:00.000Z',
      durationMinutes: 18, instruction: 'עלו לרכבת',
    }),
    leg({
      id: 'walk-final', from: 'תחנת היעד', to: 'היעד',
      departureAt: '2026-08-07T08:50:00.000Z', arrivalAt: '2026-08-07T08:55:00.000Z',
      durationMinutes: 5, instruction: 'לכו חמש דקות ליעד',
    }),
  ],
};

describe('active journey alerts', () => {
  it('creates the full planned journey lifecycle without calling a walk a transfer', () => {
    const moments = buildJourneyAlertMoments(itinerary, new Date('2026-08-07T07:50:00.000Z'));
    expect(moments.map((moment) => moment.key)).toEqual([
      'walk:leave',
      'bus-1:board',
      'bus-1:get-ready',
      'bus-1:transfer',
      'rail:board',
      'rail:get-ready',
      'rail:get-off',
      'walk-final:arrive',
    ]);
    expect(moments.map((moment) => moment.at.toISOString())).toEqual([
      '2026-08-07T08:00:00.000Z',
      '2026-08-07T08:07:00.000Z',
      '2026-08-07T08:22:00.000Z',
      '2026-08-07T08:25:00.000Z',
      '2026-08-07T08:30:00.000Z',
      '2026-08-07T08:47:00.000Z',
      '2026-08-07T08:50:00.000Z',
      '2026-08-07T08:55:00.000Z',
    ]);
    expect(moments.find((moment) => moment.key === 'bus-1:transfer')?.body)
      .toBe('רדו במסוף העיר. לכו לרציף 4 לפי התכנון נשארת דקה אחת מעבר להליכה ולמרווח הביטחון.');
  });

  it('keeps only future actions when alerts are enabled mid-journey', () => {
    const moments = buildJourneyAlertMoments(itinerary, new Date('2026-08-07T08:26:00.000Z'));
    expect(moments.map((moment) => moment.key)).toEqual([
      'rail:board',
      'rail:get-ready',
      'rail:get-off',
      'walk-final:arrive',
    ]);
  });

  it.each([
    [0, 'לפי התכנון אין זמן נוסף מעבר להליכה ולמרווח הביטחון.'],
    [3, 'לפי התכנון נשארות 3 דקות מעבר להליכה ולמרווח הביטחון.'],
  ])('uses honest Hebrew for a transfer with %i extra minutes', (slackMinutes, expected) => {
    const adjusted: Itinerary = {
      ...itinerary,
      transferMargins: itinerary.transferMargins?.map((margin) => ({
        ...margin,
        slackMinutes,
      })),
    };
    const transfer = buildJourneyAlertMoments(
      adjusted,
      new Date('2026-08-07T07:50:00.000Z'),
    ).find((moment) => moment.key === 'bus-1:transfer');
    expect(transfer?.body).toContain(expected);
  });

  it('does not invent a transfer or second boarding for stay-seated legs', () => {
    const staySeated: Itinerary = {
      ...itinerary,
      transfers: 0,
      transferRisk: 'low',
      transferMargins: undefined,
      minimumTransferSlackMinutes: undefined,
      legs: [
        leg({
          id: 'rail-a', mode: 'rail', from: 'א', to: 'ב',
          departureAt: '2026-08-07T08:00:00.000Z', arrivalAt: '2026-08-07T08:20:00.000Z',
        }),
        leg({
          id: 'rail-b', mode: 'rail', from: 'ב', to: 'ג',
          departureAt: '2026-08-07T08:20:00.000Z', arrivalAt: '2026-08-07T08:40:00.000Z',
        }),
      ],
    };
    const moments = buildJourneyAlertMoments(staySeated, new Date('2026-08-07T07:50:00.000Z'));
    expect(moments.map((moment) => moment.key)).toEqual([
      'rail-a:board',
      'rail-b:get-ready',
      'rail-b:arrive',
    ]);
  });

  it('fails closed when the transfer margin list is incomplete', () => {
    const incomplete = { ...itinerary, transfers: 2 };
    const moments = buildJourneyAlertMoments(incomplete, new Date('2026-08-07T07:50:00.000Z'));
    expect(moments.map((moment) => moment.key)).toEqual([
      'walk:leave',
      'bus-1:board',
      'rail:get-ready',
      'rail:get-off',
      'walk-final:arrive',
    ]);
    expect(moments.every((moment) => !moment.key.endsWith(':transfer'))).toBe(true);
  });

  it('skips a get-ready alert that would occur before a short ride has begun', () => {
    const shortRide: Itinerary = {
      ...itinerary,
      transfers: 0,
      transferRisk: 'low',
      transferMargins: undefined,
      minimumTransferSlackMinutes: undefined,
      legs: [leg({
        id: 'tram', mode: 'light_rail', from: 'א', to: 'ב',
        departureAt: '2026-08-07T08:00:00.000Z', arrivalAt: '2026-08-07T08:04:00.000Z',
        durationMinutes: 4,
      })],
    };
    const moments = buildJourneyAlertMoments(shortRide, new Date('2026-08-07T07:50:00.000Z'));
    expect(moments.map((moment) => moment.key)).toEqual(['tram:board', 'tram:arrive']);
  });
});
