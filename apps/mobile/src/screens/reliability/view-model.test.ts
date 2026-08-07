import type { NearbyPoint, SourceCapability } from '@derech/contracts';
import { describe, expect, it } from 'vitest';

import { describeSourceCapability, nearbyRouteOptions } from './view-model';

describe('reliability view model', () => {
  it('deduplicates nearby routes and preserves the server relevance order', () => {
    const points = [{
      id: 'stop-1',
      name: 'תחנה',
      coordinate: { latitude: 32, longitude: 34.8 },
      kind: 'stop',
      distanceMeters: 20,
      modes: ['bus'],
      arrivals: [
        arrival('route-10', '10'),
        arrival('route-2', '2'),
        arrival('route-10', '10'),
        { ...arrival(undefined, '5'), routeId: undefined },
      ],
    }] satisfies NearbyPoint[];

    expect(nearbyRouteOptions(points)).toEqual([
      { routeId: 'route-10', line: '10', mode: 'bus' },
      { routeId: 'route-2', line: '2', mode: 'bus' },
    ]);
  });

  it('never describes an unsupported light-rail source as live', () => {
    const presentation = describeSourceCapability(capability({
      mode: 'light_rail',
      feedHealth: 'unsupported',
      positions: false,
      tripUpdates: false,
      note: 'אין מקור מורשה',
    }));

    expect(presentation.statusLabel).toBe('לוחות זמנים בלבד');
    expect(presentation.statusTone).toBe('neutral');
    expect(presentation.explanation).toBe('אין מקור מורשה');
  });

  it.each([
    ['healthy', 'מידע חי פעיל', 'positive'],
    ['delayed', 'המידע החי מתעכב', 'warning'],
    ['outage', 'מקור הזמן האמיתי בתקלה', 'danger'],
    ['unconfigured', 'החיבור החי טרם הופעל', 'warning'],
  ] as const)('maps %s live capability honestly', (feedHealth, label, tone) => {
    const presentation = describeSourceCapability(capability({ feedHealth }));
    expect(presentation.statusLabel).toBe(label);
    expect(presentation.statusTone).toBe(tone);
  });

  it('labels fixture live data as a scenario rather than a current server fact', () => {
    const presentation = describeSourceCapability(capability(), { fixtureMode: true });
    expect(presentation.statusLabel).toBe('חי — הדגמה');
    expect(presentation.statusTone).toBe('neutral');
    expect(presentation.explanation).toContain('הדגמה מקומית בלבד');
  });

  it('removes live claims when current source status cannot be refreshed', () => {
    const presentation = describeSourceCapability(capability(), {
      liveStatusUnavailable: true,
    });
    expect(presentation.statusLabel).toBe('אין מידע חי');
    expect(presentation.explanation).toContain('אין להסיק מכך שהשירות בוטל');
  });
});

function arrival(routeId: string | undefined, line: string): NearbyPoint['arrivals'][number] {
  return {
    id: `arrival-${line}`,
    journeyPointId: `journey-${line}`,
    routeId,
    mode: 'bus',
    line,
    destination: 'מרכז העיר',
    scheduledAt: '2026-08-07T09:00:00Z',
    expectedAt: '2026-08-07T09:00:00Z',
    minutes: 3,
    status: 'scheduled_only',
    feedHealth: 'healthy',
    sourceLabel: 'לוח זמנים',
  };
}

function capability(overrides: Partial<SourceCapability> = {}): SourceCapability {
  return {
    sourceId: 'mot-bus',
    label: 'אוטובוסים',
    mode: 'bus',
    feedHealth: 'healthy',
    schedules: true,
    positions: true,
    tripUpdates: true,
    cancellations: false,
    platforms: false,
    accessibility: true,
    ...overrides,
  };
}
