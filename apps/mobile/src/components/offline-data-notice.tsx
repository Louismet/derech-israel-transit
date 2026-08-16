import { View } from 'react-native';

import { Text } from '@/components/text';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';
import { formatClock } from '@/utils/format';

export function OfflineDataNotice({ online, updatedAt }: { online: boolean; updatedAt?: number }) {
  if (online) return null;
  return (
    <View
      accessibilityRole="alert"
      style={{ backgroundColor: colors.amberSoft, borderRadius: 18, borderCurve: 'continuous', padding: 14, gap: 4 }}
    >
      <Text selectable style={{ color: colors.amber, fontFamily: fonts.black, textAlign: 'right' }}>
        אין חיבור לרשת
      </Text>
      <Text selectable style={{ color: colors.label, lineHeight: 20, textAlign: 'right' }}>
        {updatedAt
          ? `מוצג עותק שנשמר ב־${formatClock(new Date(updatedAt).toISOString())}. אין כרגע אימות חי.`
          : 'אין עותק שמור להצגה. התחברו לרשת כדי לטעון מידע עדכני.'}
      </Text>
    </View>
  );
}
