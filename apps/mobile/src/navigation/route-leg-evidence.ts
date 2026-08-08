import type { NavigationLeg } from '@derech/contracts';

export function vehicleEvidenceStatus(
  leg: Pick<NavigationLeg, 'mode' | 'status'>,
): NavigationLeg['status'] | undefined {
  return leg.mode === 'walk' ? undefined : leg.status;
}
