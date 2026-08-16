import type { DelayDistribution } from '@derech/contracts';
import { View } from 'react-native';

import { SectionCard } from '@/components/section-card';
import { Text } from '@/components/text';
import {
  delayBucketAccessibilityLabel,
  delayBucketTone,
  delayDistributionEyebrow,
  type DelayBucketTone,
} from '@/reliability/delay-distribution';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

export function DelayDistributionSection({
  distribution,
}: {
  distribution?: DelayDistribution;
}) {
  if (!distribution) return null;

  return (
    <SectionCard
      title="איך זמני ההגעה מתפזרים?"
      eyebrow={delayDistributionEyebrow(distribution)}
    >
      {distribution.sampleSize ? (
        <View style={{ gap: 12 }}>
          {distribution.buckets.map((bucket) => (
            <View
              key={bucket.id}
              accessible
              accessibilityLabel={delayBucketAccessibilityLabel(bucket)}
              style={{ gap: 5 }}
            >
              <View
                style={{
                  flexDirection: 'row-reverse',
                  justifyContent: 'space-between',
                  alignItems: 'baseline',
                  gap: 12,
                }}
              >
                <Text
                  selectable
                  style={{
                    color: colors.label,
                    flex: 1,
                    fontSize: 13,
                    fontFamily: fonts.medium,
                    textAlign: 'right',
                    writingDirection: 'rtl',
                  }}
                >
                  {bucket.label}
                </Text>
                <Text
                  selectable
                  style={{
                    color: colors.secondaryLabel,
                    fontSize: 12,
                    fontVariant: ['tabular-nums'],
                    textAlign: 'left',
                  }}
                >
                  {bucket.percent.toLocaleString('he-IL')}% · {bucket.count.toLocaleString('he-IL')}
                </Text>
              </View>
              <View
                style={{
                  height: 8,
                  overflow: 'hidden',
                  borderRadius: 999,
                  backgroundColor: colors.separator,
                }}
              >
                <View
                  style={{
                    height: '100%',
                    width: `${Math.max(0, Math.min(100, bucket.percent))}%` as `${number}%`,
                    borderRadius: 999,
                    backgroundColor: bucketColor(delayBucketTone(bucket.id)),
                  }}
                />
              </View>
            </View>
          ))}
        </View>
      ) : (
        <Text
          selectable
          style={{ color: colors.secondaryLabel, lineHeight: 20, textAlign: 'right' }}
        >
          עדיין אין תצפיות רשמיות בתחנה שמהן אפשר לבנות התפלגות זמנים.
        </Text>
      )}
      {distribution.measurementStatus === 'learning' && distribution.sampleSize ? (
        <Text
          selectable
          style={{ color: colors.amber, fontFamily: fonts.bold, lineHeight: 20, textAlign: 'right' }}
        >
          ההתפלגות עדיין בלמידה: חסרות תצפיות או שהקו עדיין אינו עומד בספי המדגם וכיסוי הראיות.
        </Text>
      ) : null}
      <Text
        selectable
        style={{
          color: colors.secondaryLabel,
          fontSize: 12,
          lineHeight: 18,
          textAlign: 'right',
          writingDirection: 'rtl',
        }}
      >
        {distribution.definition} המספר לצד כל קבוצה הוא אחוז מהתצפיות ומספר התצפיות הגולמי.
      </Text>
    </SectionCard>
  );
}

function bucketColor(tone: DelayBucketTone) {
  if (tone === 'positive') return colors.primary;
  if (tone === 'neutral') return colors.blue;
  if (tone === 'warning') return colors.amber;
  return colors.red;
}
