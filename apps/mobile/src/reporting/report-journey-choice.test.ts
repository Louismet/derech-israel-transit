import { describe, expect, it } from 'vitest';

import { reportJourneyChoiceCopy } from './report-journey-choice';

const arrival = { line: '480', destination: 'ירושלים — התחנה המרכזית' };

describe('report journey choice copy', () => {
  it('announces the exact unselected journey as an action', () => {
    expect(reportJourneyChoiceCopy(arrival, false)).toEqual({
      accessibilityLabel: 'בחירת נסיעה בקו 480 אל ירושלים — התחנה המרכזית',
      visibleLabel: 'בחירת קו 480 אל ירושלים — התחנה המרכזית',
    });
  });

  it('announces the exact selected journey as state', () => {
    expect(reportJourneyChoiceCopy(arrival, true)).toEqual({
      accessibilityLabel: 'נבחרה נסיעה בקו 480 אל ירושלים — התחנה המרכזית',
      visibleLabel: 'נבחרה: קו 480 אל ירושלים — התחנה המרכזית',
    });
  });
});
