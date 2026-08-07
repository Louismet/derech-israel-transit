import type {
  DeviceIntegrityAction,
  DeviceIntegrityChallengeRequest,
  DeviceIntegrityChallengeResponse,
  DeviceIntegrityProof,
  IosAppAttestRegistration,
  IosAppAttestRegistrationResponse,
} from '@derech/contracts';

export type IntegrityChallengeRequester = (
  request: DeviceIntegrityChallengeRequest,
) => Promise<DeviceIntegrityChallengeResponse>;

export type IosRegistrationRequester = (
  request: IosAppAttestRegistration,
) => Promise<IosAppAttestRegistrationResponse>;

export async function prewarmDeviceIntegrity(): Promise<void> {}

export async function createDeviceIntegrityProof(
  _action: DeviceIntegrityAction,
  _bodyHash: string,
  _requestChallenge: IntegrityChallengeRequester,
  _registerIosKey: IosRegistrationRequester,
): Promise<DeviceIntegrityProof | undefined> {
  return undefined;
}
