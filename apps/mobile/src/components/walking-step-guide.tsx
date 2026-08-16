import type { NavigationLeg } from '@derech/contracts';
import { View } from 'react-native';

import { Text } from '@/components/text';
import { walkingDistanceLabel, walkingStepProgress } from '@/navigation/walking-step-progress';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

export function WalkingStepGuide({ leg, stepIndex }: { leg: NavigationLeg; stepIndex: number }) {
  const progress = walkingStepProgress(leg, stepIndex);
  if (!progress) return null;

  return (
    <View
      accessibilityLabel={`הנחיית הליכה ${progress.index + 1} מתוך ${progress.total}: ${progress.step.instruction}. אורך ההנחיה ${walkingDistanceLabel(progress.step.distanceMeters)}`}
      style={{
        backgroundColor: colors.primarySoft,
        borderColor: colors.primary,
        borderWidth: 1,
        borderRadius: 18,
        borderCurve: 'continuous',
        padding: 16,
        gap: 10,
      }}>
      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
        <Text selectable style={{ color: colors.primary, fontSize: 12, fontFamily: fonts.black, textAlign: 'right' }}>
          הנחיית הליכה {progress.index + 1} מתוך {progress.total}
        </Text>
        <Text selectable style={{ color: colors.primary, fontSize: 14, fontFamily: fonts.black, textAlign: 'left' }}>
          {walkingDistanceLabel(progress.step.distanceMeters)}
        </Text>
      </View>
      <Text selectable style={{ color: colors.label, fontSize: 21, fontFamily: fonts.black, lineHeight: 29, textAlign: 'right' }}>
        {progress.step.instruction}
      </Text>
      <View accessibilityElementsHidden style={{ flexDirection: 'row-reverse', gap: 5 }}>
        {Array.from({ length: progress.total }, (_, index) => (
          <View
            key={index}
            style={{
              flex: 1,
              height: 5,
              borderRadius: 99,
              backgroundColor: index <= progress.index ? colors.primary : colors.separator,
            }}
          />
        ))}
      </View>
    </View>
  );
}
