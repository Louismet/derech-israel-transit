import { Link, router, useLocalSearchParams } from 'expo-router';
import { useMemo, useState } from 'react';
import { Pressable, ScrollView, Text, View } from 'react-native';

import { OfflineDataNotice } from '@/components/offline-data-notice';
import { PrimaryButton } from '@/components/primary-button';
import { RouteLeg } from '@/components/route-leg';
import { ErrorState, LoadingState } from '@/components/screen-state';
import { SectionCard } from '@/components/section-card';
import { useActiveJourney } from '@/hooks/use-active-journey';
import { useOnlineStatus } from '@/hooks/use-connectivity';
import { useJourneyCompanion } from '@/hooks/use-journey-companion';
import { defaultCoordinate, usePlan } from '@/hooks/use-transit-data';
import { colors, modeColors } from '@/theme/colors';

const destinationCoordinate = { latitude: 32.0542, longitude: 34.7519 };

export function ActiveTripScreen() {
  const params = useLocalSearchParams<{ id?: string }>();
  const online = useOnlineStatus();
  const [origin, setOrigin] = useState(defaultCoordinate);
  const [rerouteRequested, setRerouteRequested] = useState(false);
  const [rerouteMessage, setRerouteMessage] = useState<string>();
  const query = usePlan({
    origin,
    destination: destinationCoordinate,
  });
  const itinerary = useMemo(
    () => query.data?.itineraries.find((item) => item.id === params.id) ?? query.data?.itineraries[0],
    [params.id, query.data],
  );
  const progress = useActiveJourney(itinerary?.id);
  const step = Math.min(progress.currentStep, (itinerary?.legs.length ?? 1) - 1);
  const currentLeg = itinerary?.legs[Math.max(0, step)];
  const companion = useJourneyCompanion(currentLeg?.geometry);
  const displayedRerouteMessage = rerouteRequested
    ? query.isFetching
      ? 'מחשבים מסלול חלופי…'
      : query.error?.message ?? (query.data ? 'המסלול חושב מחדש מהמיקום הנוכחי' : rerouteMessage)
    : rerouteMessage;

  function rerouteFromCurrentPosition() {
    if (!online) {
      setRerouteMessage('צריך חיבור לרשת כדי לחשב מסלול חדש');
      return;
    }
    if (!companion.position) {
      setRerouteMessage('הפעילו קודם ליווי מיקום כדי לחשב מסלול מהמקום הנוכחי');
      return;
    }
    setRerouteMessage('מחשבים מסלול חלופי…');
    setRerouteRequested(true);
    setOrigin(companion.position.coordinate);
    progress.setCurrentStep(0);
  }

  function finishJourney() {
    progress.clear();
    companion.stop();
    router.replace('/(tabs)/(home)');
  }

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
        <PrimaryButton disabled={step >= itinerary.legs.length - 1} onPress={() => progress.setCurrentStep(Math.min(step + 1, itinerary.legs.length - 1))}>
          סימון השלב כהושלם
        </PrimaryButton>
        <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right' }}>
          ההתקדמות נשמרת רק במכשיר, כדי לחזור לנסיעה לאחר סגירת האפליקציה.
        </Text>
        <Link href="/(tabs)/(nearby)" asChild>
          <Pressable style={{ paddingVertical: 8 }}>
            <Text style={{ color: colors.primary, fontWeight: '800', textAlign: 'right' }}>
              שמירת התראה לנסיעה הבאה נעשית מרשימת התחנות
            </Text>
          </Pressable>
        </Link>
      </SectionCard>

      <SectionCard title="ליווי והצלת נסיעה" eyebrow="מיקום בזמן השימוש בלבד">
        <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 21, textAlign: 'right' }}>
          בהפעלה יזומה נבדוק אם התרחקתם מתוואי השלב. הקואורדינטה נשארת בזיכרון ולא נכתבת למטמון או לשרת.
        </Text>
        {companion.status === 'watching' ? (
          <PrimaryButton secondary onPress={companion.stop}>הפסקת ליווי המיקום</PrimaryButton>
        ) : (
          <PrimaryButton secondary onPress={() => void companion.start()} disabled={companion.status === 'requesting'}>
            {companion.status === 'requesting' ? 'מאתרים את המיקום…' : 'הפעלת ליווי מיקום'}
          </PrimaryButton>
        )}
        {companion.message ? (
          <Text accessibilityRole="alert" selectable style={{ color: colors.secondaryLabel, textAlign: 'right', lineHeight: 20 }}>
            {companion.message}
          </Text>
        ) : null}
        {companion.status === 'watching' && !currentLeg.geometry?.length ? (
          <Text selectable style={{ color: colors.amber, fontWeight: '800', textAlign: 'right', lineHeight: 20 }}>
            לשלב הזה אין עדיין תוואי מפה מספיק לזיהוי סטייה אוטומטי. עדיין אפשר לחשב מסלול מחדש ידנית.
          </Text>
        ) : null}
        {companion.deviated ? (
          <View style={{ backgroundColor: colors.amberSoft, borderRadius: 16, padding: 13, gap: 4 }}>
            <Text selectable style={{ color: colors.amber, fontWeight: '900', textAlign: 'right' }}>ייתכן שסטיתם מהמסלול</Text>
            <Text selectable style={{ color: colors.label, textAlign: 'right', lineHeight: 20 }}>
              התקבלו שתי מדידות מדויקות במרחק של יותר מ־250 מטר מתוואי השלב. לא שינינו את המסלול בלי אישורכם.
            </Text>
          </View>
        ) : null}
        <PrimaryButton
          disabled={!online || !companion.position || query.isFetching}
          onPress={rerouteFromCurrentPosition}
        >
          {query.isFetching && rerouteRequested ? 'מחשבים מסלול חדש…' : 'חישוב מסלול מחדש מהמיקום שלי'}
        </PrimaryButton>
        {displayedRerouteMessage ? (
          <Text accessibilityRole="alert" selectable style={{ color: colors.primary, fontWeight: '800', textAlign: 'right' }}>
            {displayedRerouteMessage}
          </Text>
        ) : null}
      </SectionCard>

      <SectionCard title="כל הנסיעה">
        {itinerary.legs.map((leg, index) => <RouteLeg key={leg.id} leg={leg} isLast={index === itinerary.legs.length - 1} />)}
      </SectionCard>

      <Link href="/(tabs)/(report)" asChild>
        <Pressable style={{ padding: 14 }}><Text style={{ color: colors.primary, fontWeight: '800', textAlign: 'center' }}>דיווח על בעיה בנסיעה</Text></Pressable>
      </Link>
      <PrimaryButton secondary onPress={finishJourney}>סיום הנסיעה ומחיקת ההתקדמות</PrimaryButton>
    </ScrollView>
  );
}
