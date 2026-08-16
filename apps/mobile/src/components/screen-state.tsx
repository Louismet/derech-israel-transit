import { ActivityIndicator, View } from 'react-native';

import { PrimaryButton } from '@/components/primary-button';
import { Text } from '@/components/text';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

export function LoadingState({ label = 'טוענים מידע…' }: { label?: string }) {
  return (
    <View style={{ padding: 32, alignItems: 'center', gap: 12 }}>
      <ActivityIndicator color={colors.primary} />
      <Text selectable style={{ color: colors.secondaryLabel }}>{label}</Text>
    </View>
  );
}

export function ErrorState({ message, retry }: { message: string; retry?: () => void }) {
  return (
    <View style={{ padding: 24, gap: 14, backgroundColor: colors.redSoft, borderRadius: 20, borderCurve: 'continuous' }}>
      <Text selectable style={{ color: colors.red, fontSize: 16, fontFamily: fonts.bold, textAlign: 'right' }}>
        המידע לא נטען
      </Text>
      <Text selectable style={{ color: colors.label, textAlign: 'right' }}>{message}</Text>
      {retry ? <PrimaryButton secondary onPress={retry}>ניסיון נוסף</PrimaryButton> : null}
    </View>
  );
}

