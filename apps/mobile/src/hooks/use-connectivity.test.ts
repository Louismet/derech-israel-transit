import type { Arrival, Itinerary } from '@derech/contracts';
import { expect, it } from 'vitest';

import {
  arrivalWithoutLiveEvidence,
  itineraryWithoutLiveEvidence,
} from './use-connectivity';

const liveArrival: Arrival = {
  id: 'arrival:1',
  journeyPointId: 'journey:1',
  mode: 'bus',
  line: '480',
  destination: 'ירושלים',
  scheduledAt: '2026-08-07T08:00:00+03:00',
  expectedAt: '2026-08-07T08:03:00+03:00',
  minutes: 4,
  status: 'live',
  feedHealth: 'healthy',
  sourceLabel: 'מיקום רכב ממשרד התחבורה',
  observedAt: '2026-08-07T07:58:00+03:00',
  confidence: 0.97,
  officialServiceAlerts: [{
    id: 'official-alert-1',
    kind: 'trip_cancelled',
    cause: 'OTHER_CAUSE',
    effect: 'NO_SERVICE',
    title: 'הנסיעה בוטלה',
    description: 'ביטול רשמי לנסיעה',
    startsAt: '2026-08-07T07:00:00+03:00',
    endsAt: '2026-08-07T09:00:00+03:00',
    sourceLabel: 'הודעת שירות רשמית · משרד התחבורה',
    exactTripCancellation: true,
  }],
  communityEvidence: [{
    type: 'arrived',
    reportCount: 1,
    supporterCount: 3,
    disagreementCount: 0,
    agreementStatus: 'supported',
    occurredAt: '2026-08-07T07:57:00+03:00',
    expiresAt: '2026-08-07T08:27:00+03:00',
  }],
  riskAdvisory: {
    status: 'higher_risk',
    riskLevel: 'elevated',
    message: 'דפוס היסטורי מאומת מצביע על סיכון מוגבר. זו אינה הודעת ביטול.',
    sourceLabel: 'מודל היסטורי מבוקר',
    modelVersion: '1.0.0',
    sourceCutoffAt: '2026-08-07T07:55:00+03:00',
    exactEvidenceCount: 10,
    routeEvidenceCount: 120,
  },
};

it('preserves current evidence while online', () => {
  expect(arrivalWithoutLiveEvidence(liveArrival, true)).toBe(liveArrival);
});

it('removes live claims from an offline snapshot', () => {
  expect(arrivalWithoutLiveEvidence(liveArrival, false)).toMatchObject({
    status: 'data_unavailable',
    feedHealth: 'outage',
    sourceLabel: 'עותק שמור · אין אימות חי',
    observedAt: undefined,
    confidence: undefined,
    riskAdvisory: undefined,
    communityEvidence: undefined,
    officialServiceAlerts: undefined,
  });
});

it('downgrades every cached transit leg before an offline route is shown', () => {
  const itinerary: Itinerary = {
    id: 'route-live', label: 'recommended',
    departureAt: '2026-08-07T08:00:00+03:00', arrivalAt: '2026-08-07T08:30:00+03:00',
    durationMinutes: 30, walkingMinutes: 5, transfers: 0, transferRisk: 'low', reason: 'בדיקה',
    legs: [
      {
        id: 'walk', mode: 'walk', from: 'א', to: 'ב',
        departureAt: '2026-08-07T08:00:00+03:00', arrivalAt: '2026-08-07T08:05:00+03:00',
        durationMinutes: 5, status: 'live', instruction: 'לכו',
      },
      {
        id: 'bus', mode: 'bus', line: '18', from: 'ב', to: 'ג',
        departureAt: '2026-08-07T08:07:00+03:00', arrivalAt: '2026-08-07T08:30:00+03:00',
        durationMinutes: 23, status: 'live', instruction: 'עלו',
      },
    ],
  };

  expect(itineraryWithoutLiveEvidence(itinerary, true)).toBe(itinerary);
  expect(itineraryWithoutLiveEvidence(itinerary, false).legs.map((leg) => leg.status)).toEqual([
    'scheduled_only',
    'data_unavailable',
  ]);
  expect(itinerary.legs.map((leg) => leg.status)).toEqual(['live', 'live']);
});
