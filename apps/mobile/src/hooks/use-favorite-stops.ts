import type { FavoriteStop, NearbyPoint } from '@derech/contracts';

import { useStorage } from '@/hooks/use-storage';

const STORAGE_KEY = 'favorites.stops';
type FavoriteStopCandidate = Pick<NearbyPoint, 'id' | 'name' | 'secondaryName' | 'modes'>;

export function useFavoriteStops() {
  const [favorites, setFavorites] = useStorage<FavoriteStop[]>(STORAGE_KEY, []);

  function isFavorite(pointId: string) {
    return favorites.some((item) => item.id === pointId);
  }

  function toggle(point: FavoriteStopCandidate) {
    if (isFavorite(point.id)) {
      setFavorites(favorites.filter((item) => item.id !== point.id));
      return;
    }
    setFavorites([
      ...favorites,
      {
        id: point.id,
        name: point.name,
        secondaryName: point.secondaryName,
        modes: point.modes,
        savedAt: new Date().toISOString(),
      },
    ]);
  }

  function clear() {
    setFavorites([]);
  }

  return { favorites, isFavorite, toggle, clear };
}
