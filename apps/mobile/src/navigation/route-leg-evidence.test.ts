import { describe, expect, it } from 'vitest';

import { vehicleEvidenceStatus } from './route-leg-evidence';

describe('vehicle evidence on route legs', () => {
  it('never exposes a vehicle-live claim on a walking leg', () => {
    expect(vehicleEvidenceStatus({ mode: 'walk', status: 'live' })).toBeUndefined();
    expect(vehicleEvidenceStatus({ mode: 'walk', status: 'scheduled_only' })).toBeUndefined();
  });

  it('preserves official evidence for vehicle legs', () => {
    expect(vehicleEvidenceStatus({ mode: 'bus', status: 'live' })).toBe('live');
    expect(vehicleEvidenceStatus({ mode: 'rail', status: 'scheduled_only' })).toBe('scheduled_only');
  });
});
