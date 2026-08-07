import type { Itinerary } from '@derech/contracts';
import { describe, expect, it } from 'vitest';

import { createActiveJourneySnapshot } from './active-journey-snapshot';

const itinerary: Itinerary = {
  id: 'route-live',
  label: 'recommended',
  departureAt: '2026-08-07T08:00:00.000Z',
  arrivalAt: '2026-08-07T08:30:00.000Z',
  durationMinutes: 30,
  walkingMinutes: 5,
  transfers: 0,
  transferRisk: 'low',
  reason: 'בדיקה',
  legs: [
    {
      id: 'walk',
      mode: 'walk',
      from: 'המיקום שלי',
      to: 'תחנת מרכז',
      departureAt: '2026-08-07T08:00:00.000Z',
      arrivalAt: '2026-08-07T08:05:00.000Z',
      durationMinutes: 5,
      status: 'live',
      instruction: 'לכו לתחנה',
      geometry: [
        { latitude: 32.08001, longitude: 34.78001 },
        { latitude: 32.08, longitude: 34.79 },
      ],
      steps: [{
        instruction: 'פנו ימינה',
        distanceMeters: 80,
        coordinate: { latitude: 32.08002, longitude: 34.78002 },
      }],
    },
    {
      id: 'bus',
      journeyPointId: 'jp:2026-08-07:trip-18:1',
      mode: 'bus',
      line: '18',
      from: 'תחנת מרכז',
      to: 'היעד',
      departureAt: '2026-08-07T08:07:00.000Z',
      arrivalAt: '2026-08-07T08:30:00.000Z',
      durationMinutes: 23,
      status: 'live',
      instruction: 'עלו על קו 18',
      stops: [
        { id: 'center', name: 'תחנת מרכז', platform: '1' },
        { id: 'destination', name: 'היעד' },
      ],
      geometry: [
        { latitude: 32.08, longitude: 34.79 },
        { latitude: 32.05, longitude: 34.75 },
      ],
    },
  ],
};

describe('active journey snapshot', () => {
  it('retains the route instructions while removing every persisted coordinate', () => {
    const snapshot = createActiveJourneySnapshot(
      itinerary,
      { originLabel: 'הבית', destinationLabel: 'העבודה' },
      '2026-08-07T08:01:00.000Z',
    );

    expect(snapshot.originLabel).toBe('הבית');
    expect(snapshot.destinationLabel).toBe('העבודה');
    expect(snapshot.itinerary.legs[0].geometry).toBeUndefined();
    expect(snapshot.itinerary.legs[0].steps?.[0].coordinate).toBeUndefined();
    expect(snapshot.itinerary.legs[1].journeyPointId).toBe('jp:2026-08-07:trip-18:1');
    expect(snapshot.itinerary.legs[1].stops).toEqual([
      { id: 'center', name: 'תחנת מרכז', platform: '1' },
      { id: 'destination', name: 'היעד' },
    ]);
    expect(JSON.stringify(snapshot)).not.toMatch(/latitude|longitude|32\.0800/);
  });

  it('downgrades stale vehicle evidence instead of restoring a live claim', () => {
    const snapshot = createActiveJourneySnapshot(itinerary, {});

    expect(snapshot.itinerary.legs[0].status).toBe('scheduled_only');
    expect(snapshot.itinerary.legs[1].status).toBe('data_unavailable');
  });
});
