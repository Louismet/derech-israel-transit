import type { Arrival } from '@derech/contracts';
import { expect, it } from 'vitest';

import { arrivalWithoutLiveEvidence } from './use-connectivity';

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
  });
});
