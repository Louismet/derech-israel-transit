import type {
  DeviceIntegrityAction,
  DeviceIntegrityChallengeRequest,
  DeviceIntegrityChallengeResponse,
  DeviceIntegrityProof,
} from '@derech/contracts';

export type IntegrityChallengeRequester = (
  request: DeviceIntegrityChallengeRequest,
) => Promise<DeviceIntegrityChallengeResponse>;

export async function prewarmDeviceIntegrity(): Promise<void> {}

export async function createDeviceIntegrityProof(
  _action: DeviceIntegrityAction,
  _bodyHash: string,
  _requestChallenge: IntegrityChallengeRequester,
): Promise<DeviceIntegrityProof | undefined> {
  return undefined;
}
