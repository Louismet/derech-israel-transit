import type { PassengerEvidenceNotice } from '@derech/contracts';
import { expect, it } from 'vitest';

import {
  communityEvidencePresentation,
  visibleCommunityEvidence,
} from './community-evidence';

function notice(
  overrides: Partial<PassengerEvidenceNotice> = {},
): PassengerEvidenceNotice {
  return {
    type: 'did_not_arrive',
    reportCount: 1,
    supporterCount: 1,
    disagreementCount: 0,
    agreementStatus: 'awaiting',
    occurredAt: '2026-08-07T08:00:00+03:00',
    expiresAt: '2026-08-07T08:30:00+03:00',
    ...overrides,
  };
}

it('never presents a supported non-arrival report as a cancellation', () => {
  const result = communityEvidencePresentation(notice({
    supporterCount: 3,
    agreementStatus: 'supported',
  }));

  expect(result.statusLabel).toBe('נתמך ב־3');
  expect(result.safetyNote).toBe('זו אינה הודעת ביטול רשמית.');
  expect(result.detail).not.toContain('ביטול');
});

it('discloses conflicts without drawing a conclusion', () => {
  const result = communityEvidencePresentation(notice({
    disagreementCount: 2,
    agreementStatus: 'disputed',
  }));

  expect(result.statusLabel).toBe('יש דיווחים סותרים');
  expect(result.detail).toContain('לא ניתן להסיק');
});

it('uses clear singular Hebrew while evidence is still awaiting support', () => {
  const result = communityEvidencePresentation(notice());

  expect(result.detail).toBe('עדות אחת התקבלה עד כה. נדרש אימות נוסף.');
});

it('describes a supported full vehicle without changing official crowding', () => {
  const result = communityEvidencePresentation(notice({
    type: 'completely_full',
    supporterCount: 4,
    agreementStatus: 'supported',
  }));

  expect(result.title).toContain('מלא לגמרי');
  expect(result.safetyNote).toContain('לא היה אפשר לעלות');
});

it('hides expired and malformed passenger evidence', () => {
  const active = notice({ expiresAt: '2026-08-07T08:30:00+03:00' });
  const expired = notice({ expiresAt: '2026-08-07T07:59:00+03:00' });
  const malformed = notice({ expiresAt: 'not-a-date' });

  expect(visibleCommunityEvidence(
    [active, expired, malformed],
    new Date('2026-08-07T08:00:00+03:00'),
  )).toEqual([active]);
});
