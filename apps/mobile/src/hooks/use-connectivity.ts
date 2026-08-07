import type { Arrival, Itinerary } from '@derech/contracts';
import { onlineManager } from '@tanstack/react-query';
import { useSyncExternalStore } from 'react';

export function useOnlineStatus() {
  return useSyncExternalStore(
    (listener) => onlineManager.subscribe(listener),
    () => onlineManager.isOnline(),
    () => true,
  );
}

export function arrivalWithoutLiveEvidence(arrival: Arrival, online: boolean): Arrival {
  if (online) return arrival;
  return {
    ...arrival,
    status: 'data_unavailable',
    feedHealth: 'outage',
    sourceLabel: 'עותק שמור · אין אימות חי',
    observedAt: undefined,
    confidence: undefined,
    riskAdvisory: undefined,
    communityEvidence: undefined,
    officialServiceAlerts: undefined,
  };
}

export function itineraryWithoutLiveEvidence(
  itinerary: Itinerary,
  online: boolean,
): Itinerary {
  if (online) return itinerary;
  return {
    ...itinerary,
    legs: itinerary.legs.map((leg) => ({
      ...leg,
      status: leg.mode === 'walk' ? 'scheduled_only' : 'data_unavailable',
    })),
  };
}
