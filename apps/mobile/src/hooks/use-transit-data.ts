import type {
  ActivePassengerReport,
  Coordinate,
  NavigationPlanRequest,
  ReportConfirmationSubmission,
  ReportSubmission,
  TransitDirectionId,
} from '@derech/contracts';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api } from '@/api/client';
import { DEFAULT_FIXTURE_COORDINATE } from '@/location/passenger-location';
import { boundedJourneyPointIds } from '@/reporting/active-report-candidates';

import { invalidatePassengerEvidenceQueries } from './passenger-evidence-queries';

export const defaultCoordinate: Coordinate = DEFAULT_FIXTURE_COORDINATE;

export function useNearby(coordinate?: Coordinate) {
  const resolved = coordinate ?? (api.localFixtureMode ? defaultCoordinate : undefined);
  return useQuery({
    queryKey: ['nearby', resolved?.latitude, resolved?.longitude],
    queryFn: ({ signal }) => api.nearby(resolved!, signal),
    enabled: Boolean(resolved),
    refetchInterval: api.fixtureMode ? false : 30_000,
  });
}

export function useStopDepartures(pointId?: string) {
  return useQuery({
    queryKey: ['stop-departures', pointId],
    queryFn: ({ signal }) => api.stopDepartures(pointId!, signal),
    enabled: Boolean(pointId),
    staleTime: 15_000,
    refetchInterval: api.fixtureMode ? false : 30_000,
    meta: { persist: true },
  });
}

export function useStopSearch(query?: string) {
  const normalized = query?.trim().replace(/\s+/g, ' ') ?? '';
  return useQuery({
    queryKey: ['stop-search', normalized],
    queryFn: ({ signal }) => api.searchStops(normalized, signal),
    enabled: normalized.length >= 2,
    staleTime: 24 * 60 * 60_000,
    meta: { persist: true },
  });
}

export function useJourneyPoint(journeyPointId?: string) {
  return useQuery({
    queryKey: ['journey-point', journeyPointId],
    queryFn: ({ signal }) => api.journeyPoint(journeyPointId!, signal),
    enabled: Boolean(journeyPointId),
    staleTime: 15_000,
    refetchInterval: api.fixtureMode ? false : 30_000,
    meta: { persist: true },
  });
}

export function useJourneyPoints(journeyPointIds: string[]) {
  const normalized = [...new Set(journeyPointIds)].sort();
  return useQuery({
    queryKey: ['journey-points', normalized],
    queryFn: ({ signal }) => api.journeyPoints(normalized, signal),
    enabled: normalized.length > 0,
    staleTime: 15_000,
    refetchInterval: api.fixtureMode ? false : 30_000,
  });
}

export function usePlan(request?: NavigationPlanRequest) {
  return useQuery({
    queryKey: ['plan', request],
    queryFn: ({ signal }) => api.plan(request!, signal),
    enabled: Boolean(request),
  });
}

export function usePlaceSearch(query?: string) {
  const normalized = query?.trim().replace(/\s+/g, ' ') ?? '';
  return useQuery({
    queryKey: ['place-search', normalized],
    queryFn: ({ signal }) => api.searchPlaces(normalized, signal),
    enabled: normalized.length >= 2,
    staleTime: 24 * 60 * 60_000,
  });
}

export function useRouteSearch(query?: string) {
  const normalized = query?.trim().replace(/\s+/g, ' ') ?? '';
  return useQuery({
    queryKey: ['route-search', normalized],
    queryFn: ({ signal }) => api.searchRoutes(normalized, signal),
    enabled: normalized.length >= 1,
    staleTime: 24 * 60 * 60_000,
    meta: { persist: true },
  });
}

export function useReliability(
  lineId?: string,
  directionId?: TransitDirectionId,
  enabled = true,
) {
  return useQuery({
    queryKey: ['reliability', lineId, directionId ?? 'all'],
    queryFn: ({ signal }) => api.reliability(lineId!, directionId, signal),
    enabled: Boolean(lineId) && enabled,
    staleTime: 5 * 60_000,
    meta: { persist: true },
  });
}

export function useOperatorReliability() {
  return useQuery({
    queryKey: ['operator-reliability'],
    queryFn: ({ signal }) => api.operatorReliability(signal),
    staleTime: 5 * 60_000,
    meta: { persist: true },
  });
}

