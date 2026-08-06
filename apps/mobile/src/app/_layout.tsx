import { DarkTheme, DefaultTheme, ThemeProvider } from 'expo-router';
import { Stack } from 'expo-router/stack';
import { StatusBar } from 'expo-status-bar';
import { useColorScheme } from 'react-native';

import { AppProvider } from '@/providers/app-provider';

export default function RootLayout() {
  const scheme = useColorScheme();
  return (
    <AppProvider>
      <ThemeProvider value={scheme === 'dark' ? DarkTheme : DefaultTheme}>
        <StatusBar style="auto" />
        <Stack screenOptions={{ headerBackButtonDisplayMode: 'minimal', headerTitleAlign: 'center' }}>
          <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
          <Stack.Screen name="results" options={{ title: 'מסלולים', headerLargeTitle: false }} />
          <Stack.Screen name="active-trip" options={{ title: 'הנסיעה שלי', headerLargeTitle: false }} />
          <Stack.Screen name="settings" options={{ title: 'הגדרות ואמון' }} />
        </Stack>
      </ThemeProvider>
    </AppProvider>
  );
}

