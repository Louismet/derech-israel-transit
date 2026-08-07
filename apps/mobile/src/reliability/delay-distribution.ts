import type {
  DelayDistribution,
  DelayDistributionBucketId,
} from '@derech/contracts';

export type DelayBucketTone = 'positive' | 'neutral' | 'warning' | 'danger';

export function delayDistributionEyebrow(distribution: DelayDistribution): string {
  const status = distribution.measurementStatus === 'eligible'
    ? 'מדגם כשיר'
    : 'עדיין בלמידה';
  return `${distribution.sampleSize.toLocaleString('he-IL')} תצפיות זמן בתחנה · ${status}`;
}

export function delayBucketTone(id: DelayDistributionBucketId): DelayBucketTone {
  if (id === 'near_schedule') return 'positive';
  if (id === 'delay_2_5') return 'neutral';
  if (id === 'early' || id === 'delay_5_10') return 'warning';
  return 'danger';
}

export function delayBucketAccessibilityLabel(
  bucket: DelayDistribution['buckets'][number],
): string {
  return `${bucket.label}: ${bucket.count.toLocaleString('he-IL')} תצפיות, ${bucket.percent.toLocaleString('he-IL')} אחוז`;
}
