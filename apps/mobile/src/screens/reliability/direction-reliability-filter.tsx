import type { ReliabilityDirectionOption, TransitDirectionId } from '@derech/contracts';
import { Pressable, View } from 'react-native';

import { SectionCard } from '@/components/section-card';
import { Text } from '@/components/text';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

export function DirectionReliabilityFilter({
  directions,
  selectedDirectionId,
  onSelect,
}: {
  directions: ReliabilityDirectionOption[];
  selectedDirectionId?: TransitDirectionId;
  onSelect: (directionId?: TransitDirectionId) => void;
}) {
  if (!directions.length) return null;
  const options: {
    directionId?: TransitDirectionId;
    label: string;
  }[] = [
    { label: 'כל הכיוונים' },
    ...directions.map((direction) => ({
      directionId: direction.directionId,
      label: `לכיוון ${direction.label}`,
    })),
  ];
  return (
    <SectionCard
      title="בחירת כיוון למדדים"
      eyebrow={selectedDirectionId === undefined ? 'שני הכיוונים יחד' : 'כיוון אחד בלבד'}
    >
      <View accessibilityRole="radiogroup" style={{ gap: 8 }}>
        {options.map((option) => {
          const selected = option.directionId === selectedDirectionId;
          return (
            <Pressable
              key={option.directionId ?? 'all'}
              accessibilityRole="radio"
              accessibilityLabel={option.label}
              accessibilityHint="מחשב מחדש את כל מדדי האמינות עבור הבחירה"
              aria-checked={selected}
              accessibilityState={{ checked: selected }}
              onPress={() => onSelect(option.directionId)}
              style={{
                minHeight: 48,
                borderRadius: 14,
                borderCurve: 'continuous',
                borderWidth: 1,
                borderColor: selected ? colors.primary : colors.separator,
                backgroundColor: selected ? colors.primarySoft : colors.elevated,
                flexDirection: 'row-reverse',
                alignItems: 'center',
                gap: 10,
                paddingHorizontal: 13,
                paddingVertical: 10,
              }}
            >
              <View
                accessibilityElementsHidden
                importantForAccessibility="no"
                style={{
                  width: 20,
                  height: 20,
                  borderRadius: 10,
                  borderWidth: 2,
                  borderColor: selected ? colors.primary : colors.secondaryLabel,
                  alignItems: 'center',
                  justifyContent: 'center',
                }}
              >
                {selected ? (
                  <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: colors.primary }} />
                ) : null}
              </View>
              <Text
                selectable
                style={{
                  color: colors.label,
                  flex: 1,
                  fontFamily: selected ? fonts.bold : fonts.regular,
                  lineHeight: 21,
                  textAlign: 'right',
                  writingDirection: 'rtl',
                }}
              >
                {option.label}
              </Text>
            </Pressable>
          );
        })}
      </View>
      <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
        הבחירה משנה את המדגם, הכיסוי, האיחורים, ימי השבוע והשעות. היא אינה רק תווית תצוגה.
      </Text>
    </SectionCard>
  );
}
