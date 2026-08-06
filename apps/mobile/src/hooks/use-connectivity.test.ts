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
  });
});
