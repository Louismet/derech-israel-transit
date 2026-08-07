import type { DelayDistribution } from '@derech/contracts';
import { describe, expect, it } from 'vitest';

import {
  delayBucketAccessibilityLabel,
  delayBucketTone,
  delayDistributionEyebrow,
} from './delay-distribution';

const distribution: DelayDistribution = {
  sampleSize: 30,
  measurementStatus: 'eligible',
  definition: 'חלוקה תיאורית',
  buckets: [
    { id: 'near_schedule', label: 'מדקה לפני עד 2 דקות אחרי', count: 12, percent: 40 },
    { id: 'delay_over_20', label: 'יותר מ־20 דקות אחרי', count: 3, percent: 10 },
  ],
};

describe('delay distribution presentation', () => {
  it('discloses the exact sample and eligibility state', () => {
    expect(delayDistributionEyebrow(distribution)).toBe('30 תצפיות זמן בתחנה · מדגם כשיר');
    expect(delayDistributionEyebrow({
      ...distribution,
      sampleSize: 8,
      measurementStatus: 'learning',
    })).toBe('8 תצפיות זמן בתחנה · עדיין בלמידה');
  });

  it('builds a screen-reader label from count and percentage', () => {
    expect(delayBucketAccessibilityLabel(distribution.buckets[0]))
      .toBe('מדקה לפני עד 2 דקות אחרי: 12 תצפיות, 40 אחוז');
  });

  it('does not style early service as an improvement', () => {
    expect(delayBucketTone('near_schedule')).toBe('positive');
    expect(delayBucketTone('delay_2_5')).toBe('neutral');
    expect(delayBucketTone('early')).toBe('warning');
    expect(delayBucketTone('delay_10_20')).toBe('danger');
    expect(delayBucketTone('delay_over_20')).toBe('danger');
  });
});
