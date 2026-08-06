import * as Notifications from 'expo-notifications';
import { Link, useLocalSearchParams } from 'expo-router';
import { useMemo, useState } from 'react';
import { Pressable, ScrollView, Text, View } from 'react-native';

import { PrimaryButton } from '@/components/primary-button';
import { RouteLeg } from '@/components/route-leg';
import { SectionCard } from '@/components/section-card';
import { defaultCoordinate, usePlan } from '@/hooks/use-transit-data';
import { colors, modeColors } from '@/theme/colors';

Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowBanner: true,
    shouldShowList: true,
    shouldPlaySound: false,
    shouldSetBadge: false,
  }),
});

export function ActiveTripScreen() {
  const params = useLocalSearchParams<{ id?: string }>();
  const [step, setStep] = useState(0);
  const [notificationMessage, setNotificationMessage] = useState<string>();
  const query = usePlan({
    origin: defaultCoordinate,
    destination: { latitude: 32.0542, longitude: 34.7519 },
  });
  const itinerary = useMemo(
    () => query.data?.itineraries.find((item) => item.id === params.id) ?? query.data?.itineraries[0],
    [params.id, query.data],
  );
  const currentLeg = itinerary?.legs[Math.min(step, (itinerary?.legs.length ?? 1) - 1)];

  async function scheduleReminder() {
    const permission = await Notifications.requestPermissionsAsync();
    if (!permission.granted) {
      setNotificationMessage('ההתראות חסומות בהגדרות המכשיר');
      return;
    }
    await Notifications.scheduleNotificationAsync({
      content: { title: 'דרך · מתקרבים ליעד', body: 'התחילו להתכונן לירידה בתחנה הבאה.' },
      trigger: { type: Notifications.SchedulableTriggerInputTypes.TIME_INTERVAL, seconds: 10 },
    });
    setNotificationMessage('התראת הדגמה תופיע בעוד 10 שניות');
  }

  if (!itinerary || !currentLeg) return null;

  return (
    <ScrollView contentInsetAdjustmentBehavior="automatic" contentContainerStyle={{ padding: 18, paddingBottom: 40, gap: 16 }}>
      <View style={{
        height: 185,
        borderRadius: 24,
        borderCurve: 'continuous',
        overflow: 'hidden',
        backgroundColor: '#DDE5DC',
        position: 'relative',
      }}>
        <View style={{ position: 'absolute', width: 360, height: 10, backgroundColor: '#FFFFFF', top: 80, left: -40, transform: [{ rotate: '-14deg' }] }} />
        <View style={{ position: 'absolute', width: 290, height: 9, backgroundColor: modeColors[currentLeg.mode], top: 95, left: 35, transform: [{ rotate: '-14deg' }] }} />
        <View style={{ position: 'absolute', width: 26, height: 26, borderRadius: 99, backgroundColor: colors.white, borderWidth: 7, borderColor: modeColors[currentLeg.mode], top: 72, left: 165 }} />
        <View style={{ position: 'absolute', bottom: 14, right: 14, left: 14, backgroundColor: 'rgba(255,255,255,0.94)', borderRadius: 17, padding: 13, gap: 3 }}>
          <Text selectable style={{ color: colors.label, fontWeight: '900', fontSize: 17, textAlign: 'right' }}>{currentLeg.instruction}</Text>
          <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right' }}>{currentLeg.durationMinutes} דק׳ לשלב הבא</Text>
        </View>
      </View>

      <View style={{ flexDirection: 'row-reverse', gap: 6 }}>
        {itinerary.legs.map((leg, index) => (
          <View key={leg.id} style={{ flex: 1, height: 6, borderRadius: 99, backgroundColor: index <= step ? modeColors[leg.mode] : colors.separator }} />
        ))}
      </View>

      <SectionCard eyebrow={`שלב ${step + 1} מתוך ${itinerary.legs.length}`} title="ההנחיה הבאה">
        <RouteLeg leg={currentLeg} isLast />
        <PrimaryButton disabled={step >= itinerary.legs.length - 1} onPress={() => setStep((value) => Math.min(value + 1, itinerary.legs.length - 1))}>
          סימון השלב כהושלם
        </PrimaryButton>
        <PrimaryButton secondary onPress={() => void scheduleReminder()}>בדיקת התראת ירידה</PrimaryButton>
        {notificationMessage ? <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right' }}>{notificationMessage}</Text> : null}
      </SectionCard>

      <SectionCard title="כל הנסיעה">
        {itinerary.legs.map((leg, index) => <RouteLeg key={leg.id} leg={leg} isLast={index === itinerary.legs.length - 1} />)}
      </SectionCard>

      <Link href="/(tabs)/(report)" asChild>
        <Pressable style={{ padding: 14 }}><Text style={{ color: colors.primary, fontWeight: '800', textAlign: 'center' }}>דיווח על בעיה בנסיעה</Text></Pressable>
      </Link>
    </ScrollView>
  );
}
