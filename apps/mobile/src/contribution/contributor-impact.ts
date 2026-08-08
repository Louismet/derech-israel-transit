import type { ContributorReputation } from '@derech/contracts';

export interface ContributorImpactCopy {
  activeText?: string;
  verifiedText: string;
  eligibilityText: string;
}

export function contributorImpactCopy(
  reputation: ContributorReputation,
): ContributorImpactCopy {
  const activeText = reputation.activeContributions > 0
    ? reputation.activeContributions === 1
      ? 'תרומה אחת עדיין פעילה וממתינה להמשך אימות.'
      : `${reputation.activeContributions} תרומות עדיין פעילות וממתינות להמשך אימות.`
    : undefined;
  const accuracy = reputation.verifiedEvents >= reputation.historyMinimumEvents
    && reputation.verifiedAccuracyPercent != null
    ? ` (${reputation.verifiedAccuracyPercent}%)`
    : '';
  const verifiedText = reputation.verifiedEvents
    ? `${reputation.correctEvents} מתוך ${reputation.verifiedEvents} תרומות שנבדקו התאימו לראיה רשמית מאוחרת${accuracy}.`
    : 'עדיין אין תרומות שניתן היה לבדוק מול ראיה רשמית מאוחרת.';

  if (reputation.canStrengthenReports) {
    return {
      activeText,
      verifiedText,
      eligibilityText: 'ההיסטוריה ואימות המכשיר עברו את השערים ויכולים לחזק ראיה חדשה. הם לעולם אינם מספיקים לבדם.',
    };
  }
  if (reputation.historyEligible) {
    return {
      activeText,
      verifiedText,
      eligibilityText: 'ההיסטוריה עברה את שער המדגם והדיוק, אך עדיין אינה מחזקת דיווח בלי אימות מכשיר פעיל.',
    };
  }

  const remaining = Math.max(
    0,
    reputation.historyMinimumEvents - reputation.verifiedEvents,
  );
  return {
    activeText,
    verifiedText,
    eligibilityText: remaining > 0
      ? `נדרשות לפחות עוד ${remaining} הכרעות רשמיות לפני בדיקת זכאות. המדגם לבדו אינו מספיק; נדרש גם דיוק שמרני.`
      : 'המדגם המינימלי קיים, אך היסטוריה יכולה להפוך לזכאית רק לאחר עמידה גם בשערי הדיוק השמרניים.',
  };
}
