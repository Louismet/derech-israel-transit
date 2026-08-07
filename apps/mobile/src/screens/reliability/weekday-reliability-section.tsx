import type { WeekdayReliability } from '@derech/contracts';
import { Text, View } from 'react-native';

import { SectionCard } from '@/components/section-card';
import {
  presentWeekdayReliability,
  WEEKDAY_PATTERN_EXPLANATION,
} from '@/reliability/weekday-pattern';
import { colors } from '@/theme/colors';

export function WeekdayReliabilitySection({
  weekdays,
}: {
  weekdays?: WeekdayReliability[];
}) {
  const presentation = presentWeekdayReliability(weekdays);

  return (
    <SectionCard
      title="מה קורה בכל יום בשבוע?"
      eyebrow="דפוס היסטורי לפי יום · 28 ימים"
    >
      {presentation.length ? (
        <View style={{ gap: 9 }}>
          {presentation.map((day) => (
            <View
              key={day.weekday}
              accessible
              accessibilityLabel={day.accessibilityLabel}
              style={{
                backgroundColor: colors.elevated,
                borderColor: colors.separator,
                borderCurve: 'continuous',
                borderRadius: 16,
                borderWidth: 1,
                gap: 7,
                padding: 12,
              }}
            >
              <View
                style={{
                  alignItems: 'center',
                  flexDirection: 'row-reverse',
                  flexWrap: 'wrap',
                  gap: 8,
                  justifyContent: 'space-between',
                }}
              >
                <Text
                  selectable
                  style={{ color: colors.label, fontSize: 15, fontWeight: '900', textAlign: 'right' }}
                >
                  {day.dayLabel}
                </Text>
                <View
                  style={{
                    backgroundColor: day.eligible ? colors.primarySoft : colors.amberSoft,
                    borderRadius: 999,
                    paddingHorizontal: 9,
                    paddingVertical: 4,
                  }}
                >
                  <Text
                    selectable
                    style={{
                      color: day.eligible ? colors.primary : colors.amber,
                      fontSize: 10,
                      fontWeight: '900',
                    }}
                  >
                    {day.statusLabel}
                  </Text>
                </View>
              </View>
              <Text
                selectable
                style={{
                  color: colors.label,
                  fontSize: 13,
                  fontVariant: ['tabular-nums'],
                  fontWeight: '800',
                  textAlign: 'right',
                  writingDirection: 'rtl',
                }}
              >
                {day.observedLabel}
              </Text>
              {day.observedPercent !== null ? (
                <View
                  style={{
                    backgroundColor: colors.separator,
                    borderRadius: 999,
                    height: 7,
                    overflow: 'hidden',
                  }}
                >
                  <View
                    style={{
                      backgroundColor: day.eligible ? colors.primary : colors.amber,
                      borderRadius: 999,
                      height: '100%',
                      width: `${Math.max(0, Math.min(100, day.observedPercent))}%` as `${number}%`,
                    }}
                  />
                </View>
              ) : null}
              <Text
                selectable
                style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right' }}
              >
                {day.delayLabel}
              </Text>
              <Text
                selectable
                style={{
                  color: colors.secondaryLabel,
                  fontSize: 11,
                  fontVariant: ['tabular-nums'],
                  lineHeight: 17,
                  textAlign: 'right',
                  writingDirection: 'rtl',
                }}
              >
                {day.receiptLabel}
              </Text>
            </View>
          ))}
        </View>
      ) : (
        <Text
          selectable
          style={{ color: colors.secondaryLabel, lineHeight: 20, textAlign: 'right' }}
        >
          עדיין אין מספיק היסטוריה כדי להציג חתך לפי יום בשבוע.
        </Text>
      )}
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
        {WEEKDAY_PATTERN_EXPLANATION}
      </Text>
    </SectionCard>
  );
}
