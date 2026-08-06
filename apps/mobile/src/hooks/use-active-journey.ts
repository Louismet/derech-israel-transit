import { useEffect } from 'react';

import { useStorage } from '@/hooks/use-storage';

interface ActiveJourneyProgress {
  itineraryId: string;
  currentStep: number;
  startedAt: string;
  updatedAt: string;
}

const STORAGE_KEY = 'journey.active-progress';

export function useActiveJourney(itineraryId?: string) {
  const [saved, setSaved] = useStorage<ActiveJourneyProgress | null>(STORAGE_KEY, null);
  const matches = Boolean(itineraryId && saved?.itineraryId === itineraryId);
  const currentStep = matches ? saved?.currentStep ?? 0 : 0;

  useEffect(() => {
    if (!itineraryId || matches) return;
    const now = new Date().toISOString();
    setSaved({ itineraryId, currentStep: 0, startedAt: now, updatedAt: now });
  }, [itineraryId, matches, setSaved]);

  function setCurrentStep(step: number) {
    if (!itineraryId) return;
    const now = new Date().toISOString();
    setSaved({
      itineraryId,
      currentStep: Math.max(0, step),
      startedAt: matches && saved ? saved.startedAt : now,
      updatedAt: now,
    });
  }

  function clear() {
    setSaved(null);
  }

  return { currentStep, setCurrentStep, clear, restored: matches };
}
