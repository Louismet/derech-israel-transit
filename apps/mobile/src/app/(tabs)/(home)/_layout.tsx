import { Stack } from 'expo-router/stack';
import { Platform } from 'react-native';

export default function HomeLayout() {
  return (
    <Stack>
      <Stack.Screen
        name="index"
        options={{ title: 'דרך', headerLargeTitle: true, headerShown: Platform.OS !== 'web' }}
      />
    </Stack>
  );
}
