import type { Coordinate, ItineraryPreference, SavedJourney } from '@derech/contracts';
import * as Crypto from 'expo-crypto';

import { useStorage } from '@/hooks/use-storage';
import { isValidDepartureTime, normalizeWeekdays } from '@/saved/journey-schedule';

const STORAGE_KEY = 'favorites.journeys.v1';
const MAXIMUM_SAVED_JOURNEYS = 20;

export interface SaveJourneyInput {
  notificationReference?: string;
  title: string;
  origin: { label: string; coordinate: Coordinate };
  destination: { label: string; coordinate: Coordinate };
  departureTime: string;
  arriveBy?: boolean;
  weekdays: number[];
  accessible: boolean;
  preference?: ItineraryPreference;
  remindersEnabled: boolean;
  reminderNotificationIds?: string[];
}

export function useSavedJourneys() {
  const [journeys, setJourneys] = useStorage<SavedJourney[]>(STORAGE_KEY, []);

  function save(input: SaveJourneyInput) {
    const weekdays = normalizeWeekdays(input.weekdays);
    const title = input.title.trim().slice(0, 60);
    if (!title || !isValidDepartureTime(input.departureTime) || !weekdays.length) return undefined;
    const id = journeyIdentity(
      input.origin.coordinate,
      input.destination.coordinate,
      input.departureTime,
      weekdays,
      input.arriveBy ?? false,
    );
    const existing = journeys.find((journey) => journey.id === id);
    const now = new Date().toISOString();
    const journey: SavedJourney = {
      id,
      notificationReference: input.notificationReference
        ?? existing?.notificationReference
        ?? Crypto.randomUUID(),
      title,
      origin: input.origin,
      destination: input.destination,
      departureTime: input.departureTime,
      arriveBy: input.arriveBy ?? false,
      weekdays,
      accessible: input.accessible,
      preference: input.preference ?? 'recommended',
      remindersEnabled: input.remindersEnabled,
      reminderNotificationIds: input.reminderNotificationIds,
      savedAt: existing?.savedAt ?? now,
      updatedAt: now,
    };
    setJourneys([journey, ...journeys.filter((item) => item.id !== id)].slice(0, MAXIMUM_SAVED_JOURNEYS));
    return journey;
  }

  function remove(id: string) {
    setJourneys(journeys.filter((journey) => journey.id !== id));
  }

  function clear() {
    setJourneys([]);
  }

  return { journeys, save, remove, clear };
}

function journeyIdentity(
  origin: Coordinate,
  destination: Coordinate,
  time: string,
  weekdays: number[],
  arriveBy: boolean,
) {
  const endpoint = (coordinate: Coordinate) => `${coordinate.latitude.toFixed(5)},${coordinate.longitude.toFixed(5)}`;
  const legacyDepartureIdentity = `${endpoint(origin)}:${endpoint(destination)}:${time}:${weekdays.join('-')}`;
  return arriveBy ? `${legacyDepartureIdentity}:arrive` : legacyDepartureIdentity;
}
