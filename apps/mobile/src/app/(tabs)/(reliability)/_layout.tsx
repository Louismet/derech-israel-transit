import { Stack } from 'expo-router/stack';
import { Platform } from 'react-native';

export default function ReliabilityLayout() {
  return (
    <Stack>
      <Stack.Screen
        name="index"
        options={{ title: 'אמינות השירות', headerLargeTitle: true, headerShown: Platform.OS !== 'web' }}
      />
    </Stack>
  );
}
