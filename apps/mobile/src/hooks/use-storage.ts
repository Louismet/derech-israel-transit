import { useCallback, useSyncExternalStore } from 'react';

import { storage } from '@/utils/storage';

export function useStorage<T>(key: string, fallback: T): [T, (value: T) => void] {
  const value = useSyncExternalStore(
    (listener) => storage.subscribe(key, listener),
    () => storage.get(key, fallback),
    () => fallback,
  );
  const setValue = useCallback((next: T) => storage.set(key, next), [key]);
  return [value, setValue];
}
