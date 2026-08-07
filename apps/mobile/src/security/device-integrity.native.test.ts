import { beforeEach, describe, expect, it, vi } from 'vitest';

const appIntegrity = vi.hoisted(() => ({
  isSupported: true,
  generateKeyAsync: vi.fn(),
  attestKeyAsync: vi.fn(),
  generateAssertionAsync: vi.fn(),
  prepareIntegrityTokenProviderAsync: vi.fn(),
  requestIntegrityCheckAsync: vi.fn(),
}));

const secureStore = vi.hoisted(() => ({
  getItemAsync: vi.fn(),
  setItemAsync: vi.fn(),
  deleteItemAsync: vi.fn(),
  WHEN_UNLOCKED_THIS_DEVICE_ONLY: 'WHEN_UNLOCKED_THIS_DEVICE_ONLY',
}));

const platform = vi.hoisted(() => ({ OS: 'ios' }));

vi.mock('@expo/app-integrity', () => appIntegrity);
vi.mock('expo-secure-store', () => secureStore);
vi.mock('react-native', () => ({ Platform: platform }));
vi.mock('expo-crypto', () => ({
  CryptoDigestAlgorithm: { SHA256: 'SHA-256' },
  digestStringAsync: vi.fn().mockResolvedValue('h'.repeat(64)),
}));

const oldKey = 'b2xkLWtleS0wMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=';
const newKey = 'bmV3LWtleS0wMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=';

beforeEach(() => {
  vi.resetModules();
  vi.clearAllMocks();
  vi.stubEnv('EXPO_PUBLIC_APP_ATTEST_ENABLED', 'true');
  vi.stubEnv('EXPO_PUBLIC_GOOGLE_CLOUD_PROJECT_NUMBER', '');
  platform.OS = 'ios';
  appIntegrity.isSupported = true;
  appIntegrity.generateKeyAsync.mockResolvedValue(newKey);
  appIntegrity.attestKeyAsync.mockResolvedValue('attestation-object');
  appIntegrity.generateAssertionAsync.mockResolvedValue('assertion-object');
  secureStore.getItemAsync.mockResolvedValue(null);
  secureStore.setItemAsync.mockResolvedValue(undefined);
  secureStore.deleteItemAsync.mockResolvedValue(undefined);
});

