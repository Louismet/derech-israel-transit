import type { OperationRiskAdvisory } from '@derech/contracts';
import { describe, expect, it } from 'vitest';

import { presentRiskAdvisory } from './risk-advisory';

const advisory: OperationRiskAdvisory = {
  status: 'higher_risk',
  riskLevel: 'elevated',
  message: 'דפוס היסטורי מצביע על סיכון גבוה מהרגיל. זו אינה הודעת ביטול.',
  sourceLabel: 'מודל היסטורי מבוקר',
  modelVersion: '1.0.0',
  sourceCutoffAt: '2026-08-07T10:15:00Z',
  exactEvidenceCount: 12,
  routeEvidenceCount: 286,
};

describe('prediction risk advisory transparency', () => {
  it('discloses exact and broader evidence without inventing a probability', () => {
    const presentation = presentRiskAdvisory(advisory);

    expect(presentation.exactEvidenceLabel)
      .toBe('12 נסיעות היסטוריות תואמות לקו, לכיוון, ליום ולשעה');
    expect(presentation.routeEvidenceLabel).toBe('286 נסיעות היסטוריות ברמת הקו');
    expect(presentation.cutoffLabel).toContain('7.8.2026');
    expect(presentation.cutoffLabel).toContain('13:15');
    expect(presentation.modelLabel).toBe('גרסת מודל 1.0.0');
    expect(JSON.stringify(presentation)).not.toMatch(/%|אחוז|הסתברות/);
  });

  it('explains when the warning relies on broader groups', () => {
    const presentation = presentRiskAdvisory({
      ...advisory,
      exactEvidenceCount: 0,
    });

    expect(presentation.exactEvidenceLabel).toContain('דפוסים רחבים יותר');
    expect(presentation.accessibilityLabel).toContain('אינה הודעת ביטול');
    expect(presentation.accessibilityLabel).toContain('אינה משנה מידע רשמי');
  });

  it('fails to an honest label for an invalid cutoff', () => {
    expect(presentRiskAdvisory({
      ...advisory,
      sourceCutoffAt: 'invalid',
    }).cutoffLabel).toContain('מועד לא זמין');
  });
});
