import type { Itinerary } from '@derech/contracts';
import { describe, expect, it } from 'vitest';

import {
  activeTransferMargin,
  routeTransferMargin,
  transferMarginCopy,
} from './transfer-margin';

const itinerary: Itinerary = {
  id: 'route-transfer',
  label: 'recommended',
  departureAt: '2026-08-07T08:00:00.000Z',
  arrivalAt: '2026-08-07T09:00:00.000Z',
  durationMinutes: 60,
  walkingMinutes: 8,
  transfers: 2,
  transferRisk: 'medium',
  minimumTransferSlackMinutes: 3,
  reason: 'בדיקה',
  transferMargins: [
    {
      fromLegId: 'rail', toLegId: 'bus', availableMinutes: 10,
      walkingMinutes: 4, safetyBufferMinutes: 3, slackMinutes: 3, risk: 'medium',
    },
    {
      fromLegId: 'bus', toLegId: 'tram', availableMinutes: 12,
      walkingMinutes: 2, safetyBufferMinutes: 3, slackMinutes: 7, risk: 'low',
    },
  ],
  legs: [
    leg('walk', 'walk'),
    leg('rail', 'rail'),
    leg('transfer-walk', 'walk'),
    leg('bus', 'bus'),
    leg('tram', 'light_rail'),
  ],
};

describe('transfer margin presentation', () => {
  it('summarizes a route using its tightest verified transfer', () => {
    const margin = routeTransferMargin(itinerary);
    expect(margin?.slackMinutes).toBe(3);
    expect(transferMarginCopy(itinerary, margin)).toEqual({
      title: 'מרווח החלפה מוגבל',
      detail: 'נשארות 3 דקות מעבר לזמן ההליכה ולמרווח ביטחון של 3 דקות.',
      tone: 'caution',
    });
  });

  it('shows the next transfer until its boarding leg begins', () => {
    expect(activeTransferMargin(itinerary, 0)?.toLegId).toBe('bus');
    expect(activeTransferMargin(itinerary, 2)?.toLegId).toBe('bus');
    expect(activeTransferMargin(itinerary, 3)?.toLegId).toBe('tram');
    expect(activeTransferMargin(itinerary, 4)).toBeUndefined();
  });

  it('states uncertainty instead of inventing a safe margin', () => {
    const unknown = { ...itinerary, transferRisk: 'unknown' as const, transferMargins: undefined };
    expect(transferMarginCopy(unknown)).toMatchObject({
      title: 'זמן ההחלפה לא אומת',
      tone: 'unknown',
    });
  });
});

function leg(id: string, mode: Itinerary['legs'][number]['mode']) {
  return {
    id,
    mode,
    from: 'א',
    to: 'ב',
    departureAt: '2026-08-07T08:00:00.000Z',
    arrivalAt: '2026-08-07T08:10:00.000Z',
    durationMinutes: 10,
    status: 'scheduled_only' as const,
    instruction: 'המשיכו',
  };
}
