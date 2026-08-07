import type { Itinerary } from '@derech/contracts';

import type { ActiveJourneySnapshot } from '@/navigation/active-journey-snapshot';

interface ActiveItinerarySelectionInput {
  availableItineraries?: Itinerary[];
  requestedId?: string;
  snapshot?: ActiveJourneySnapshot;
  rerouteRequested: boolean;
  reroutedItinerary?: Itinerary;
}

export function selectActiveItinerary({
  availableItineraries,
  requestedId,
  snapshot,
  rerouteRequested,
  reroutedItinerary,
}: ActiveItinerarySelectionInput) {
  const freshItinerary = rerouteRequested
    ? reroutedItinerary
    : availableItineraries?.find((item) => item.id === requestedId);
  const restoredItinerary = snapshot && snapshot.itinerary.id === requestedId
    ? snapshot.itinerary
    : undefined;

  return {
    itinerary: freshItinerary ?? restoredItinerary,
    freshItinerary,
    usingSnapshot: Boolean(restoredItinerary && !freshItinerary),
  };
}
