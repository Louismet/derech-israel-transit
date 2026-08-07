const HEBREW_CHARACTER = /[\u0590-\u05FF]/;
const LATIN_CHARACTER = /[A-Za-z]/;

function extractMessage(payload: unknown): string | null {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) return null;

  const record = payload as Record<string, unknown>;
  const value = typeof record.detail === 'string'
    ? record.detail
    : typeof record.message === 'string'
      ? record.message
      : null;

  if (!value) return null;
  const normalized = value.trim().replace(/\s+/g, ' ');
  if (!normalized || !HEBREW_CHARACTER.test(normalized) || LATIN_CHARACTER.test(normalized)) return null;
  return normalized;
}

export function localizedHttpErrorMessage(status: number, payload: unknown): string {
  const serverMessage = extractMessage(payload);
  if (serverMessage) return serverMessage;

  if (status === 400 || status === 422) {
    return 'הפרטים שנשלחו אינם תקינים. כדאי לבדוק ולנסות שוב.';
  }
  if (status === 401) return 'צריך לאמת את המכשיר מחדש.';
  if (status === 403) return 'הפעולה אינה זמינה כרגע.';
  if (status === 404) return 'המידע המבוקש לא נמצא.';
  if (status === 409) return 'הפעולה כבר בוצעה או מתנגשת עם מידע קיים.';
  if (status === 410) return 'תוקף הפעולה הסתיים.';
  if (status === 429) return 'נשלחו יותר מדי בקשות. נסו שוב בעוד דקה.';
  if (status >= 500) return 'השירות נתקל בתקלה זמנית. נסו שוב בעוד רגע.';
  return 'הבקשה נכשלה. נסו שוב.';
}
