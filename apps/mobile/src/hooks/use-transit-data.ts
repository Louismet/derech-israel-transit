import type { Coordinate, NavigationPlanRequest, ReportSubmission } from '@derech/contracts';
import { useMutation, useQuery } from '@tanstack/react-query';

import { api } from '@/api/client';

export const defaultCoordinate: Coordinate = { latitude: 32.0835, longitude: 34.7970 };

export function useNearby(coordinate: Coordinate = defaultCoordinate) {
  return useQuery({
    queryKey: ['nearby', coordinate.latitude, coordinate.longitude],
    queryFn: ({ signal }) => api.nearby(coordinate, signal),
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

export function useReliability(lineId?: string) {
  return useQuery({
    queryKey: ['reliability', lineId],
    queryFn: ({ signal }) => api.reliability(lineId!, signal),
    enabled: Boolean(lineId),
    staleTime: 5 * 60_000,
    meta: { persist: true },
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
