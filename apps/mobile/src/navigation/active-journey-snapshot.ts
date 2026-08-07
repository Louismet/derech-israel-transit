import type { Itinerary, NavigationLeg } from '@derech/contracts';

export interface ActiveJourneySnapshot {
  version: 1;
  itinerary: Itinerary;
  originLabel: string;
  destinationLabel: string;
  savedAt: string;
}

export interface ActiveJourneySnapshotCopy {
  originLabel?: string;
  destinationLabel?: string;
}

export function createActiveJourneySnapshot(
  itinerary: Itinerary,
  copy: ActiveJourneySnapshotCopy,
  savedAt = new Date().toISOString(),
): ActiveJourneySnapshot {
  return {
    version: 1,
    itinerary: {
      ...itinerary,
      legs: itinerary.legs.map(sanitizeLeg),
    },
    originLabel: reviewedLabel(copy.originLabel, itinerary.legs[0]?.from, 'נקודת המוצא'),
    destinationLabel: reviewedLabel(
      copy.destinationLabel,
      itinerary.legs.at(-1)?.to,
      'היעד',
    ),
    savedAt,
  };
}

function sanitizeLeg(leg: NavigationLeg): NavigationLeg {
  return {
    ...leg,
    status: leg.mode === 'walk' ? 'scheduled_only' : 'data_unavailable',
    geometry: undefined,
    steps: leg.steps?.map(({ coordinate: _coordinate, ...step }) => step),
  };
}

function reviewedLabel(primary: string | undefined, fallback: string | undefined, defaultLabel: string) {
  return primary?.trim().slice(0, 80) || fallback?.trim().slice(0, 80) || defaultLabel;
}
