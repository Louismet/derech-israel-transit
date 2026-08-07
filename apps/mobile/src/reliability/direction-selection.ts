import type { TransitDirectionId } from '@derech/contracts';

interface DirectionSelection {
  routeId: string;
  directionId: TransitDirectionId;
}

export function selectedDirectionForRoute(
  selection: DirectionSelection | undefined,
  routeId: string | undefined,
) {
  return selection && selection.routeId === routeId
    ? selection.directionId
    : undefined;
}
