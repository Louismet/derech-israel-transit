import { describe, expect, it } from 'vitest';

import { distanceMeters, distanceToPathMeters } from './geo';

describe('distanceMeters', () => {
  it('returns zero for identical coordinates', () => {
    const point = { latitude: 32.08, longitude: 34.79 };
    expect(distanceMeters(point, point)).toBe(0);
  });

  it('calculates a plausible short urban distance', () => {
    const distance = distanceMeters(
      { latitude: 32.0834, longitude: 34.7982 },
      { latitude: 32.0838, longitude: 34.7967 },
    );
    expect(distance).toBeGreaterThan(130);
    expect(distance).toBeLessThan(180);
  });
});

describe('distanceToPathMeters', () => {
  const path = [
    { latitude: 32.08, longitude: 34.79 },
    { latitude: 32.08, longitude: 34.80 },
  ];

  it('measures the nearest point on a route segment', () => {
    const distance = distanceToPathMeters({ latitude: 32.081, longitude: 34.795 }, path);
    expect(distance).toBeGreaterThan(105);
    expect(distance).toBeLessThan(120);
  });

  it('returns undefined when a route has no geometry', () => {
    expect(distanceToPathMeters({ latitude: 32.08, longitude: 34.79 }, undefined)).toBeUndefined();
  });
});
