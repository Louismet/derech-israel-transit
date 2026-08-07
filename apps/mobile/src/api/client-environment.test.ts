import { afterEach, describe, expect, it, vi } from 'vitest';

const fetchMock = vi.hoisted(() => vi.fn());

vi.mock('expo/fetch', () => ({ fetch: fetchMock }));
vi.mock('expo-crypto', () => ({
  CryptoDigestAlgorithm: { SHA256: 'SHA-256' },
  digestStringAsync: vi.fn(),
  randomUUID: vi.fn(() => 'a'.repeat(36)),
}));
vi.mock('expo-secure-store', () => ({
  WHEN_UNLOCKED_THIS_DEVICE_ONLY: 'WHEN_UNLOCKED_THIS_DEVICE_ONLY',
  getItemAsync: vi.fn(),
  setItemAsync: vi.fn(),
}));
vi.mock('react-native', () => ({ Platform: { OS: 'web' } }));

function response(environment?: string) {
  const headers = new Headers();
  if (environment !== undefined) {
    headers.set('X-Derech-Data-Environment', environment);
  }
  return {
    ok: true,
    status: 200,
    headers,
    json: vi.fn().mockResolvedValue([]),
  };
}

describe('API environment receipts', () => {
  afterEach(() => {
    fetchMock.mockReset();
    vi.unstubAllEnvs();
    vi.resetModules();
  });

  it('uses local fixtures only when no API URL is configured', async () => {
    vi.stubEnv('EXPO_PUBLIC_API_URL', '');
    const { api } = await import('./client');

    const capabilities = await api.sourceCapabilities();

    expect(api.dataEnvironment).toBe('local_demo');
    expect(api.localFixtureMode).toBe(true);
    expect(api.fixtureMode).toBe(true);
    expect(capabilities.length).toBeGreaterThan(0);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('does not treat a configured server as official until every response proves it', async () => {
    vi.stubEnv('EXPO_PUBLIC_API_URL', 'https://api.example.test/');
    const { api } = await import('./client');

    expect(api.dataEnvironment).toBe('server_unknown');
    expect(api.localFixtureMode).toBe(false);
    expect(api.fixtureMode).toBe(true);

    fetchMock.mockResolvedValueOnce(response('demo'));
    await api.verifyDataEnvironment();
    expect(api.dataEnvironment).toBe('server_demo');
    expect(api.fixtureMode).toBe(true);

    fetchMock.mockResolvedValueOnce(response('official'));
    await api.verifyDataEnvironment();
    expect(api.dataEnvironment).toBe('official');
    expect(api.fixtureMode).toBe(false);
    expect(fetchMock).toHaveBeenLastCalledWith(
      'https://api.example.test/v1/health',
      expect.any(Object),
    );

    fetchMock.mockResolvedValueOnce(response());
    await api.verifyDataEnvironment();
    expect(api.dataEnvironment).toBe('server_unknown');
    expect(api.fixtureMode).toBe(true);
  });
});
