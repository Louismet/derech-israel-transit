import { Link, Stack } from 'expo-router';
import { ScrollView } from 'react-native';

import { Text } from '@/components/text';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

export default function NotFoundRoute() {
  return (
    <ScrollView contentInsetAdjustmentBehavior="automatic" contentContainerStyle={{ padding: 24, gap: 16 }}>
      <Stack.Title>העמוד לא נמצא</Stack.Title>
      <Text selectable style={{ color: colors.label, fontSize: 18, textAlign: 'right' }}>הקישור הזה אינו קיים בדרך.</Text>
      <Link href="/" style={{ color: colors.primary, fontFamily: fonts.bold, textAlign: 'right' }}>חזרה למסלול</Link>
    </ScrollView>
  );
}

