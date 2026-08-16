import {
  Heebo_400Regular,
  Heebo_500Medium,
  Heebo_700Bold,
  Heebo_800ExtraBold,
} from '@expo-google-fonts/heebo';
import { useFonts } from 'expo-font';
import { DefaultTheme, ThemeProvider } from 'expo-router';
import Head from 'expo-router/head';
import { Stack } from 'expo-router/stack';
import * as SplashScreen from 'expo-splash-screen';
import { StatusBar } from 'expo-status-bar';
import { useEffect } from 'react';

import { AppProvider } from '@/providers/app-provider';
import { prewarmDeviceIntegrity } from '@/security/device-integrity';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

void SplashScreen.preventAutoHideAsync();

export default function RootLayout() {
  const [fontsLoaded, fontError] = useFonts({
    Heebo_400Regular,
    Heebo_500Medium,
    Heebo_700Bold,
    Heebo_800ExtraBold,
  });

  useEffect(() => {
    void prewarmDeviceIntegrity().catch(() => undefined);
  }, []);

  useEffect(() => {
    // A missing font must never keep the transit information off screen.
    if (fontsLoaded || fontError) void SplashScreen.hideAsync().catch(() => undefined);
  }, [fontsLoaded, fontError]);

  if (!fontsLoaded && !fontError) return null;

  return (
    <>
      <Head>
        <title>דרך — תחבורה ציבורית בישראל</title>
        <meta
          name="description"
          content="דרך — ניווט ומדדי אמינות לתחבורה הציבורית בישראל"
        />
      </Head>
      <AppProvider>
        <ThemeProvider value={DefaultTheme}>
          <StatusBar style="dark" />
          <Stack
            screenOptions={{
              contentStyle: { backgroundColor: colors.background },
              headerBackButtonDisplayMode: 'minimal',
              headerTitleAlign: 'center',
              headerTitleStyle: { fontFamily: fonts.bold, fontSize: 17 },
              headerShadowVisible: false,
              headerStyle: { backgroundColor: colors.background },
            }}
          >
            <Stack.Screen name="(tabs)" options={{ headerShown: false, title: 'דרך' }} />
            <Stack.Screen name="plan" options={{ title: 'תכנון מסלול', headerLargeTitle: false }} />
            <Stack.Screen name="results" options={{ title: 'מסלולים', headerLargeTitle: false }} />
            <Stack.Screen name="active-trip" options={{ title: 'הנסיעה שלי', headerLargeTitle: false }} />
            <Stack.Screen name="service-alerts" options={{ title: 'שיבושים ועדכונים', headerLargeTitle: false }} />
            <Stack.Screen name="stop/[pointId]" options={{ title: 'תחנה', headerLargeTitle: false }} />
            <Stack.Screen name="settings" options={{ title: 'הגדרות ואמון' }} />
          </Stack>
        </ThemeProvider>
      </AppProvider>
    </>
  );
}
