import { Link, useLocalSearchParams } from 'expo-router';
import { useMemo, useState } from 'react';
import { Pressable, ScrollView, Text, View } from 'react-native';

import { OfflineDataNotice } from '@/components/offline-data-notice';
import { PrimaryButton } from '@/components/primary-button';
import { RouteLeg } from '@/components/route-leg';
import { ErrorState, LoadingState } from '@/components/screen-state';
import { SectionCard } from '@/components/section-card';
import { useOnlineStatus } from '@/hooks/use-connectivity';
import { defaultCoordinate, usePlan } from '@/hooks/use-transit-data';
import { colors, modeColors } from '@/theme/colors';

export function ActiveTripScreen() {
  const params = useLocalSearchParams<{ id?: string }>();
  const [step, setStep] = useState(0);
  const online = useOnlineStatus();
  const query = usePlan({
    origin: defaultCoordinate,
    destination: { latitude: 32.0542, longitude: 34.7519 },
  });
  const itinerary = useMemo(
    () => query.data?.itineraries.find((item) => item.id === params.id) ?? query.data?.itineraries[0],
    [params.id, query.data],
  );
  const currentLeg = itinerary?.legs[Math.min(step, (itinerary?.legs.length ?? 1) - 1)];

  if (!itinerary || !currentLeg) {
    return (
      <ScrollView contentInsetAdjustmentBehavior="automatic" contentContainerStyle={{ padding: 18, paddingBottom: 40, gap: 16 }}>
        <OfflineDataNotice online={online} updatedAt={query.dataUpdatedAt || undefined} />
        {query.isLoading ? <LoadingState label="טוענים את הנסיעה…" /> : null}
        {query.error ? <ErrorState message={query.error.message} retry={() => void query.refetch()} /> : null}
      </ScrollView>
    );
  }

  return (
    <ScrollView contentInsetAdjustmentBehavior="automatic" contentContainerStyle={{ padding: 18, paddingBottom: 40, gap: 16 }}>
      <OfflineDataNotice online={online} updatedAt={query.dataUpdatedAt || undefined} />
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
        <Link href="/(tabs)/(nearby)" asChild>
          <Pressable style={{ paddingVertical: 8 }}>
            <Text style={{ color: colors.primary, fontWeight: '800', textAlign: 'right' }}>
              שמירת התראה לנסיעה הבאה נעשית מרשימת התחנות
            </Text>
          </Pressable>
        </Link>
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
