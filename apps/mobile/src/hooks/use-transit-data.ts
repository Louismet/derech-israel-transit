import type { Coordinate, NavigationPlanRequest, ReportSubmission } from '@derech/contracts';
import { useMutation, useQuery } from '@tanstack/react-query';

import { api } from '@/api/client';
import { DEFAULT_FIXTURE_COORDINATE } from '@/location/passenger-location';

export const defaultCoordinate: Coordinate = DEFAULT_FIXTURE_COORDINATE;

export function useNearby(coordinate?: Coordinate) {
  const resolved = coordinate ?? (api.fixtureMode ? defaultCoordinate : undefined);
  return useQuery({
    queryKey: ['nearby', resolved?.latitude, resolved?.longitude],
    queryFn: ({ signal }) => api.nearby(resolved!, signal),
    enabled: Boolean(resolved),
    refetchInterval: api.fixtureMode ? false : 30_000,
    meta: { persist: true },
  });
}

export function usePlan(request: NavigationPlanRequest) {
  return useQuery({
    queryKey: ['plan', request],
    queryFn: ({ signal }) => api.plan(request, signal),
    meta: { persist: true },
  });
}

export function usePlaceSearch(query?: string) {
  const normalized = query?.trim().replace(/\s+/g, ' ') ?? '';
  return useQuery({
    queryKey: ['place-search', normalized],
    queryFn: ({ signal }) => api.searchPlaces(normalized, signal),
    enabled: normalized.length >= 2,
    staleTime: 24 * 60 * 60_000,
    meta: { persist: true },
  });
}

export function useReliability(lineId?: string) {
  return useQuery({
    queryKey: ['reliability', lineId],
    queryFn: ({ signal }) => api.reliability(lineId!, signal),
    enabled: Boolean(lineId),
    staleTime: 5 * 60_000,
    meta: { persist: true },
  });
}

export function useContributorReputation() {
  return useQuery({
    queryKey: ['contributor-reputation'],
    queryFn: ({ signal }) => api.contributorReputation(signal),
    staleTime: 10 * 60_000,
  });
}

export function useIssuePatterns(routeId?: string) {
  return useQuery({
    queryKey: ['issue-patterns', routeId],
    queryFn: ({ signal }) => api.issuePatterns(routeId!, signal),
    enabled: Boolean(routeId),
    staleTime: 5 * 60_000,
    meta: { persist: true },
  });
}

export function useSubmitReport() {
  return useMutation({ mutationFn: (report: ReportSubmission) => api.submitReport(report) });
}
