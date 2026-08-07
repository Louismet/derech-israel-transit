import { QueryClient } from '@tanstack/react-query';
import { expect, it } from 'vitest';

import { invalidatePassengerEvidenceQueries } from './passenger-evidence-queries';

it('invalidates the exact journey and every nearby result after passenger evidence changes', async () => {
  const queryClient = new QueryClient();
  queryClient.setQueryData(['journey-point', 'jp-a'], { arrival: 'a' });
  queryClient.setQueryData(['journey-point', 'jp-b'], { arrival: 'b' });
  queryClient.setQueryData(['journey-points', ['jp-a', 'jp-b']], { journeys: [] });
  queryClient.setQueryData(['nearby', 32.08, 34.79], [{ id: 'stop-a' }]);
  queryClient.setQueryData(['stop-departures', 'stop-a'], { arrivals: [] });
  queryClient.setQueryData(['active-passenger-report-candidates', ['jp-a']], []);
  queryClient.setQueryData(['issue-patterns', 'route-a', 1], { patterns: [] });
  queryClient.setQueryData(['reliability', 'route-a'], { operated: 90 });

  await invalidatePassengerEvidenceQueries(queryClient, 'jp-a');

  expect(queryClient.getQueryState(['journey-point', 'jp-a'])?.isInvalidated).toBe(true);
  expect(queryClient.getQueryState(['nearby', 32.08, 34.79])?.isInvalidated).toBe(true);
  expect(queryClient.getQueryState(['stop-departures', 'stop-a'])?.isInvalidated).toBe(true);
  expect(queryClient.getQueryState(['journey-points', ['jp-a', 'jp-b']])?.isInvalidated).toBe(true);
  expect(queryClient.getQueryState(['active-passenger-report-candidates', ['jp-a']])?.isInvalidated).toBe(true);
  expect(queryClient.getQueryState(['issue-patterns', 'route-a', 1])?.isInvalidated).toBe(true);
  expect(queryClient.getQueryState(['journey-point', 'jp-b'])?.isInvalidated).toBe(false);
  expect(queryClient.getQueryState(['reliability', 'route-a'])?.isInvalidated).toBe(false);
});
