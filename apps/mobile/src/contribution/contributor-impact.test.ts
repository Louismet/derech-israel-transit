import type { ContributorReputation } from '@derech/contracts';
import { describe, expect, it } from 'vitest';

import { contributorImpactCopy } from './contributor-impact';

function reputation(
  overrides: Partial<ContributorReputation> = {},
): ContributorReputation {
  return {
    activeContributions: 0,
    verifiedEvents: 0,
    correctEvents: 0,
    incorrectEvents: 0,
    verifiedAccuracyPercent: null,
    status: 'learning',
    statusLabel: 'היסטוריה בבנייה',
    historyEligible: false,
    historyMinimumEvents: 20,
    canStrengthenReports: false,
    measurementNote: 'רק ראיה רשמית נספרת.',
    ...overrides,
  };
}

describe('contributor impact copy', () => {
  it('acknowledges active contributions without revealing a journey', () => {
    const copy = contributorImpactCopy(reputation({ activeContributions: 2 }));

    expect(copy.activeText).toBe('2 תרומות עדיין פעילות וממתינות להמשך אימות.');
    expect(copy.activeText).not.toMatch(/קו|תחנה|שעה/);
  });

  it('does not promote a small-sample percentage', () => {
    const copy = contributorImpactCopy(reputation({
      verifiedEvents: 2,
      correctEvents: 2,
      verifiedAccuracyPercent: 100,
    }));

    expect(copy.verifiedText).not.toContain('100%');
    expect(copy.eligibilityText).toContain('עוד 18');
  });

  it('separates eligible history from permission to strengthen evidence', () => {
    const copy = contributorImpactCopy(reputation({
      verifiedEvents: 24,
      correctEvents: 23,
      incorrectEvents: 1,
      verifiedAccuracyPercent: 95.8,
      historyEligible: true,
    }));

    expect(copy.verifiedText).toContain('95.8%');
    expect(copy.eligibilityText).toContain('עדיין אינה מחזקת');
  });
});
