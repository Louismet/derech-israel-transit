import { beforeAll, expect, it, vi } from 'vitest';

vi.mock('expo-sqlite/localStorage/install', () => ({}));

const values = new Map<string, string>();

beforeAll(() => {
  vi.stubGlobal('localStorage', {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => values.set(key, value),
  });
});

it('returns a stable snapshot after storing structured data', async () => {
  const { storage } = await import('./storage');
  const favoriteStops = [{ id: 'stop:1', name: 'מסוף ארלוזורוב' }];

  storage.set('test.favorites', favoriteStops);

  expect(storage.get('test.favorites', [])).toBe(favoriteStops);
  expect(storage.get('test.favorites', [])).toBe(favoriteStops);
});

it('caches parsed snapshots and notifies subscribers once', async () => {
  const { storage } = await import('./storage');
  values.set('test.seeded', JSON.stringify([{ id: 'stop:2' }]));
  const listener = vi.fn();
  const unsubscribe = storage.subscribe('test.seeded', listener);

  const first = storage.get('test.seeded', []);
  expect(storage.get('test.seeded', [])).toBe(first);

  storage.set('test.seeded', [{ id: 'stop:3' }]);
  expect(listener).toHaveBeenCalledOnce();
  unsubscribe();
});
