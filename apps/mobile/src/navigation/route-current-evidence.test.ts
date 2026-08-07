import type { Arrival, Itinerary } from '@derech/contracts';
import { expect, it } from 'vitest';

import { routeCurrentEvidenceSummary } from './route-current-evidence';

const itinerary: Itinerary = {
  id: 'route-a',
  label: 'recommended',
  departureAt: '2026-08-07T08:00:00+03:00',
  arrivalAt: '2026-08-07T08:30:00+03:00',
  durationMinutes: 30,
  walkingMinutes: 5,
  transfers: 0,
  transferRisk: 'low',
  reason: 'בדיקה',
  legs: [
    {
      id: 'bus-a', journeyPointId: 'jp-a', mode: 'bus', line: '18', from: 'א', to: 'ב',
      departureAt: '2026-08-07T08:05:00+03:00', arrivalAt: '2026-08-07T08:30:00+03:00',
      durationMinutes: 25, status: 'scheduled_only', instruction: 'עלו על קו 18',
    },
  ],
};

function arrival(overrides: Partial<Arrival> = {}): Arrival {
  return {
    id: 'arrival-a', journeyPointId: 'jp-a', mode: 'bus', line: '18', destination: 'ב',
    scheduledAt: '2026-08-07T08:05:00+03:00', expectedAt: '2026-08-07T08:05:00+03:00',
    minutes: 5, status: 'live', feedHealth: 'healthy', sourceLabel: 'SIRI',
    observedAt: '2026-08-07T08:00:00+03:00',
    ...overrides,
  };
}

it('uses exact current evidence without changing the itinerary itself', () => {
  const current = arrival({
    officialServiceAlerts: [{
      id: 'official-change', kind: 'service_change', cause: 'OTHER_CAUSE', effect: 'NO_SERVICE',
      title: 'שינוי זמני בשירות', description: 'הודעה כללית לקו',
      startsAt: '2026-08-07T07:00:00+03:00', endsAt: '2026-08-07T09:00:00+03:00',
      sourceLabel: 'הודעת שירות רשמית · משרד התחבורה', exactTripCancellation: false,
    }],
    communityEvidence: [{
      type: 'completely_full', reportCount: 1, supporterCount: 3,
      disagreementCount: 0, agreementStatus: 'supported',
      occurredAt: '2026-08-07T08:00:00+03:00', expiresAt: '2026-08-07T08:30:00+03:00',
    }],
  });

  const summary = routeCurrentEvidenceSummary(
    itinerary,
    { 'jp-a': current },
    new Date('2026-08-07T08:10:00+03:00'),
  );

  expect(summary.overallStatus).toBe('live');
  expect(summary.communityTone).toBe('supported');
  expect(summary.communityLabels).toEqual(['מלא לגמרי']);
  expect(summary.officialAlertLegCount).toBe(1);
  expect(summary.exactCancellationLegCount).toBe(0);
  expect(summary.officialAlertLabels).toEqual(['שינוי זמני בשירות']);
  expect(itinerary.legs[0].status).toBe('scheduled_only');
});

it('counts only active exact trip cancellations without changing the evidence status', () => {
  const current = arrival({
    officialServiceAlerts: [
      {
        id: 'exact-cancellation', kind: 'trip_cancelled', cause: 'OTHER_CAUSE', effect: 'NO_SERVICE',
        title: 'הנסיעה בוטלה', description: 'ביטול רשמי',
        startsAt: '2026-08-07T07:00:00+03:00', endsAt: '2026-08-07T09:00:00+03:00',
        sourceLabel: 'הודעת שירות רשמית · משרד התחבורה', exactTripCancellation: true,
      },
      {
        id: 'expired', kind: 'service_change', cause: 'OTHER_CAUSE', effect: 'NO_SERVICE',
        title: 'הודעה ישנה', description: 'פג תוקף',
        startsAt: '2026-08-07T06:00:00+03:00', endsAt: '2026-08-07T08:00:00+03:00',
        sourceLabel: 'הודעת שירות רשמית · משרד התחבורה', exactTripCancellation: false,
      },
    ],
  });
  const summary = routeCurrentEvidenceSummary(
    itinerary,
    { 'jp-a': current },
    new Date('2026-08-07T08:10:00+03:00'),
  );

  expect(summary.overallStatus).toBe('live');
  expect(summary.officialAlertLegCount).toBe(1);
  expect(summary.exactCancellationLegCount).toBe(1);
  expect(summary.officialAlertLabels).toEqual(['הנסיעה בוטלה']);
});

it('drops expired community notices while retaining the current official status', () => {
  const current = arrival({
    communityEvidence: [{
      type: 'wrong_prediction', reportCount: 1, supporterCount: 1,
      disagreementCount: 0, agreementStatus: 'awaiting',
      occurredAt: '2026-08-07T07:30:00+03:00', expiresAt: '2026-08-07T08:00:00+03:00',
    }],
  });
  const summary = routeCurrentEvidenceSummary(
    itinerary,
    { 'jp-a': current },
    new Date('2026-08-07T08:10:00+03:00'),
  );

  expect(summary.overallStatus).toBe('live');
  expect(summary.communityLegCount).toBe(0);
});
