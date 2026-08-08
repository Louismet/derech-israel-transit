import 'expo-sqlite/localStorage/install';

import { createSyncStoragePersister } from '@tanstack/query-sync-storage-persister';
import type { QueryClient } from '@tanstack/react-query';

import { TRANSIT_CACHE_POLICY_VERSION } from './transit-cache-policy';

export { shouldPersistTransitMutation, shouldPersistTransitQuery } from './transit-cache-policy';

export const TRANSIT_CACHE_KEY = 'derech.transit-cache.v1';
export const TRANSIT_CACHE_MAX_AGE_HOURS = 6;
export const TRANSIT_CACHE_MAX_AGE_MS = TRANSIT_CACHE_MAX_AGE_HOURS * 60 * 60_000;
const transitDataEnvironment = process.env.EXPO_PUBLIC_API_URL ? 'api' : 'fixture';
export const TRANSIT_CACHE_BUSTER = `transit-contract-${TRANSIT_CACHE_POLICY_VERSION}-${transitDataEnvironment}`;

export const transitPersister = createSyncStoragePersister({
  storage: typeof localStorage === 'undefined' ? undefined : localStorage,
  key: TRANSIT_CACHE_KEY,
  throttleTime: 1_000,
});

export async function clearTransitCache(queryClient: QueryClient) {
  await transitPersister.removeClient();
  queryClient.removeQueries({ predicate: (query) => query.meta?.persist === true });
}
