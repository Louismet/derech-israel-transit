import { Stack } from 'expo-router/stack';
import { Platform } from 'react-native';

export default function NearbyLayout() {
  return (
    <Stack>
      <Stack.Screen
        name="index"
        options={{ title: 'תחנות בסביבה', headerLargeTitle: true, headerShown: Platform.OS !== 'web' }}
      />
    </Stack>
  );
}
