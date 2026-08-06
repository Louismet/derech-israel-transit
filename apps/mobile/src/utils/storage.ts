import 'expo-sqlite/localStorage/install';

type Listener = () => void;
const listeners = new Map<string, Set<Listener>>();
const snapshots = new Map<string, { raw: string | null; value: unknown }>();

export const storage = {
  get<T>(key: string, fallback: T): T {
    const raw = localStorage.getItem(key);
    const cached = snapshots.get(key);
    if (cached?.raw === raw) return cached.value as T;
    if (!raw) {
      snapshots.set(key, { raw: null, value: fallback });
      return fallback;
    }
    try {
      const value = JSON.parse(raw) as T;
      snapshots.set(key, { raw, value });
      return value;
    } catch {
      snapshots.set(key, { raw, value: fallback });
      return fallback;
    }
  },
  set<T>(key: string, value: T) {
    const raw = JSON.stringify(value);
    localStorage.setItem(key, raw);
    snapshots.set(key, { raw, value });
    listeners.get(key)?.forEach((listener) => listener());
  },
  subscribe(key: string, listener: Listener) {
    const group = listeners.get(key) ?? new Set<Listener>();
    group.add(listener);
    listeners.set(key, group);
    return () => group.delete(listener);
  },
};
