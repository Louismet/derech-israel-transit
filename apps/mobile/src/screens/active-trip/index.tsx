import type { Coordinate } from '@derech/contracts';
import { Link, router, useLocalSearchParams } from 'expo-router';
import { useMemo, useState } from 'react';
import { Pressable, ScrollView, Text, View } from 'react-native';

import { OfflineDataNotice } from '@/components/offline-data-notice';
import { PrimaryButton } from '@/components/primary-button';
import { RouteLeg } from '@/components/route-leg';
import { ErrorState, LoadingState } from '@/components/screen-state';
import { SectionCard } from '@/components/section-card';
import { TransitMap } from '@/components/transit-map/index';
import { useActiveJourney } from '@/hooks/use-active-journey';
import { useOnlineStatus } from '@/hooks/use-connectivity';
import { useJourneyCompanion } from '@/hooks/use-journey-companion';
import { defaultCoordinate, usePlan } from '@/hooks/use-transit-data';
import {
  cancelActiveJourneyAlerts,
  scheduleActiveJourneyAlerts,
} from '@/notifications/active-journey-alerts';
import { validRoutePreference } from '@/navigation/route-preferences';
import { colors, modeColors } from '@/theme/colors';

export function ActiveTripScreen() {
  const params = useLocalSearchParams<{
    id?: string;
    originLat?: string;
    originLon?: string;
    destinationLat?: string;
    destinationLon?: string;
    departureAt?: string;
    arriveBy?: string;
    accessible?: string;
    preference?: string;
  }>();
  const online = useOnlineStatus();
  const requestedOrigin = coordinateFromParams(params.originLat, params.originLon, defaultCoordinate);
  const destinationCoordinate = coordinateFromParams(
    params.destinationLat,
    params.destinationLon,
    { latitude: 32.0542, longitude: 34.7519 },
  );
  const [origin, setOrigin] = useState(requestedOrigin);
  const [rerouteRequested, setRerouteRequested] = useState(false);
  const [rerouteMessage, setRerouteMessage] = useState<string>();
  const [alertMessage, setAlertMessage] = useState<string>();
  const [alertBusy, setAlertBusy] = useState(false);
  const query = usePlan({
    origin,
    destination: destinationCoordinate,
    departureAt: rerouteRequested ? undefined : validIsoDate(params.departureAt),
    arriveBy: rerouteRequested ? false : params.arriveBy === 'true',
    accessible: params.accessible === 'true',
    preference: validRoutePreference(params.preference),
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
    if (progress.alertsEnabled) {
      void cancelActiveJourneyAlerts(progress.alertNotificationIds);
      setAlertMessage('התראות המסלול הקודם בוטלו; אפשר להפעיל אותן מחדש לאחר החישוב');
    }
    setOrigin(companion.position.coordinate);
    progress.setCurrentStep(0, false);
  }

  async function toggleJourneyAlerts() {
    if (!itinerary) return;
    setAlertBusy(true);
    try {
      if (progress.alertsEnabled) {
        await cancelActiveJourneyAlerts(progress.alertNotificationIds);
        progress.setAlerts([]);
        setAlertMessage('התראות המסע בוטלו');
        return;
      }
      const result = await scheduleActiveJourneyAlerts(itinerary, progress.alertNotificationIds);
      progress.setAlerts(result.notificationIds);
      setAlertMessage(result.message);
    } catch {
      setAlertMessage('לא ניתן היה לעדכן את התראות המסע');
    } finally {
      setAlertBusy(false);
    }
  }

  async function finishJourney() {
    await cancelActiveJourneyAlerts(progress.alertNotificationIds);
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
      <TransitMap
        origin={currentLeg.geometry?.[0] ?? origin}
        destination={currentLeg.geometry?.at(-1) ?? destinationCoordinate}
        passenger={companion.position?.coordinate}
        geometry={currentLeg.geometry}
        routeColor={modeColors[currentLeg.mode]}
        overlayTitle={currentLeg.instruction}
        overlayDetail={`${currentLeg.durationMinutes} דק׳ לשלב הבא`}
      />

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

      <SectionCard title="התראות למסע" eyebrow="ללא מיקום ברקע">
        <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 21, textAlign: 'right' }}>
          נשמור במכשיר תזכורות ליציאה, להחלפה ולהגעה לפי הזמנים במסלול הזה. שינוי חי דורש לפתוח את האפליקציה ולבדוק שוב.
        </Text>
        <PrimaryButton secondary disabled={alertBusy} onPress={() => void toggleJourneyAlerts()}>
          {alertBusy
            ? 'מעדכנים…'
            : progress.alertsEnabled ? 'ביטול התראות המסע' : 'הפעלת התראות למסע'}
        </PrimaryButton>
        {alertMessage ? (
          <Text accessibilityRole="alert" selectable style={{ color: colors.primary, fontWeight: '800', textAlign: 'right' }}>
            {alertMessage}
          </Text>
        ) : null}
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
      <PrimaryButton secondary onPress={() => void finishJourney()}>סיום הנסיעה ומחיקת ההתקדמות</PrimaryButton>
    </ScrollView>
  );
}

function validIsoDate(value?: string) {
  if (!value) return undefined;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? undefined : date.toISOString();
}

function coordinateFromParams(
  latitude: string | undefined,
  longitude: string | undefined,
  fallback: Coordinate,
): Coordinate {
  const parsedLatitude = Number(latitude);
  const parsedLongitude = Number(longitude);
  if (!Number.isFinite(parsedLatitude) || !Number.isFinite(parsedLongitude)) return fallback;
  return { latitude: parsedLatitude, longitude: parsedLongitude };
}
