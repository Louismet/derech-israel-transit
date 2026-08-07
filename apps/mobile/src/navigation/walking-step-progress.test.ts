import type { NavigationLeg } from '@derech/contracts';
import { describe, expect, it } from 'vitest';

import { walkingDistanceLabel, walkingStepProgress } from './walking-step-progress';

const walkingLeg: NavigationLeg = {
  id: 'walk-a',
  mode: 'walk',
  from: 'הבית',
  to: 'התחנה',
  departureAt: '2026-08-07T08:00:00.000Z',
  arrivalAt: '2026-08-07T08:06:00.000Z',
  durationMinutes: 6,
  status: 'scheduled_only',
  instruction: 'לכו לתחנה',
  steps: [
    { instruction: 'צאו לכיוון הרחוב', distanceMeters: 80 },
    { instruction: 'פנו ימינה', distanceMeters: 1_250 },
  ],
};

describe('walking step progress', () => {
  it('returns the requested instruction and whether another one remains', () => {
    expect(walkingStepProgress(walkingLeg, 0)).toMatchObject({
      index: 0,
      total: 2,
      hasNext: true,
      step: { instruction: 'צאו לכיוון הרחוב' },
    });
    expect(walkingStepProgress(walkingLeg, 1)?.hasNext).toBe(false);
  });

  it('bounds invalid progress without skipping the available instructions', () => {
    expect(walkingStepProgress(walkingLeg, -4)?.index).toBe(0);
    expect(walkingStepProgress(walkingLeg, Number.NaN)?.index).toBe(0);
    expect(walkingStepProgress(walkingLeg, 99)?.index).toBe(1);
  });

  it('fails closed for transit legs and walking legs without detailed steps', () => {
    expect(walkingStepProgress({ ...walkingLeg, mode: 'bus' }, 0)).toBeUndefined();
    expect(walkingStepProgress({ ...walkingLeg, steps: undefined }, 0)).toBeUndefined();
  });

  it('formats short and long distances for Hebrew UI', () => {
    expect(walkingDistanceLabel(79.6)).toBe('80 מטר');
    expect(walkingDistanceLabel(1_250)).toBe('1,3 ק״מ');
    expect(walkingDistanceLabel(Number.NaN)).toBe('0 מטר');
  });
});
