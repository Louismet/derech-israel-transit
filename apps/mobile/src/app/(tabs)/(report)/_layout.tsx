import { Stack } from 'expo-router/stack';
import { Platform } from 'react-native';

export default function ReportLayout() {
  return (
    <Stack>
      <Stack.Screen
        name="index"
        options={{ title: 'דיווח מהתחנה', headerLargeTitle: true, headerShown: Platform.OS !== 'web' }}
      />
    </Stack>
  );
}
