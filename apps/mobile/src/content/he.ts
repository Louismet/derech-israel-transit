import type { EvidenceStatus, ReportType, TransitMode } from '@derech/contracts';

export const evidenceCopy: Record<EvidenceStatus, { label: string; explanation: string }> = {
  live: { label: 'חי', explanation: 'הרכב זוהה במקור הרשמי' },
  confirmed: { label: 'אומת', explanation: 'נוסעים ליד התחנה אישרו' },
  scheduled_only: { label: 'לוח זמנים', explanation: 'אין כרגע אות חי לנסיעה' },
  higher_risk: { label: 'סיכון מוגבר', explanation: 'דפוס היסטורי — לא ביטול' },
  likely_not_arriving: { label: 'כנראה לא מגיע', explanation: 'כמה מקורות חזקים מסכימים' },
  data_unavailable: { label: 'אין מידע חי', explanation: 'המקור חסר, ישן או לא נתמך' },
  learning: { label: 'בלמידה', explanation: 'עדיין אין מספיק היסטוריה אמינה' },
};

export const modeCopy: Record<TransitMode, string> = {
  walk: 'הליכה',
  bus: 'אוטובוס',
  rail: 'רכבת ישראל',
  light_rail: 'רכבת קלה',
};

export const reportCopy: Record<ReportType, { label: string; helper: string }> = {
  arrived: { label: 'הגיע', helper: 'הרכב עצר בתחנה' },
  did_not_arrive: { label: 'לא הגיע', helper: 'חלפו לפחות 5 דקות' },
  passed_without_stopping: { label: 'חלף בלי לעצור', helper: 'הרכב עבר על פני התחנה' },
  completely_full: { label: 'מלא לגמרי', helper: 'לא ניתן היה לעלות' },
  wrong_prediction: { label: 'התחזית שגויה', helper: 'הזמן החי לא התאים למציאות' },
  wrong_stop_or_platform: { label: 'תחנה או רציף שגויים', helper: 'המיקום הרשמי מטעה' },
  route_changed: { label: 'המסלול השתנה', helper: 'השירות סטה מהמסלול המוצג' },
  accessibility_problem: { label: 'בעיית נגישות', helper: 'מעלית, רמפה או מעבר חסומים' },
};

