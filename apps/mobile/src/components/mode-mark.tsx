import type { TransitMode } from '@derech/contracts';
import { View } from 'react-native';

import { Text } from '@/components/text';
import { modeCopy } from '@/content/he';
import { modeColors } from '@/theme/colors';
import { fonts } from '@/theme/type';

export function ModeMark({ mode, line }: { mode: TransitMode; line?: string }) {
  return (
    <View accessibilityLabel={`${modeCopy[mode]}${line ? ` קו ${line}` : ''}`} style={{
      minWidth: 48,
      // A minimum, not a fixed height: line numbers must stay legible at enlarged text sizes.
      minHeight: 42,
      paddingVertical: 6,
      borderRadius: 14,
      borderCurve: 'continuous',
      backgroundColor: modeColors[mode],
      alignItems: 'center',
      justifyContent: 'center',
      paddingHorizontal: 8,
    }}>
      <Text style={{ color: colorsWhite, fontSize: line ? 15 : 11, fontFamily: fonts.black }}>
        {line ?? modeCopy[mode]}
      </Text>
    </View>
  );
}

const colorsWhite = '#FFFFFF';

