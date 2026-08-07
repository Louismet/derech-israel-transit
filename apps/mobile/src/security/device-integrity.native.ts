import type {
  DeviceIntegrityAction,
  DeviceIntegrityChallengeRequest,
  DeviceIntegrityChallengeResponse,
  DeviceIntegrityProof,
} from '@derech/contracts';
import * as AppIntegrity from '@expo/app-integrity';
import { Platform } from 'react-native';

const cloudProjectNumber = process.env.EXPO_PUBLIC_GOOGLE_CLOUD_PROJECT_NUMBER?.trim();
let providerPreparation: Promise<void> | undefined;

type IntegrityChallengeRequester = (
  request: DeviceIntegrityChallengeRequest,
) => Promise<DeviceIntegrityChallengeResponse>;

export async function prewarmDeviceIntegrity(): Promise<void> {
  if (Platform.OS !== 'android' || !cloudProjectNumber) return;
  await prepareProvider();
}

export async function createDeviceIntegrityProof(
  action: DeviceIntegrityAction,
  bodyHash: string,
  requestChallenge: IntegrityChallengeRequester,
): Promise<DeviceIntegrityProof | undefined> {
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
