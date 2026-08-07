import { describe, expect, it } from 'vitest';

import { activeReportStatusLabel, confirmationCountLabel } from './active-report-copy';

describe('active passenger report copy', () => {
  it('describes each agreement state without claiming official confirmation', () => {
    expect(activeReportStatusLabel('awaiting')).toBe('ממתין לאישור נוסף');
    expect(activeReportStatusLabel('supported')).toBe('אומת בידי כמה נוסעים');
    expect(activeReportStatusLabel('disputed')).toBe('יש עדויות סותרות');
  });

  it('uses natural Hebrew for independent confirmation counts', () => {
    expect(confirmationCountLabel(0)).toBe('עדיין אין אישור עצמאי');
    expect(confirmationCountLabel(1)).toBe('נוסע נוסף אחד אישר');
    expect(confirmationCountLabel(3)).toBe('3 נוסעים נוספים אישרו');
  });
});
