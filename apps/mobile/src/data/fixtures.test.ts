import { describe, expect, it } from 'vitest';

import { fixturePlan, fixturePlanFor } from './fixtures';

describe('fixture navigation planning', () => {
  it('shifts every itinerary and leg to the requested departure without changing durations', () => {
    const requested = '2026-08-09T05:00:00.000Z';
    const shifted = fixturePlanFor(requested);
    expect(shifted.itineraries[0].departureAt).toBe(requested);
    expect(shifted.itineraries[0].arrivalAt).toBe('2026-08-09T05:28:00.000Z');
    expect(shifted.itineraries[0].legs[0].departureAt).toBe(requested);
    expect(shifted.itineraries[0].legs[2].arrivalAt).toBe('2026-08-09T05:28:00.000Z');
    expect(shifted.itineraries[0].durationMinutes).toBe(fixturePlan.itineraries[0].durationMinutes);
  });

  it('returns the original fixture when no valid departure is requested', () => {
    expect(fixturePlanFor().itineraries).toHaveLength(4);
    expect(fixturePlanFor('not-a-date').itineraries).toHaveLength(4);
  });

  it('puts the selected route quality first without deleting alternatives', () => {
    const leastWalking = fixturePlanFor(undefined, 'least_walking');
    const accessible = fixturePlanFor(undefined, 'accessible');

    expect(leastWalking.itineraries).toHaveLength(4);
    expect(leastWalking.itineraries[0].highlights).toContain('least_walking');
    expect(accessible.itineraries[0].highlights).toContain('accessible');
    expect(new Set(accessible.itineraries.map((item) => item.id)).size).toBe(5);
  });
});
