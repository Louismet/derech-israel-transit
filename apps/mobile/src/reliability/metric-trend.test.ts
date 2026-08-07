import type { ReliabilityMetric } from '@derech/contracts';
import { describe, expect, it } from 'vitest';

import { presentMetricTrend } from './metric-trend';

describe('reliability metric trend', () => {
  it('treats a higher observed-operation rate as an improvement', () => {
    expect(presentMetricTrend(metric({
      trend: 5,
      trendDirection: 'higher_is_better',
    }))).toMatchObject({
      label: 'שיפור · ▲ 5 נק׳ אחוז לעומת התקופה הקודמת',
      tone: 'improvement',
    });
  });

  it('treats a higher delay as deterioration', () => {
    expect(presentMetricTrend(metric({
      unit: 'minutes',
      trend: 1.3,
      trendDirection: 'lower_is_better',
    }))).toMatchObject({
      label: 'הרעה · ▲ 1.3 דק׳ לעומת התקופה הקודמת',
      tone: 'deterioration',
    });
  });

  it('treats a lower delay as an improvement', () => {
    expect(presentMetricTrend(metric({
      unit: 'minutes',
      trend: -2,
      trendDirection: 'lower_is_better',
    }))).toMatchObject({
      label: 'שיפור · ▼ 2 דק׳ לעומת התקופה הקודמת',
      tone: 'improvement',
    });
  });

  it('labels a zero delta without a misleading arrow', () => {
    expect(presentMetricTrend(metric({
      trend: -0,
      trendDirection: 'higher_is_better',
    }))).toMatchObject({
      label: 'ללא שינוי לעומת התקופה הקודמת',
      tone: 'neutral',
    });
  });

  it('keeps legacy metrics neutral when the meaning of the direction is unknown', () => {
    expect(presentMetricTrend(metric({ trend: 3 }))).toMatchObject({
      label: 'עלייה · ▲ 3 נק׳ אחוז לעומת התקופה הקודמת',
      tone: 'neutral',
    });
  });

  it.each([
    metric({ value: null, trend: 2 }),
    metric({ trend: undefined }),
    metric({ trend: Number.NaN }),
  ])('hides an unusable comparison', (input) => {
    expect(presentMetricTrend(input)).toBeUndefined();
  });
});

function metric(overrides: Partial<ReliabilityMetric>): ReliabilityMetric {
  return {
    label: 'נסיעות שנצפו',
    value: 90,
    unit: 'percent',
    ...overrides,
  };
}
