import type { ReportConfirmationSubmission, ReportSubmission } from '@derech/contracts';
import * as Crypto from 'expo-crypto';

import {
  reportConfirmationCanonical,
  reportSubmissionCanonical,
} from './attestation-canonical';

export async function reportSubmissionBodyHash(submission: ReportSubmission): Promise<string> {
  return digest(reportSubmissionCanonical(submission));
}

export function iosRegistrationBodyHash(keyId: string): Promise<string> {
  return digest(`ios.register\n${keyId}`);
}

export async function reportConfirmationBodyHash(
  reportId: string,
  submission: ReportConfirmationSubmission,
): Promise<string> {
  return digest(reportConfirmationCanonical(reportId, submission));
}

async function digest(value: string): Promise<string> {
  return Crypto.digestStringAsync(
    Crypto.CryptoDigestAlgorithm.SHA256,
    value,
  );
}
