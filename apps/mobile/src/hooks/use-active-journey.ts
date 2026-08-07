import { useEffect } from 'react';

import { useStorage } from '@/hooks/use-storage';
import { cancelActiveJourneyAlerts } from '@/notifications/active-journey-alerts';

interface ActiveJourneyProgress {
  itineraryId: string;
  currentStep: number;
  startedAt: string;
  updatedAt: string;
  alertsEnabled?: boolean;
  alertNotificationIds?: string[];
}

const STORAGE_KEY = 'journey.active-progress';

export function useActiveJourney(itineraryId?: string) {
  const [saved, setSaved] = useStorage<ActiveJourneyProgress | null>(STORAGE_KEY, null);
  const matches = Boolean(itineraryId && saved?.itineraryId === itineraryId);
  const currentStep = matches ? saved?.currentStep ?? 0 : 0;

  useEffect(() => {
    if (!itineraryId || matches) return;
    const now = new Date().toISOString();
    void cancelActiveJourneyAlerts(saved?.alertNotificationIds).finally(() => {
      setSaved({ itineraryId, currentStep: 0, startedAt: now, updatedAt: now });
    });
  }, [itineraryId, matches, saved, setSaved]);

  function setCurrentStep(step: number, preserveAlerts = true) {
    if (!itineraryId) return;
    const now = new Date().toISOString();
    setSaved({
      itineraryId,
      currentStep: Math.max(0, step),
      startedAt: matches && saved ? saved.startedAt : now,
      updatedAt: now,
      alertsEnabled: preserveAlerts && matches ? saved?.alertsEnabled : false,
      alertNotificationIds: preserveAlerts && matches ? saved?.alertNotificationIds : undefined,
    });
  }

  function setAlerts(notificationIds: string[]) {
    if (!itineraryId) return;
    const now = new Date().toISOString();
    setSaved({
      itineraryId,
      currentStep,
      startedAt: matches && saved ? saved.startedAt : now,
      updatedAt: now,
      alertsEnabled: notificationIds.length > 0,
      alertNotificationIds: notificationIds,
    });
  }

  function clear() {
    setSaved(null);
  }

  return {
    currentStep,
    setCurrentStep,
    clear,
    restored: matches,
    alertsEnabled: Boolean(matches && saved?.alertsEnabled),
    alertNotificationIds: matches ? saved?.alertNotificationIds ?? [] : [],
    setAlerts,
  };
}
