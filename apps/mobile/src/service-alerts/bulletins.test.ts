import type { ServiceAlertBulletin } from '@derech/contracts';
import { describe, expect, it } from 'vitest';

import {
  filterServiceAlertBulletins,
  isFreshServiceAlertResponse,
  serviceAlertKindLabel,
  serviceAlertScopeLabel,
} from './bulletins';

function bulletin(overrides: Partial<ServiceAlertBulletin> = {}): ServiceAlertBulletin {
  return {
    id: 'alert-1',
    kind: 'service_change',
    cause: 'OTHER_CAUSE',
    effect: 'MODIFIED_SERVICE',
    title: 'שינוי בשירות קו 18',
    description: 'השירות יסתיים בתחנה המרכזית',
    startsAt: '2026-08-07T08:00:00Z',
    endsAt: '2026-08-07T10:00:00Z',
    sourceLabel: 'משרד התחבורה',
    exactTripCancellation: false,
    scope: 'route',
    modes: ['bus'],
    affectedRoutes: [{
      routeId: 'route-18',
      lineLabel: '18',
      operatorName: 'דן',
      mode: 'bus',
    }],
    affectedRouteCount: 1,
    affectedStopCount: 0,
    exactTripCancellationCount: 0,
    ...overrides,
  };
}

describe('service alert bulletin presentation', () => {
  it('filters by mode and every Hebrew search term', () => {
    const bus = bulletin();
    const rail = bulletin({
      id: 'rail',
      title: 'שינוי ברכבת לצפון',
      description: 'הנסיעה תסתיים בחיפה',
      modes: ['rail'],
      affectedRoutes: [{
        routeId: 'rail-1',
        lineLabel: 'רכבת',
        operatorName: 'רכבת ישראל',
        mode: 'rail',
      }],
    });

    expect(filterServiceAlertBulletins([bus, rail], 'rail', 'רכבת חיפה')).toEqual([rail]);
    expect(filterServiceAlertBulletins([bus, rail], 'bus', 'רכבת')).toEqual([]);
    expect(filterServiceAlertBulletins([bus, rail], 'all', 'דן 18')).toEqual([bus]);
  });

  it('keeps unknown-scope alerts visible under every mode filter', () => {
    const unknown = bulletin({ modes: [], affectedRoutes: [] });

    expect(filterServiceAlertBulletins([unknown], 'light_rail', '')).toEqual([unknown]);
  });

  it('labels exact trip cancellations without implying a whole-line cancellation', () => {
    const exact = bulletin({
      kind: 'trip_cancelled',
      scope: 'trip',
      exactTripCancellation: true,
      exactTripCancellationCount: 1,
    });

    expect(serviceAlertKindLabel(exact)).toBe('ביטול רשמי לנסיעה מסוימת');
    expect(serviceAlertScopeLabel(exact)).toBe('נסיעה מסוימת אחת');
  });

  it('summarizes bounded route and stop counts', () => {
    expect(serviceAlertScopeLabel(bulletin({
      affectedRouteCount: 3,
      affectedStopCount: 2,
    }))).toBe('3 קווים · 2 תחנות');
  });

  it('expires an in-memory response after two minutes', () => {
    const now = Date.parse('2026-08-07T12:00:00Z');

    expect(isFreshServiceAlertResponse(now - 119_999, now)).toBe(true);
    expect(isFreshServiceAlertResponse(now - 120_001, now)).toBe(false);
    expect(isFreshServiceAlertResponse(0, now)).toBe(false);
  });
});