describe('iPhone App Attest client', () => {
  it('creates the Secure Enclave key during prewarm and registers it only once', async () => {
    const { createDeviceIntegrityProof, prewarmDeviceIntegrity } = await import(
      './device-integrity.native'
    );
    const requestChallenge = vi
      .fn()
      .mockResolvedValueOnce({ id: 'r'.repeat(36), challenge: 'register', expiresAt: '' })
      .mockResolvedValueOnce({ id: 'a'.repeat(36), challenge: 'action', expiresAt: '' });
    const registerKey = vi.fn().mockResolvedValue({
      registered: true,
      environment: 'development',
      registeredAt: '',
    });

    await prewarmDeviceIntegrity();
    const proof = await createDeviceIntegrityProof(
      'report.submit',
      'b'.repeat(64),
      requestChallenge,
      registerKey,
    );

    expect(appIntegrity.generateKeyAsync).toHaveBeenCalledOnce();
    expect(requestChallenge).toHaveBeenNthCalledWith(1, {
      action: 'ios.register',
      bodyHash: 'h'.repeat(64),
    });
    expect(appIntegrity.attestKeyAsync).toHaveBeenCalledWith(newKey, 'register');
    expect(registerKey).toHaveBeenCalledWith({
      challengeId: 'r'.repeat(36),
      keyId: newKey,
      attestationObject: 'attestation-object',
    });
    expect(requestChallenge).toHaveBeenNthCalledWith(2, {
      action: 'report.submit',
      bodyHash: 'b'.repeat(64),
    });
    expect(proof).toEqual({
      platform: 'ios',
      challengeId: 'a'.repeat(36),
      keyId: newKey,
      assertion: 'assertion-object',
    });
    expect(secureStore.setItemAsync).toHaveBeenLastCalledWith(
      'derech-ios-app-attest-v1',
      JSON.stringify({ version: 1, keyId: newKey, registered: true }),
      { keychainAccessible: 'WHEN_UNLOCKED_THIS_DEVICE_ONLY' },
    );
  });

  it('reuses a registered key without asking Apple to attest it again', async () => {
    secureStore.getItemAsync.mockResolvedValue(
      JSON.stringify({ version: 1, keyId: oldKey, registered: true }),
    );
    const { createDeviceIntegrityProof } = await import('./device-integrity.native');
    const requestChallenge = vi.fn().mockResolvedValue({
      id: 'a'.repeat(36),
      challenge: 'action',
      expiresAt: '',
    });
    const registerKey = vi.fn();

    const proof = await createDeviceIntegrityProof(
      'report.confirm',
      'b'.repeat(64),
      requestChallenge,
      registerKey,
    );

    expect(appIntegrity.generateKeyAsync).not.toHaveBeenCalled();
    expect(appIntegrity.attestKeyAsync).not.toHaveBeenCalled();
    expect(registerKey).not.toHaveBeenCalled();
    expect(appIntegrity.generateAssertionAsync).toHaveBeenCalledWith(oldKey, 'action');
    expect(proof?.platform).toBe('ios');
  });

  it('replaces an invalid local key and requests a fresh action challenge', async () => {
    secureStore.getItemAsync
      .mockResolvedValueOnce(JSON.stringify({ version: 1, keyId: oldKey, registered: true }))
      .mockResolvedValueOnce(null);
    appIntegrity.generateAssertionAsync
      .mockRejectedValueOnce(new Error('ERR_APP_INTEGRITY_INVALID_KEY'))
      .mockResolvedValueOnce('new-assertion');
    const { createDeviceIntegrityProof } = await import('./device-integrity.native');
    const requestChallenge = vi
      .fn()
      .mockResolvedValueOnce({ id: '1'.repeat(36), challenge: 'old-action', expiresAt: '' })
      .mockResolvedValueOnce({ id: '2'.repeat(36), challenge: 'register', expiresAt: '' })
      .mockResolvedValueOnce({ id: '3'.repeat(36), challenge: 'new-action', expiresAt: '' });
    const registerKey = vi.fn().mockResolvedValue({
      registered: true,
      environment: 'development',
      registeredAt: '',
    });

    const proof = await createDeviceIntegrityProof(
      'report.submit',
      'b'.repeat(64),
      requestChallenge,
      registerKey,
    );

    expect(secureStore.deleteItemAsync).toHaveBeenCalledWith('derech-ios-app-attest-v1');
    expect(appIntegrity.generateKeyAsync).toHaveBeenCalledOnce();
    expect(registerKey).toHaveBeenCalledOnce();
    expect(appIntegrity.generateAssertionAsync).toHaveBeenNthCalledWith(1, oldKey, 'old-action');
    expect(appIntegrity.generateAssertionAsync).toHaveBeenNthCalledWith(2, newKey, 'new-action');
    expect(proof).toMatchObject({
      platform: 'ios',
      challengeId: '3'.repeat(36),
      keyId: newKey,
      assertion: 'new-assertion',
    });
  });

  it('does not create a platform proof when App Attest is unavailable', async () => {
    appIntegrity.isSupported = false;
    const { createDeviceIntegrityProof, prewarmDeviceIntegrity } = await import(
      './device-integrity.native'
    );
    const requestChallenge = vi.fn();
    const registerKey = vi.fn();

    await prewarmDeviceIntegrity();
    const proof = await createDeviceIntegrityProof(
      'report.submit',
      'b'.repeat(64),
      requestChallenge,
      registerKey,
    );

    expect(proof).toBeUndefined();
    expect(requestChallenge).not.toHaveBeenCalled();
    expect(secureStore.getItemAsync).not.toHaveBeenCalled();
  });
});
