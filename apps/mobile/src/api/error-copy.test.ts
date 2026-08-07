import { describe, expect, it } from 'vitest';

import { localizedHttpErrorMessage } from './error-copy';

describe('Hebrew API error copy', () => {
  it('keeps a useful Hebrew server message', () => {
    expect(localizedHttpErrorMessage(404, { detail: 'הנסיעה המתוזמנת לא נמצאה' }))
      .toBe('הנסיעה המתוזמנת לא נמצאה');
  });

  it('does not expose an English or mixed technical server message', () => {
    expect(localizedHttpErrorMessage(503, { detail: 'שגיאת upstream timeout' }))
      .toBe('השירות נתקל בתקלה זמנית. נסו שוב בעוד רגע.');
    expect(localizedHttpErrorMessage(500, { message: 'Internal Server Error' }))
      .toBe('השירות נתקל בתקלה זמנית. נסו שוב בעוד רגע.');
  });

  it.each([
    [400, 'הפרטים שנשלחו אינם תקינים. כדאי לבדוק ולנסות שוב.'],
    [401, 'צריך לאמת את המכשיר מחדש.'],
    [403, 'הפעולה אינה זמינה כרגע.'],
    [404, 'המידע המבוקש לא נמצא.'],
    [409, 'הפעולה כבר בוצעה או מתנגשת עם מידע קיים.'],
    [410, 'תוקף הפעולה הסתיים.'],
    [422, 'הפרטים שנשלחו אינם תקינים. כדאי לבדוק ולנסות שוב.'],
    [429, 'נשלחו יותר מדי בקשות. נסו שוב בעוד דקה.'],
    [500, 'השירות נתקל בתקלה זמנית. נסו שוב בעוד רגע.'],
    [418, 'הבקשה נכשלה. נסו שוב.'],
  ])('maps status %i to Hebrew copy', (status, expected) => {
    expect(localizedHttpErrorMessage(status, {})).toBe(expected);
  });

  it('handles malformed response bodies safely', () => {
    expect(localizedHttpErrorMessage(500, null)).toBe('השירות נתקל בתקלה זמנית. נסו שוב בעוד רגע.');
    expect(localizedHttpErrorMessage(500, ['Internal Server Error']))
      .toBe('השירות נתקל בתקלה זמנית. נסו שוב בעוד רגע.');
  });
});
