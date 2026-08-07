import { describe, expect, it } from 'vitest';

import { fixturePlan } from '../data/fixtures';
import { selectActiveItinerary } from './active-itinerary-selection';
import { createActiveJourneySnapshot } from './active-journey-snapshot';

const first = fixturePlan.itineraries[0];
const second = fixturePlan.itineraries[1];
const snapshot = createActiveJourneySnapshot(first, {
  originLabel: 'תל אביב',
  destinationLabel: 'יפו',
});

describe('selectActiveItinerary', () => {
  it('selects only the exact requested itinerary from fresh results', () => {
    const selected = selectActiveItinerary({
      availableItineraries: [second, first],
      requestedId: first.id,
      rerouteRequested: false,
    });

    expect(selected.itinerary?.id).toBe(first.id);
    expect(selected.usingSnapshot).toBe(false);
  });

  it('never substitutes the first available itinerary when the requested one disappeared', () => {
    const selected = selectActiveItinerary({
      availableItineraries: [second],
      requestedId: first.id,
      rerouteRequested: false,
    });

    expect(selected.itinerary).toBeUndefined();
  });

  it('restores a matching private snapshot when fresh results do not contain the route', () => {
    const selected = selectActiveItinerary({
      availableItineraries: [second],
      requestedId: first.id,
      snapshot,
      rerouteRequested: false,
    });

    expect(selected.itinerary?.id).toBe(first.id);
    expect(selected.usingSnapshot).toBe(true);
  });

  it('accepts a different itinerary only after an explicit reroute', () => {
    const selected = selectActiveItinerary({
      availableItineraries: [first],
      requestedId: first.id,
      snapshot,
      rerouteRequested: true,
      reroutedItinerary: second,
    });

    expect(selected.itinerary?.id).toBe(second.id);
    expect(selected.usingSnapshot).toBe(false);
  });
});
