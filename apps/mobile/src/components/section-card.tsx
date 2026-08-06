import type { PropsWithChildren } from 'react';
import { Text, View } from 'react-native';

import { colors } from '@/theme/colors';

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
      {eyebrow ? (
        <Text selectable style={{ color: colors.primary, fontSize: 12, fontWeight: '800', textAlign: 'right' }}>
          {eyebrow}
        </Text>
      ) : null}
      {title ? (
        <Text selectable style={{ color: colors.label, fontSize: 20, fontWeight: '800', textAlign: 'right' }}>
          {title}
        </Text>
      ) : null}
      {children}
    </View>
  );
}

