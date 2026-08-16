import type { PropsWithChildren } from 'react';
import { View } from 'react-native';

import { Text } from '@/components/text';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

interface SectionCardProps extends PropsWithChildren {
  title?: string;
  eyebrow?: string;
}

export function SectionCard({ title, eyebrow, children }: SectionCardProps) {
  return (
    <View style={{
      backgroundColor: colors.surface,
      borderRadius: 22,
      borderCurve: 'continuous',
      padding: 18,
      gap: 14,
      boxShadow: '0 3px 18px rgba(31, 45, 37, 0.07)',
    }}>
      {eyebrow || title ? (
        <View style={{ gap: 3 }}>
          {eyebrow ? (
            <Text selectable style={{ color: colors.primary, fontSize: 12, fontFamily: fonts.medium, letterSpacing: 0.2, textAlign: 'right' }}>
              {eyebrow}
            </Text>
          ) : null}
          {title ? (
            <Text selectable style={{ color: colors.label, fontSize: 19, lineHeight: 26, fontFamily: fonts.black, textAlign: 'right' }}>
              {title}
            </Text>
          ) : null}
        </View>
      ) : null}
      {children}
    </View>
  );
}

