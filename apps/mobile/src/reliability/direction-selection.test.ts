import { describe, expect, it } from 'vitest';

import { selectedDirectionForRoute } from './direction-selection';

describe('reliability direction selection', () => {
  it('stays empty when neither a route nor a direction has been selected', () => {
    expect(selectedDirectionForRoute(undefined, undefined)).toBeUndefined();
  });

  it('returns a direction only for the route that owns the selection', () => {
    expect(selectedDirectionForRoute({ routeId: 'route-18', directionId: 1 }, 'route-18'))
      .toBe(1);
    expect(selectedDirectionForRoute({ routeId: 'route-18', directionId: 1 }, 'route-66'))
      .toBeUndefined();
  });
});
