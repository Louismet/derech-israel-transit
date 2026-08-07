import type { QueryClient } from '@tanstack/react-query';

export async function invalidatePassengerEvidenceQueries(
  queryClient: QueryClient,
  journeyPointId: string,
) {
  await Promise.all([
    queryClient.invalidateQueries({ queryKey: ['journey-point', journeyPointId] }),
    queryClient.invalidateQueries({ queryKey: ['journey-points'] }),
    queryClient.invalidateQueries({ queryKey: ['nearby'] }),
    queryClient.invalidateQueries({ queryKey: ['stop-departures'] }),
    queryClient.invalidateQueries({ queryKey: ['active-passenger-report-candidates'] }),
    queryClient.invalidateQueries({ queryKey: ['issue-patterns'] }),
  ]);
}
