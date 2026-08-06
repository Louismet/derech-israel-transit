import { Link, Stack } from 'expo-router';
import { ScrollView, Text } from 'react-native';

import { colors } from '@/theme/colors';

export default function NotFoundRoute() {
  return (
    <ScrollView contentInsetAdjustmentBehavior="automatic" contentContainerStyle={{ padding: 24, gap: 16 }}>
      <Stack.Title>העמוד לא נמצא</Stack.Title>
      <Text selectable style={{ color: colors.label, fontSize: 18, textAlign: 'right' }}>הקישור הזה אינו קיים בדרך.</Text>
      <Link href="/" style={{ color: colors.primary, fontWeight: '800', textAlign: 'right' }}>חזרה למסלול</Link>
    </ScrollView>
  );
}

