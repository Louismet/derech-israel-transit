import { Text as NativeText, type TextProps } from 'react-native';

import { fonts } from '@/theme/type';

/**
 * App-wide text default so body copy is not left on the platform font while
 * headings use Heebo. A `fontFamily` in the caller's style still wins.
 */
export function Text({ style, ...props }: TextProps) {
  return <NativeText {...props} style={[{ fontFamily: fonts.regular }, style]} />;
}
