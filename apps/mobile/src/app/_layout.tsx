import { DefaultTheme, ThemeProvider } from 'expo-router';
import { Stack } from 'expo-router/stack';
import { StatusBar } from 'expo-status-bar';
import { useEffect } from 'react';

import { AppProvider } from '@/providers/app-provider';
import { prewarmDeviceIntegrity } from '@/security/device-integrity';
import { colors } from '@/theme/colors';

export default function RootLayout() {
  useEffect(() => {
    void prewarmDeviceIntegrity().catch(() => undefined);
  }, []);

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
          <Stack.Screen name="service-alerts" options={{ title: 'שיבושים ועדכונים', headerLargeTitle: false }} />
          <Stack.Screen name="stop/[pointId]" options={{ title: 'תחנה', headerLargeTitle: false }} />
          <Stack.Screen name="settings" options={{ title: 'הגדרות ואמון' }} />
        </Stack>
      </ThemeProvider>
    </AppProvider>
  );
}
