import type { Coordinate, NavigationLeg } from '@derech/contracts';

import { distanceMeters } from '../utils/geo';
import { walkingStepProgress } from './walking-step-progress';

export const WALKING_TURN_MAX_ACCURACY_METERS = 50;
export const WALKING_TURN_HINT_DISTANCE_METERS = 45;
export const WALKING_TURN_REQUIRED_SAMPLES = 2;

export interface WalkingTurnSample {
  coordinate: Coordinate;
  accuracyMeters: number;
  observedAt: number;
}

export interface WalkingTurnProximityState {
  targetKey: string;
  consecutiveSamples: number;
  distanceMeters: number;
  lastObservedAt: number;
}

export function walkingTurnTarget(
  leg: NavigationLeg | undefined,
  requestedIndex: number,
): Coordinate | undefined {
  const progress = walkingStepProgress(leg, requestedIndex);
  if (!progress) return undefined;

  const target = progress.hasNext
    ? leg?.steps?.[progress.index + 1]?.coordinate
    : leg?.geometry?.at(-1);
  return validCoordinate(target) ? target : undefined;
}

export function walkingTurnTargetKey(target: Coordinate | undefined) {
  return target ? `${target.latitude}:${target.longitude}` : 'none';
}

export function updateWalkingTurnProximity(
  previous: WalkingTurnProximityState | undefined,
  target: Coordinate | undefined,
  sample: WalkingTurnSample,
): WalkingTurnProximityState | undefined {
  if (!validCoordinate(target) || !validCoordinate(sample.coordinate)) return undefined;

  const targetKey = walkingTurnTargetKey(target);
  const distance = distanceMeters(sample.coordinate, target);
  const accurate = Number.isFinite(sample.accuracyMeters)
    && sample.accuracyMeters >= 0
    && sample.accuracyMeters <= WALKING_TURN_MAX_ACCURACY_METERS;
  const close = Number.isFinite(distance) && distance <= WALKING_TURN_HINT_DISTANCE_METERS;
  const sameTarget = previous?.targetKey === targetKey;
  const observedAt = Number.isFinite(sample.observedAt) ? sample.observedAt : 0;
  let consecutiveSamples = 0;
  if (accurate && close) {
    if (!sameTarget) consecutiveSamples = 1;
    else if (observedAt > previous.lastObservedAt) {
      consecutiveSamples = previous.consecutiveSamples + 1;
    } else {
      consecutiveSamples = previous.consecutiveSamples;
    }
  }

  return {
    targetKey,
    consecutiveSamples,
    distanceMeters: distance,
    lastObservedAt: sameTarget ? Math.max(observedAt, previous.lastObservedAt) : observedAt,
  };
}

export function shouldSuggestWalkingTurn(state: WalkingTurnProximityState | undefined) {
  return (state?.consecutiveSamples ?? 0) >= WALKING_TURN_REQUIRED_SAMPLES;
}

function validCoordinate(coordinate: Coordinate | undefined): coordinate is Coordinate {
  return Boolean(
    coordinate
    && Number.isFinite(coordinate.latitude)
    && Number.isFinite(coordinate.longitude)
    && Math.abs(coordinate.latitude) <= 90
    && Math.abs(coordinate.longitude) <= 180,
  );
}
