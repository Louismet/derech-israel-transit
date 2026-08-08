import type { Query } from '@tanstack/react-query';

export const TRANSIT_CACHE_POLICY_VERSION = 'v5-no-location';
const LOCATION_SENSITIVE_QUERY_ROOTS = new Set(['nearby', 'place-search', 'plan']);
const PERSISTABLE_PUBLIC_QUERY_ROOTS = new Set([
  'issue-patterns',
  'journey-point',
  'operator-reliability',
  'reliability',
  'route-search',
  'source-capabilities',
  'stop-departures',
  'stop-search',
]);

export function shouldPersistTransitQuery(query: Query) {
  return (
    query.meta?.persist === true
    && query.state.status === 'success'
    && isPersistablePublicTransitQueryKey(query.queryKey)
  );
}

export function shouldPersistTransitMutation() {
  return false;
}

export function isLocationSensitiveTransitQueryKey(queryKey: readonly unknown[]) {
  const root = queryKey[0];
  return typeof root === 'string' && LOCATION_SENSITIVE_QUERY_ROOTS.has(root);
}

export function isPersistablePublicTransitQueryKey(queryKey: readonly unknown[]) {
  const root = queryKey[0];
  return typeof root === 'string' && PERSISTABLE_PUBLIC_QUERY_ROOTS.has(root);
}
