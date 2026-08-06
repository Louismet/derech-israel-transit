import { Text, View } from 'react-native';

import type { TransitMapProps } from '@/components/transit-map.types';
import { colors } from '@/theme/colors';

export function TransitMap({ height = 185, overlayTitle, overlayDetail }: TransitMapProps) {
  return (
    <View
      accessibilityLabel="תצוגת מפה מקדימה. המפה המלאה זמינה באפליקציה לטלפון"
      style={{ height, borderRadius: 24, borderCurve: 'continuous', overflow: 'hidden', backgroundColor: '#DDE5DC', position: 'relative' }}
    >
      <View style={{ position: 'absolute', width: 380, height: 12, backgroundColor: '#F6F2E8', top: 70, left: -45, transform: [{ rotate: '-14deg' }] }} />
      <View style={{ position: 'absolute', width: 310, height: 8, backgroundColor: colors.primary, top: 88, left: 28, transform: [{ rotate: '-14deg' }] }} />
      <View style={{ position: 'absolute', width: 22, height: 22, borderRadius: 99, backgroundColor: colors.white, borderWidth: 6, borderColor: colors.red, top: 65, left: 165 }} />
      <View style={{ position: 'absolute', top: 12, left: 12, backgroundColor: 'rgba(255,255,255,0.88)', borderRadius: 12, paddingHorizontal: 9, paddingVertical: 6 }}>
        <Text selectable style={{ color: colors.secondaryLabel, fontSize: 11, fontWeight: '800' }}>המפה המלאה זמינה בטלפון</Text>
      </View>
      {overlayTitle ? (
        <View style={{ position: 'absolute', bottom: 14, right: 14, left: 14, backgroundColor: 'rgba(255,255,255,0.94)', borderRadius: 17, padding: 13, gap: 3 }}>
          <Text selectable style={{ color: colors.label, fontWeight: '900', fontSize: 17, textAlign: 'right' }}>{overlayTitle}</Text>
          {overlayDetail ? <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right' }}>{overlayDetail}</Text> : null}
        </View>
      ) : null}
    </View>
  );
}
