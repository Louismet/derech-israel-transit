import type { PropsWithChildren } from 'react';
import { View } from 'react-native';

import { Icon } from '@/components/icon';
import { Text } from '@/components/text';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

/** Label plus a forward chevron. Wrap it in the Link or Pressable that navigates. */
export function MoreLink({
  children,
  color = colors.primary,
  size = 13,
}: PropsWithChildren<{ color?: string; size?: number }>) {
  return (
    <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 6, paddingVertical: 4 }}>
      <Text style={{ color, fontSize: size, fontFamily: fonts.bold }}>{children}</Text>
      <Icon name="forward" size={size + 2} color={color} />
    </View>
  );
}
