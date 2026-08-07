import type { NavigationLeg } from '@derech/contracts';
import { describe, expect, it } from 'vitest';

import {
  shouldSuggestWalkingTurn,
  updateWalkingTurnProximity,
  walkingTurnTarget,
} from './walking-turn-proximity';

const leg: NavigationLeg = {
  id: 'walk',
  mode: 'walk',
  from: 'א',
  to: 'ב',
  departureAt: '2026-08-07T08:00:00.000Z',
  arrivalAt: '2026-08-07T08:06:00.000Z',
  durationMinutes: 6,
  status: 'scheduled_only',
  instruction: 'לכו לתחנה',
  geometry: [
    { latitude: 32.08, longitude: 34.79 },
    { latitude: 32.081, longitude: 34.792 },
  ],
  steps: [
    {
      instruction: 'המשיכו ישר',
      distanceMeters: 100,
      coordinate: { latitude: 32.08, longitude: 34.79 },
    },
    {
      instruction: 'פנו ימינה',
      distanceMeters: 120,
      coordinate: { latitude: 32.0803, longitude: 34.7903 },
    },
  ],
};

describe('walking turn proximity', () => {
  it('targets the start of the next OTP step and then the end of the walking leg', () => {
    expect(walkingTurnTarget(leg, 0)).toEqual(leg.steps?.[1].coordinate);
    expect(walkingTurnTarget(leg, 1)).toEqual(leg.geometry?.at(-1));
  });

  it('requires two distinct accurate and close samples before suggesting a turn', () => {
    const target = walkingTurnTarget(leg, 0);
    const first = updateWalkingTurnProximity(undefined, target, sample(1_000));
    const duplicate = updateWalkingTurnProximity(first, target, sample(1_000));
    const second = updateWalkingTurnProximity(duplicate, target, sample(2_000));

    expect(first?.consecutiveSamples).toBe(1);
    expect(duplicate?.consecutiveSamples).toBe(1);
    expect(shouldSuggestWalkingTurn(duplicate)).toBe(false);
    expect(shouldSuggestWalkingTurn(second)).toBe(true);
  });

  it('resets after a noisy or distant reading', () => {
    const target = walkingTurnTarget(leg, 0);
    const first = updateWalkingTurnProximity(undefined, target, sample(1_000));
    const noisy = updateWalkingTurnProximity(first, target, sample(2_000, 75));
    const distant = updateWalkingTurnProximity(first, target, {
      coordinate: { latitude: 32.09, longitude: 34.80 },
      accuracyMeters: 10,
      observedAt: 2_000,
    });

    expect(noisy?.consecutiveSamples).toBe(0);
    expect(distant?.consecutiveSamples).toBe(0);
  });

  it('starts a fresh count when the target changes instead of carrying the previous turn', () => {
    const firstTarget = walkingTurnTarget(leg, 0);
    const first = updateWalkingTurnProximity(undefined, firstTarget, sample(1_000));
    const finalTarget = walkingTurnTarget(leg, 1);
    const changed = updateWalkingTurnProximity(first, finalTarget, {
      coordinate: finalTarget!,
      accuracyMeters: 10,
      observedAt: 2_000,
    });

    expect(changed?.consecutiveSamples).toBe(1);
    expect(shouldSuggestWalkingTurn(changed)).toBe(false);
  });

  it('does not expose a target when coordinates were removed from a restored snapshot', () => {
    expect(walkingTurnTarget({ ...leg, geometry: undefined, steps: leg.steps?.map((step) => ({
      ...step,
      coordinate: undefined,
    })) }, 0)).toBeUndefined();
  });
});

function sample(observedAt: number, accuracyMeters = 15) {
  return {
    coordinate: { latitude: 32.0803, longitude: 34.7903 },
    accuracyMeters,
    observedAt,
  };
}
