import 'expo-sqlite/localStorage/install';

type Listener = () => void;
const listeners = new Map<string, Set<Listener>>();

export const storage = {
  get<T>(key: string, fallback: T): T {
    const value = localStorage.getItem(key);
    if (!value) return fallback;
    try {
      return JSON.parse(value) as T;
    } catch {
      return fallback;
    }
  },
  set<T>(key: string, value: T) {
    localStorage.setItem(key, JSON.stringify(value));
    listeners.get(key)?.forEach((listener) => listener());
  },
  subscribe(key: string, listener: Listener) {
    const group = listeners.get(key) ?? new Set<Listener>();
    group.add(listener);
    listeners.set(key, group);
    return () => group.delete(listener);
  },
};

