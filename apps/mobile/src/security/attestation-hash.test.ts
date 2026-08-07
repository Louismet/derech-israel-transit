import { describe, expect, it } from 'vitest';

import {
  reportConfirmationCanonical,
  reportSubmissionCanonical,
} from './attestation-canonical';

const location = { latitude: 32.0801234, longitude: 34.7809876 };
const occurredAt = '2026-08-07T05:30:00.000Z';

describe('device integrity request hash', () => {
  it('matches the server contract for a passenger report', async () => {
    const canonical = reportSubmissionCanonical({
      journeyPointId: 'jp:2026-08-07:trip-18:1',
      type: 'did_not_arrive',
      occurredAt,
      expectedAt: occurredAt,
      location,
      horizontalAccuracyMeters: 20,
    });
    await expect(sha256(canonical)).resolves.toBe(
      'ea134329459dc2e62be4116b97ec842900629c07cc350861bc59cfbc1daa0bd6',
    );
  });

  it('matches the server contract for a confirmation', async () => {
    const canonical = reportConfirmationCanonical('report-123', {
      agrees: true,
      occurredAt,
      location,
      horizontalAccuracyMeters: 20,
    });
    await expect(sha256(canonical)).resolves.toBe(
      '1249c6054977355bfe016d4e86833b4f3dbc5bc81af9107961918dea4de981df',
    );
  });
});

async function sha256(value: string): Promise<string> {
  const bytes = new TextEncoder().encode(value);
  const digest = await crypto.subtle.digest('SHA-256', bytes);
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, '0')).join('');
}
