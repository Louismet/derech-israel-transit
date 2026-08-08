import { dehydrate, type Query, QueryClient } from '@tanstack/react-query';
import { describe, expect, it } from 'vitest';

import {
  isLocationSensitiveTransitQueryKey,
  isPersistablePublicTransitQueryKey,
  shouldPersistTransitMutation,
  shouldPersistTransitQuery,
  TRANSIT_CACHE_POLICY_VERSION,
} from './transit-cache-policy';

function query(queryKey: readonly unknown[], persist = true, status = 'success') {
  return {
    meta: { persist },
    queryKey,
    state: { status },
  } as unknown as Query;
}

describe('transit cache privacy', () => {
  it.each([
    ['nearby', 32.0835, 34.797],
    ['plan', { origin: { latitude: 32.0835, longitude: 34.797 } }],
    ['place-search', 'הבית שלי'],
  ])('never persists location-sensitive query %s', (...queryKey) => {
    expect(isLocationSensitiveTransitQueryKey(queryKey)).toBe(true);
    expect(shouldPersistTransitQuery(query(queryKey))).toBe(false);
  });

  it('still persists successful public transit data that is explicitly opted in', () => {
    expect(isPersistablePublicTransitQueryKey(['stop-departures', 'stop-1'])).toBe(true);
    expect(shouldPersistTransitQuery(query(['stop-departures', 'stop-1']))).toBe(true);
    expect(shouldPersistTransitQuery(query(['stop-departures', 'stop-1'], false))).toBe(false);
    expect(shouldPersistTransitQuery(query(['stop-departures', 'stop-1'], true, 'pending'))).toBe(false);
  });

  it('fails closed for an unknown query even if it opts into persistence', () => {
    expect(isPersistablePublicTransitQueryKey(['future-personalized-query'])).toBe(false);
    expect(shouldPersistTransitQuery(query(['future-personalized-query']))).toBe(false);
    expect(isPersistablePublicTransitQueryKey(['contributor-reputation'])).toBe(false);
    expect(shouldPersistTransitQuery(query(['contributor-reputation']))).toBe(false);
  });

  it('never persists mutation variables such as report coordinates', () => {
    expect(shouldPersistTransitMutation()).toBe(false);
  });

  it('removes private coordinates and place text from a dehydrated cache snapshot', async () => {
    const client = new QueryClient();
    const privateCoordinate = 32.123456789;
    await Promise.all([
      client.fetchQuery({
        queryKey: ['nearby', privateCoordinate, 34.987654321],
        queryFn: async () => ({ privateCoordinate }),
        meta: { persist: true },
      }),
      client.fetchQuery({
        queryKey: ['plan', { origin: { latitude: privateCoordinate, longitude: 34.987654321 } }],
        queryFn: async () => ({ geometry: [{ latitude: privateCoordinate, longitude: 34.987654321 }] }),
        meta: { persist: true },
      }),
      client.fetchQuery({
        queryKey: ['place-search', 'כתובת-בית-פרטית'],
        queryFn: async () => ({ coordinate: { latitude: privateCoordinate, longitude: 34.987654321 } }),
        meta: { persist: true },
      }),
      client.fetchQuery({
        queryKey: ['stop-departures', 'public-stop-1'],
        queryFn: async () => ({ point: { id: 'public-stop-1' } }),
        meta: { persist: true },
      }),
    ]);

    const serialized = JSON.stringify(dehydrate(client, {
      shouldDehydrateMutation: shouldPersistTransitMutation,
      shouldDehydrateQuery: shouldPersistTransitQuery,
    }));

    expect(serialized).toContain('public-stop-1');
    expect(serialized).not.toContain(String(privateCoordinate));
    expect(serialized).not.toContain('כתובת-בית-פרטית');
    expect(serialized).not.toContain('nearby');
    expect(serialized).not.toContain('plan');
    expect(serialized).not.toContain('place-search');
  });

  it('invalidates cache snapshots created before the no-location policy', () => {
    expect(TRANSIT_CACHE_POLICY_VERSION).toBe('v5-no-location');
  });
});
