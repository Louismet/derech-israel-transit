import type { FavoriteLine, ReliabilitySummary } from '@derech/contracts';

import { useStorage } from '@/hooks/use-storage';

const STORAGE_KEY = 'favorites.lines.v1';
const MAXIMUM_FAVORITE_LINES = 30;

export function useFavoriteLines() {
  const [lines, setLines] = useStorage<FavoriteLine[]>(STORAGE_KEY, []);

  function isFavorite(lineId: string) {
    return lines.some((line) => line.id === lineId);
  }

  function toggle(line: ReliabilitySummary) {
    if (isFavorite(line.lineId)) {
      setLines(lines.filter((item) => item.id !== line.lineId));
      return;
    }
    setLines([{
      id: line.lineId,
      label: line.lineLabel,
      operator: line.operator,
      mode: line.mode,
      savedAt: new Date().toISOString(),
    }, ...lines].slice(0, MAXIMUM_FAVORITE_LINES));
  }

  function clear() {
    setLines([]);
  }

  return { lines, isFavorite, toggle, clear };
}
