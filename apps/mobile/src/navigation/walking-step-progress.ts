import type { NavigationLeg, NavigationStep } from '@derech/contracts';

export interface WalkingStepProgress {
  index: number;
  total: number;
  step: NavigationStep;
  hasNext: boolean;
}

export function walkingStepProgress(
  leg: NavigationLeg | undefined,
  requestedIndex: number,
): WalkingStepProgress | undefined {
  if (leg?.mode !== 'walk' || !leg.steps?.length) return undefined;

  const finiteIndex = Number.isFinite(requestedIndex) ? Math.floor(requestedIndex) : 0;
  const index = Math.min(Math.max(0, finiteIndex), leg.steps.length - 1);
  return {
    index,
    total: leg.steps.length,
    step: leg.steps[index],
    hasNext: index < leg.steps.length - 1,
  };
}

export function walkingDistanceLabel(distanceMeters: number) {
  const meters = Number.isFinite(distanceMeters) ? Math.max(0, Math.round(distanceMeters)) : 0;
  if (meters < 1_000) return `${meters} מטר`;

  const kilometers = meters / 1_000;
  const formatted = Number.isInteger(kilometers)
    ? kilometers.toFixed(0)
    : kilometers.toFixed(1).replace('.', ',');
  return `${formatted} ק״מ`;
}
