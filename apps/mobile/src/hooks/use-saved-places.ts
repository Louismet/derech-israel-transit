import type { PlaceSearchItem, SavedPlace } from '@derech/contracts';

import { useStorage } from '@/hooks/use-storage';

const STORAGE_KEY = 'favorites.places.v1';
const MAXIMUM_SAVED_PLACES = 30;

export function useSavedPlaces() {
  const [places, setPlaces] = useStorage<SavedPlace[]>(STORAGE_KEY, []);

  function isSaved(id: string) {
    return places.some((place) => place.id === id);
  }

  function save(place: PlaceSearchItem) {
    const saved: SavedPlace = {
      id: place.id,
      label: place.label,
      address: place.address,
      coordinate: place.coordinate,
      savedAt: new Date().toISOString(),
    };
    setPlaces([saved, ...places.filter((item) => item.id !== place.id)].slice(0, MAXIMUM_SAVED_PLACES));
  }

  function remove(id: string) {
    setPlaces(places.filter((place) => place.id !== id));
  }

  function clear() {
    setPlaces([]);
  }

  return { places, isSaved, save, remove, clear };
}
