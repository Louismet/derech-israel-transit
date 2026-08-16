import * as Haptics from 'expo-haptics';
import type { PropsWithChildren } from 'react';
import { Pressable } from 'react-native';

import { Text } from '@/components/text';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

interface PrimaryButtonProps extends PropsWithChildren {
  onPress: () => void;
  disabled?: boolean;
  secondary?: boolean;
  accessibilityLabel?: string;
}

export function PrimaryButton({ children, onPress, disabled, secondary, accessibilityLabel }: PrimaryButtonProps) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel}
      disabled={disabled}
      onPress={() => {
        if (process.env.EXPO_OS === 'ios') void Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light);
        onPress();
      }}
      style={({ pressed }) => ({
        minHeight: 52,
        borderRadius: 17,
        borderCurve: 'continuous',
        alignItems: 'center',
        justifyContent: 'center',
        paddingHorizontal: 18,
        backgroundColor: secondary ? colors.primarySoft : colors.primary,
        opacity: disabled ? 0.45 : pressed ? 0.82 : 1,
      })}>
      <Text style={{ color: secondary ? colors.primary : colors.white, fontSize: 16, fontFamily: fonts.bold }}>
        {children}
      </Text>
    </Pressable>
  );
}
