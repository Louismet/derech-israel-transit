import type { TransitMode } from '@derech/contracts';
import { Text, View } from 'react-native';

import { modeCopy } from '@/content/he';
import { modeColors } from '@/theme/colors';

export function ModeMark({ mode, line }: { mode: TransitMode; line?: string }) {
  return (
    <View accessibilityLabel={`${modeCopy[mode]}${line ? ` קו ${line}` : ''}`} style={{
      minWidth: 48,
      height: 42,
      borderRadius: 14,
      borderCurve: 'continuous',
      backgroundColor: modeColors[mode],
      alignItems: 'center',
      justifyContent: 'center',
      paddingHorizontal: 8,
    }}>
      <Text style={{ color: colorsWhite, fontSize: line ? 15 : 11, fontWeight: '900' }}>
        {line ?? modeCopy[mode]}
      </Text>
    </View>
  );
}

const colorsWhite = '#FFFFFF';

