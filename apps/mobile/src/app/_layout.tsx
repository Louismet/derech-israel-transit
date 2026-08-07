import { DefaultTheme, ThemeProvider } from 'expo-router';
import { Stack } from 'expo-router/stack';
import { StatusBar } from 'expo-status-bar';

import { AppProvider } from '@/providers/app-provider';
import { colors } from '@/theme/colors';

export default function RootLayout() {
  return (
    <AppProvider>
      <ThemeProvider value={DefaultTheme}>
        <StatusBar style="dark" />
        <Stack
          screenOptions={{
            contentStyle: { backgroundColor: colors.background },
            headerBackButtonDisplayMode: 'minimal',
            headerTitleAlign: 'center',
          }}
        >
          <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
          <Stack.Screen name="results" options={{ title: 'מסלולים', headerLargeTitle: false }} />
          <Stack.Screen name="active-trip" options={{ title: 'הנסיעה שלי', headerLargeTitle: false }} />
          <Stack.Screen name="settings" options={{ title: 'הגדרות ואמון' }} />
        </Stack>
      </ThemeProvider>
    </AppProvider>
  );
}
