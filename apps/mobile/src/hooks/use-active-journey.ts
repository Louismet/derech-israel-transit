import type { Itinerary } from '@derech/contracts';
import { useCallback } from 'react';

import { useStorage } from '@/hooks/use-storage';
import {
  createActiveJourneySnapshot,
  type ActiveJourneySnapshot,
  type ActiveJourneySnapshotCopy,
} from '@/navigation/active-journey-snapshot';
import { cancelActiveJourneyAlerts } from '@/notifications/active-journey-alerts';

interface ActiveJourneyProgress {
  itineraryId: string;
  currentStep: number;
  currentWalkingStep?: number;
  startedAt: string;
  updatedAt: string;
  alertsEnabled?: boolean;
  alertNotificationIds?: string[];
  snapshot?: ActiveJourneySnapshot;
}

const STORAGE_KEY = 'journey.active-progress';

export function useActiveJourney(itineraryId?: string) {
  const [saved, setSaved] = useStorage<ActiveJourneyProgress | null>(STORAGE_KEY, null);
  const effectiveItineraryId = itineraryId ?? saved?.itineraryId;
  const matches = Boolean(effectiveItineraryId && saved?.itineraryId === effectiveItineraryId);
  const currentStep = matches ? saved?.currentStep ?? 0 : 0;
  const currentWalkingStep = matches ? saved?.currentWalkingStep ?? 0 : 0;

  const storeSnapshot = useCallback(async (
    itinerary: Itinerary,
    copy: ActiveJourneySnapshotCopy,
    resetProgress: boolean,
  ) => {
    const now = new Date().toISOString();
    const sameJourney = saved?.itineraryId === itinerary.id;
    if (resetProgress || !sameJourney) {
      await cancelActiveJourneyAlerts(saved?.alertNotificationIds);
    }
    setSaved({
      itineraryId: itinerary.id,
      currentStep: resetProgress || !sameJourney ? 0 : saved.currentStep,
      currentWalkingStep: resetProgress || !sameJourney ? 0 : saved.currentWalkingStep ?? 0,
      startedAt: resetProgress || !sameJourney ? now : saved.startedAt,
      updatedAt: now,
      alertsEnabled: !resetProgress && sameJourney ? saved.alertsEnabled : false,
      alertNotificationIds: !resetProgress && sameJourney
        ? saved.alertNotificationIds
        : undefined,
      snapshot: createActiveJourneySnapshot(itinerary, copy, now),
    });
  }, [saved, setSaved]);

  const start = useCallback(
    (itinerary: Itinerary, copy: ActiveJourneySnapshotCopy) => (
      storeSnapshot(itinerary, copy, true)
    ),
    [storeSnapshot],
  );

  const refreshSnapshot = useCallback(
    (itinerary: Itinerary, copy: ActiveJourneySnapshotCopy) => (
      storeSnapshot(itinerary, copy, false)
    ),
    [storeSnapshot],
  );

  function setCurrentStep(step: number, preserveAlerts = true) {
    if (!effectiveItineraryId) return;
    const now = new Date().toISOString();
    setSaved({
      itineraryId: effectiveItineraryId,
      currentStep: Math.max(0, step),
      currentWalkingStep: 0,
      startedAt: matches && saved ? saved.startedAt : now,
      updatedAt: now,
      alertsEnabled: preserveAlerts && matches ? saved?.alertsEnabled : false,
      alertNotificationIds: preserveAlerts && matches ? saved?.alertNotificationIds : undefined,
      snapshot: matches ? saved?.snapshot : undefined,
    });
  }

  function setCurrentWalkingStep(step: number) {
    if (!effectiveItineraryId) return;
    const now = new Date().toISOString();
    setSaved({
      itineraryId: effectiveItineraryId,
      currentStep,
      currentWalkingStep: Math.max(0, Math.floor(Number.isFinite(step) ? step : 0)),
      startedAt: matches && saved ? saved.startedAt : now,
      updatedAt: now,
      alertsEnabled: matches ? saved?.alertsEnabled : false,
      alertNotificationIds: matches ? saved?.alertNotificationIds : undefined,
      snapshot: matches ? saved?.snapshot : undefined,
    });
  }

  function setAlerts(notificationIds: string[]) {
    if (!effectiveItineraryId) return;
    const now = new Date().toISOString();
    setSaved({
      itineraryId: effectiveItineraryId,
      currentStep,
      currentWalkingStep,
      startedAt: matches && saved ? saved.startedAt : now,
      updatedAt: now,
      alertsEnabled: notificationIds.length > 0,
      alertNotificationIds: notificationIds,
      snapshot: matches ? saved?.snapshot : undefined,
    });
  }

  function clear() {
    setSaved(null);
  }

  return {
    currentStep,
    currentWalkingStep,
    setCurrentStep,
    setCurrentWalkingStep,
    clear,
    restored: matches,
    snapshot: matches ? saved?.snapshot : undefined,
    updatedAt: matches ? saved?.updatedAt : undefined,
    alertsEnabled: Boolean(matches && saved?.alertsEnabled),
    alertNotificationIds: matches ? saved?.alertNotificationIds ?? [] : [],
    setAlerts,
    start,
    refreshSnapshot,
  };
}
