import type { PassengerEvidenceNotice } from '@derech/contracts';

import { reportCopy } from '../content/he';

export type CommunityEvidenceTone = 'awaiting' | 'supported' | 'disputed';

export interface CommunityEvidencePresentation {
  title: string;
  statusLabel: string;
  detail: string;
  safetyNote?: string;
  tone: CommunityEvidenceTone;
}

export function communityEvidencePresentation(
  notice: PassengerEvidenceNotice,
): CommunityEvidencePresentation {
  const title = `עדות נוסעים: ${reportCopy[notice.type].label}`;

  if (notice.agreementStatus === 'disputed') {
    return {
      title,
      statusLabel: 'יש דיווחים סותרים',
      detail: 'העדויות אינן מסכימות, ולכן לא ניתן להסיק מה קרה.',
      safetyNote: cancellationSafetyNote(notice),
      tone: 'disputed',
    };
  }

  if (notice.agreementStatus === 'supported') {
    return {
      title,
      statusLabel: `נתמך ב־${notice.supporterCount}`,
      detail: `${notice.supporterCount} דיווחים ואישורים נפרדים תומכים באירוע.`,
      safetyNote: reportSafetyNote(notice),
      tone: 'supported',
    };
  }

  return {
    title,
    statusLabel: 'ממתין לאימות נוסף',
    detail: notice.supporterCount === 1
      ? 'עדות אחת התקבלה עד כה. נדרש אימות נוסף.'
      : `${notice.supporterCount} עדויות נפרדות התקבלו עד כה. נדרש אימות נוסף.`,
    safetyNote: cancellationSafetyNote(notice),
    tone: 'awaiting',
  };
}

export function visibleCommunityEvidence(
  notices: PassengerEvidenceNotice[] | undefined,
  now = new Date(),
): PassengerEvidenceNotice[] {
  if (!notices) return [];
  const nowTime = now.getTime();
  return notices.filter((notice) => {
    const expiry = Date.parse(notice.expiresAt);
    return Number.isFinite(expiry) && expiry > nowTime;
  });
}

function cancellationSafetyNote(notice: PassengerEvidenceNotice) {
  if (notice.type === 'did_not_arrive' || notice.type === 'passed_without_stopping') {
    return 'זו אינה הודעת ביטול רשמית.';
  }
  return undefined;
}

function reportSafetyNote(notice: PassengerEvidenceNotice) {
  if (notice.type === 'completely_full') {
    return 'לפי העדויות, לא היה אפשר לעלות לרכב.';
  }
  return cancellationSafetyNote(notice);
}
