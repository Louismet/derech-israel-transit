import type { OperationRiskAdvisory } from '@derech/contracts';

export interface RiskAdvisoryPresentation {
  exactEvidenceLabel: string;
  routeEvidenceLabel: string;
  cutoffLabel: string;
  modelLabel: string;
  accessibilityLabel: string;
}

export function presentRiskAdvisory(
  advisory: OperationRiskAdvisory,
): RiskAdvisoryPresentation {
  const exactEvidenceLabel = advisory.exactEvidenceCount > 0
    ? `${formatCount(advisory.exactEvidenceCount)} נסיעות היסטוריות תואמות לקו, לכיוון, ליום ולשעה`
    : 'אין עדיין נסיעות היסטוריות בתבנית המדויקת; המודל נשען על דפוסים רחבים יותר';
  const routeEvidenceLabel = `${formatCount(advisory.routeEvidenceCount)} נסיעות היסטוריות ברמת הקו`;
  const cutoffLabel = `המודל השתמש רק בנתונים שהיו זמינים עד ${formatCutoff(advisory.sourceCutoffAt)}`;
  const modelLabel = `גרסת מודל ${advisory.modelVersion}`;
  return {
    exactEvidenceLabel,
    routeEvidenceLabel,
    cutoffLabel,
    modelLabel,
    accessibilityLabel: [
      'סיכון היסטורי מוגבר',
      advisory.message,
      exactEvidenceLabel,
      routeEvidenceLabel,
      cutoffLabel,
      modelLabel,
      'התחזית אינה הודעת ביטול ואינה משנה מידע רשמי',
    ].join('. '),
  };
}

function formatCount(value: number): string {
  return Math.max(0, value).toLocaleString('he-IL');
}

function formatCutoff(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return 'מועד לא זמין';
  return new Intl.DateTimeFormat('he-IL', {
    dateStyle: 'short',
    timeStyle: 'short',
    timeZone: 'Asia/Jerusalem',
  }).format(date);
}
