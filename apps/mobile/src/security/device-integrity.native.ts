import type {
  DeviceIntegrityAction,
  DeviceIntegrityChallengeRequest,
  DeviceIntegrityChallengeResponse,
  DeviceIntegrityProof,
  IosAppAttestRegistration,
  IosAppAttestRegistrationResponse,
} from '@derech/contracts';
import * as AppIntegrity from '@expo/app-integrity';
import { Platform } from 'react-native';
import * as SecureStore from 'expo-secure-store';

import { iosRegistrationBodyHash } from './attestation-hash';

const cloudProjectNumber = process.env.EXPO_PUBLIC_GOOGLE_CLOUD_PROJECT_NUMBER?.trim();
const iosAppAttestEnabled = process.env.EXPO_PUBLIC_APP_ATTEST_ENABLED === 'true';
const iosStateStorageKey = 'derech-ios-app-attest-v1';
let providerPreparation: Promise<void> | undefined;
let iosStatePreparation: Promise<IosAppAttestState> | undefined;

type IntegrityChallengeRequester = (
  request: DeviceIntegrityChallengeRequest,
) => Promise<DeviceIntegrityChallengeResponse>;

type IosRegistrationRequester = (
  request: IosAppAttestRegistration,
) => Promise<IosAppAttestRegistrationResponse>;

interface IosAppAttestState {
  version: 1;
  keyId: string;
  registered: boolean;
}

export async function prewarmDeviceIntegrity(): Promise<void> {
  if (Platform.OS === 'android' && cloudProjectNumber) {
    await prepareProvider();
  } else if (iosIsAvailable()) {
    await iosState();
  }
}

export async function createDeviceIntegrityProof(
  action: DeviceIntegrityAction,
  bodyHash: string,
  requestChallenge: IntegrityChallengeRequester,
  registerIosKey: IosRegistrationRequester,
): Promise<DeviceIntegrityProof | undefined> {
  if (Platform.OS === 'ios') {
    if (!iosIsAvailable()) return undefined;
    return createIosProof(action, bodyHash, requestChallenge, registerIosKey);
  }
  if (Platform.OS !== 'android' || !cloudProjectNumber) return undefined;
  try {
    await prepareProvider();
    const challenge = await requestChallenge({ action, bodyHash });
    let token: string;
    try {
      token = await AppIntegrity.requestIntegrityCheckAsync(challenge.challenge);
    } catch (error) {
      if (!isExpiredProvider(error)) throw error;
      providerPreparation = undefined;
      await prepareProvider();
      token = await AppIntegrity.requestIntegrityCheckAsync(challenge.challenge);
    }
    return {
      platform: 'android',
      challengeId: challenge.id,
      token,
    };
  } catch {
    throw new Error('לא ניתן לאמת כרגע שזו גרסה רשמית של האפליקציה. נסו שוב בעוד רגע.');
  }
}

async function createIosProof(
  action: DeviceIntegrityAction,
  bodyHash: string,
  requestChallenge: IntegrityChallengeRequester,
  registerIosKey: IosRegistrationRequester,
): Promise<DeviceIntegrityProof> {
  try {
    let state = await ensureIosRegistration(requestChallenge, registerIosKey);
    let challenge = await requestChallenge({ action, bodyHash });
    let assertion: string;
    try {
      assertion = await AppIntegrity.generateAssertionAsync(state.keyId, challenge.challenge);
    } catch (error) {
      if (!isInvalidIosKey(error)) throw error;
      await resetIosState();
      state = await ensureIosRegistration(requestChallenge, registerIosKey);
      challenge = await requestChallenge({ action, bodyHash });
      assertion = await AppIntegrity.generateAssertionAsync(state.keyId, challenge.challenge);
    }
    return {
      platform: 'ios',
      challengeId: challenge.id,
      keyId: state.keyId,
      assertion,
    };
  } catch {
    throw new Error('לא ניתן לאמת כרגע שזו גרסת iPhone רשמית. נסו שוב בעוד רגע.');
  }
}

async function ensureIosRegistration(
  requestChallenge: IntegrityChallengeRequester,
  registerIosKey: IosRegistrationRequester,
): Promise<IosAppAttestState> {
  const state = await iosState();
  if (state.registered) return state;
  const bodyHash = await iosRegistrationBodyHash(state.keyId);
  const challenge = await requestChallenge({ action: 'ios.register', bodyHash });
  let attestationObject: string;
  try {
    attestationObject = await AppIntegrity.attestKeyAsync(state.keyId, challenge.challenge);
  } catch (error) {
    if (isInvalidIosKey(error)) await resetIosState();
    throw error;
  }
  await registerIosKey({
    challengeId: challenge.id,
    keyId: state.keyId,
    attestationObject,
  });
  const registered: IosAppAttestState = { ...state, registered: true };
  await saveIosState(registered);
  iosStatePreparation = Promise.resolve(registered);
  return registered;
}

function iosState(): Promise<IosAppAttestState> {
  iosStatePreparation ??= loadOrCreateIosState().catch((error: unknown) => {
    iosStatePreparation = undefined;
    throw error;
  });
  return iosStatePreparation;
}

async function loadOrCreateIosState(): Promise<IosAppAttestState> {
  const encoded = await SecureStore.getItemAsync(iosStateStorageKey);
  if (encoded) {
    try {
      const decoded = JSON.parse(encoded) as Partial<IosAppAttestState>;
      if (
        decoded.version === 1 &&
        typeof decoded.keyId === 'string' &&
        decoded.keyId.length >= 40 &&
        typeof decoded.registered === 'boolean'
      ) {
        return decoded as IosAppAttestState;
      }
    } catch {
      // A corrupt local marker is replaced with a new Secure Enclave key.
    }
  }
  const state: IosAppAttestState = {
    version: 1,
    keyId: await AppIntegrity.generateKeyAsync(),
    registered: false,
  };
  await saveIosState(state);
  return state;
}

function saveIosState(state: IosAppAttestState): Promise<void> {
  return SecureStore.setItemAsync(iosStateStorageKey, JSON.stringify(state), {
    keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
  });
}

async function resetIosState(): Promise<void> {
  iosStatePreparation = undefined;
  await SecureStore.deleteItemAsync(iosStateStorageKey);
}

function iosIsAvailable(): boolean {
  return Platform.OS === 'ios' && iosAppAttestEnabled && AppIntegrity.isSupported;
}

function prepareProvider(): Promise<void> {
  providerPreparation ??= AppIntegrity.prepareIntegrityTokenProviderAsync(cloudProjectNumber!).catch(
    (error: unknown) => {
      providerPreparation = undefined;
      throw error;
    },
  );
  return providerPreparation;
}

function isExpiredProvider(error: unknown): boolean {
  if (!(error instanceof Error)) return false;
  return error.message.includes('ERR_APP_INTEGRITY_PROVIDER_INVALID');
}

function isInvalidIosKey(error: unknown): boolean {
  if (!(error instanceof Error)) return false;
  return (
    error.message.includes('ERR_APP_INTEGRITY_INVALID_KEY') ||
    error.message.includes('ERR_APP_INTEGRITY_INVALID_INPUT')
  );
}