export function useSourceCapabilities() {
  return useQuery({
    queryKey: ['source-capabilities'],
    queryFn: ({ signal }) => api.sourceCapabilities(signal),
    staleTime: 60_000,
    refetchInterval: api.fixtureMode ? false : 60_000,
    meta: { persist: true },
  });
}

export function useServiceAlerts(online: boolean) {
  return useQuery({
    queryKey: ['service-alerts', 'current'],
    queryFn: ({ signal }) => api.serviceAlerts(signal),
    enabled: online || api.localFixtureMode,
    staleTime: 0,
    gcTime: 0,
    retry: 1,
    refetchInterval: api.fixtureMode ? false : 60_000,
    refetchOnMount: 'always',
    refetchOnReconnect: 'always',
    networkMode: api.localFixtureMode ? 'always' : 'online',
  });
}

export function useContributorReputation() {
  return useQuery({
    queryKey: ['contributor-reputation'],
    queryFn: ({ signal }) => api.contributorReputation(signal),
    staleTime: 10 * 60_000,
  });
}

export function useIssuePatterns(
  routeId?: string,
  directionId?: TransitDirectionId,
) {
  return useQuery({
    queryKey: ['issue-patterns', routeId, directionId ?? 'all'],
    queryFn: ({ signal }) => api.issuePatterns(routeId!, directionId, signal),
    enabled: Boolean(routeId),
    staleTime: 5 * 60_000,
    meta: { persist: true },
  });
}

export function useNationalIssuePatterns() {
  return useQuery({
    queryKey: ['issue-patterns', 'national'],
    queryFn: ({ signal }) => api.nationalIssuePatterns(signal),
    staleTime: 5 * 60_000,
    meta: { persist: true },
  });
}

export function useSubmitReport() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (report: ReportSubmission) => api.submitReport(report),
    onSuccess: (_receipt, report) => {
      void queryClient.invalidateQueries({ queryKey: ['contributor-reputation'] });
      if (api.hasConfiguredServer) {
        void invalidatePassengerEvidenceQueries(queryClient, report.journeyPointId);
      }
    },
  });
}

export function useActiveReports(journeyPointId?: string) {
  return useQuery({
    queryKey: ['active-passenger-reports', journeyPointId],
    queryFn: ({ signal }) => api.activeReports(journeyPointId!, signal),
    enabled: Boolean(journeyPointId),
    refetchInterval: api.fixtureMode ? false : 15_000,
    staleTime: 10_000,
  });
}

export function useActiveReportCandidates(journeyPointIds: string[]) {
  const normalized = boundedJourneyPointIds(journeyPointIds);
  return useQuery({
    queryKey: ['active-passenger-report-candidates', normalized],
    queryFn: ({ signal }) => api.activeReportCandidates(normalized, signal),
    enabled: normalized.length > 0,
    refetchInterval: api.fixtureMode ? false : 15_000,
    staleTime: 10_000,
  });
}

interface ConfirmReportVariables {
  reportId: string;
  journeyPointId: string;
  confirmation: ReportConfirmationSubmission;
}

export function useConfirmReport() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ reportId, confirmation }: ConfirmReportVariables) => (
      api.confirmReport(reportId, confirmation)
    ),
    onSuccess: (_receipt, variables) => {
      void queryClient.invalidateQueries({ queryKey: ['contributor-reputation'] });
      queryClient.setQueryData<ActivePassengerReport[]>(
        ['active-passenger-reports', variables.journeyPointId],
        (current) => current?.filter((report) => report.id !== variables.reportId) ?? [],
      );
      queryClient.setQueriesData<ActivePassengerReport[]>(
        { queryKey: ['active-passenger-report-candidates'] },
        (current) => current?.filter((report) => report.id !== variables.reportId) ?? [],
      );
      if (api.hasConfiguredServer) {
        void queryClient.invalidateQueries({
          queryKey: ['active-passenger-reports', variables.journeyPointId],
        });
        void queryClient.invalidateQueries({
          queryKey: ['active-passenger-report-candidates'],
        });
        void invalidatePassengerEvidenceQueries(queryClient, variables.journeyPointId);
      }
    },
  });
}
