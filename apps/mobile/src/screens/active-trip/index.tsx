import type { Coordinate, Itinerary } from '@derech/contracts';
import { Link, router, useLocalSearchParams } from 'expo-router';
import { useEffect, useMemo, useState } from 'react';
import { Pressable, ScrollView, View } from 'react-native';

import { api } from '@/api/client';
import { CurrentJourneyEvidence } from '@/components/current-journey-evidence';
import { JourneyVoiceGuidance } from '@/components/journey-voice-guidance';
import { OfflineDataNotice } from '@/components/offline-data-notice';
import { PrimaryButton } from '@/components/primary-button';
import { RouteLeg } from '@/components/route-leg';
import { ErrorState, LoadingState } from '@/components/screen-state';
import { SectionCard } from '@/components/section-card';
import { Text } from '@/components/text';
import { TransferMarginNotice } from '@/components/transfer-margin-notice';
import { TransitMap } from '@/components/transit-map/index';
import { TransitStopGuide } from '@/components/transit-stop-guide';
import { WalkingStepGuide } from '@/components/walking-step-guide';
import { useActiveJourney } from '@/hooks/use-active-journey';
import {
  itineraryWithoutLiveEvidence,
  useOnlineStatus,
} from '@/hooks/use-connectivity';
import { useJourneyCompanion } from '@/hooks/use-journey-companion';
import { usePlan } from '@/hooks/use-transit-data';
import { useStorage } from '@/hooks/use-storage';
import {
  cancelActiveJourneyAlerts,
  scheduleActiveJourneyAlerts,
} from '@/notifications/active-journey-alerts';
import { selectActiveItinerary } from '@/navigation/active-itinerary-selection';
import { journeyVoiceInstruction } from '@/navigation/journey-voice-guidance';
import { validRoutePreference } from '@/navigation/route-preferences';
import { walkingDistanceLabel, walkingStepProgress } from '@/navigation/walking-step-progress';
import { walkingTurnTarget } from '@/navigation/walking-turn-proximity';
import { colors, modeColors } from '@/theme/colors';
import { fonts } from '@/theme/type';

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
    originLabel?: string;
    destinationLabel?: string;
  }>();
  const online = useOnlineStatus();
  const requestedOrigin = coordinateFromParams(params.originLat, params.originLon);
  const destinationCoordinate = coordinateFromParams(params.destinationLat, params.destinationLon);
  const [origin, setOrigin] = useState<Coordinate | undefined>(requestedOrigin);
  const [activeItineraryId, setActiveItineraryId] = useState(params.id);
  const [rerouteRequested, setRerouteRequested] = useState(false);
  const [rerouteBusy, setRerouteBusy] = useState(false);
  const [reroutedItinerary, setReroutedItinerary] = useState<Itinerary>();
  const [rerouteMessage, setRerouteMessage] = useState<string>();
  const [alertMessage, setAlertMessage] = useState<string>();
  const [alertBusy, setAlertBusy] = useState(false);
  const [voiceGuidanceEnabled, setVoiceGuidanceEnabled] = useStorage('settings.voiceGuidance', false);
  const progress = useActiveJourney(activeItineraryId);
  const snapshot = progress.snapshot;
  const requestedItineraryId = activeItineraryId ?? snapshot?.itinerary.id;
  const originLabel = params.originLabel ?? snapshot?.originLabel ?? 'נקודת המוצא';
  const destinationLabel = params.destinationLabel ?? snapshot?.destinationLabel ?? 'היעד';
  const planRequest = useMemo(() => (
    !rerouteRequested && origin && destinationCoordinate
      ? {
          origin,
          destination: destinationCoordinate,
          departureAt: validIsoDate(params.departureAt),
          arriveBy: params.arriveBy === 'true',
          accessible: params.accessible === 'true',
          preference: validRoutePreference(params.preference),
        }
      : undefined
  ), [
    destinationCoordinate,
    origin,
    params.accessible,
    params.arriveBy,
    params.departureAt,
    params.preference,
    rerouteRequested,
  ]);
  const query = usePlan(planRequest);
  const availableItineraries = useMemo(() => query.data?.itineraries.map(
    (candidate) => itineraryWithoutLiveEvidence(candidate, online),
  ), [online, query.data?.itineraries]);
  const { freshItinerary, itinerary, usingSnapshot } = useMemo(() => selectActiveItinerary({
    availableItineraries,
    requestedId: requestedItineraryId,
    snapshot,
    rerouteRequested,
    reroutedItinerary,
  }), [availableItineraries, requestedItineraryId, rerouteRequested, reroutedItinerary, snapshot]);
  const step = Math.min(progress.currentStep, (itinerary?.legs.length ?? 1) - 1);
  const currentLeg = itinerary?.legs[Math.max(0, step)];
  const walkingProgress = walkingStepProgress(currentLeg, progress.currentWalkingStep);
  const walkingTarget = walkingTurnTarget(currentLeg, progress.currentWalkingStep);
  const voiceInstruction = journeyVoiceInstruction(
    currentLeg,
    step,
    itinerary?.legs.length ?? 1,
    progress.currentWalkingStep,
  );
  const companion = useJourneyCompanion(currentLeg?.geometry, walkingTarget);
  const walkingActionLabel = walkingProgress?.hasNext
    ? companion.nearWalkingTurn
      ? 'הגעתי לפנייה — להנחיה הבאה'
      : 'להנחיית ההליכה הבאה'
    : walkingProgress && companion.nearWalkingTurn
      ? 'הגעתי לסוף ההליכה — לשלב הבא'
      : 'סימון השלב כהושלם';

  useEffect(() => {
    if (rerouteRequested || !freshItinerary || snapshot?.itinerary.id === freshItinerary.id) return;
    void progress.refreshSnapshot(freshItinerary, { originLabel, destinationLabel });
  }, [
    destinationLabel,
    freshItinerary,
    originLabel,
    progress,
    rerouteRequested,
    snapshot?.itinerary.id,
  ]);

  const displayedRerouteMessage = rerouteRequested
    ? rerouteBusy
      ? 'מחשבים מסלול חלופי…'
      : rerouteMessage
    : rerouteMessage;

  async function rerouteFromCurrentPosition() {
    if (!online) {
      setRerouteMessage('צריך חיבור לרשת כדי לחשב מסלול חדש');
      return;
    }
    if (!destinationCoordinate) {
      setRerouteMessage('כדי לחשב מסלול חדש צריך לבחור שוב את היעד ממסך הבית');
      return;
    }
    if (!companion.position) {
      setRerouteMessage('הפעילו קודם ליווי מיקום כדי לחשב מסלול מהמקום הנוכחי');
      return;
    }
    setRerouteMessage('מחשבים מסלול חלופי…');
    setRerouteRequested(true);
    setRerouteBusy(true);
    const nextOrigin = companion.position.coordinate;
    setOrigin(nextOrigin);
    try {
      if (progress.alertsEnabled) {
        await cancelActiveJourneyAlerts(progress.alertNotificationIds);
        progress.setAlerts([]);
        setAlertMessage('התראות המסלול הקודם בוטלו; אפשר להפעיל אותן מחדש לאחר החישוב');
      }
      const response = await api.plan({
        origin: nextOrigin,
        destination: destinationCoordinate,
        arriveBy: false,
        accessible: params.accessible === 'true',
        preference: validRoutePreference(params.preference),
      });
      const nextItinerary = response.itineraries[0];
      if (!nextItinerary) {
        setRerouteMessage('לא נמצא מסלול חלופי מהמיקום הנוכחי');
        return;
      }
      await progress.start(nextItinerary, {
        originLabel: 'המיקום הנוכחי',
        destinationLabel,
      });
      setReroutedItinerary(nextItinerary);
      setActiveItineraryId(nextItinerary.id);
      setRerouteMessage('המסלול חושב מחדש מהמיקום הנוכחי');
    } catch (error) {
      setRerouteMessage(error instanceof Error ? error.message : 'לא ניתן היה לחשב מסלול חלופי');
    } finally {
      setRerouteBusy(false);
    }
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
    const missingMessage = requestedItineraryId && query.data
      ? 'המסלול המדויק שבחרתם כבר אינו זמין. לא החלפנו אותו במסלול אחר — בחרו מסלול חדש כדי להמשיך.'
      : 'לא נמצאה נסיעה שמורה במכשיר. בחרו מסלול חדש כדי להתחיל.';
    return (
      <ScrollView contentInsetAdjustmentBehavior="automatic" contentContainerStyle={{ padding: 18, paddingBottom: 40, gap: 16 }}>
        <OfflineDataNotice online={online} updatedAt={query.dataUpdatedAt || undefined} />
        {planRequest && query.isLoading ? <LoadingState label="טוענים את הנסיעה…" /> : null}
        {query.error ? <ErrorState message={query.error.message} retry={() => void query.refetch()} /> : null}
        {!query.isLoading && !query.error ? <ErrorState message={missingMessage} /> : null}
        <PrimaryButton onPress={() => router.replace('/(tabs)/(home)')}>בחירת מסלול חדש</PrimaryButton>
      </ScrollView>
    );
  }

  return (
    <ScrollView contentInsetAdjustmentBehavior="automatic" contentContainerStyle={{ padding: 18, paddingBottom: 40, gap: 16 }}>
      <OfflineDataNotice online={online} updatedAt={query.dataUpdatedAt || undefined} />
      {usingSnapshot ? (
        <View accessibilityRole="alert" style={{ backgroundColor: colors.amberSoft, borderRadius: 18, borderCurve: 'continuous', padding: 14, gap: 4 }}>
          <Text selectable style={{ color: colors.amber, fontFamily: fonts.black, textAlign: 'right' }}>
            הנסיעה שוחזרה מהמכשיר
          </Text>
          <Text selectable style={{ color: colors.label, lineHeight: 20, textAlign: 'right' }}>
            מוצגים הזמנים וההנחיות שנשמרו, ללא מידע חי. המיקום המדויק ותוואי המפה לא נשמרו.
          </Text>
        </View>
      ) : null}
      {currentLeg.geometry?.length || origin || destinationCoordinate || companion.position ? (
        <TransitMap
          origin={currentLeg.geometry?.[0] ?? origin}
          destination={currentLeg.geometry?.at(-1) ?? destinationCoordinate}
          passenger={companion.position?.coordinate}
          geometry={currentLeg.geometry}
          routeColor={modeColors[currentLeg.mode]}
          overlayTitle={walkingProgress?.step.instruction ?? currentLeg.instruction}
          overlayDetail={walkingProgress
            ? `אורך ההנחיה: ${walkingDistanceLabel(walkingProgress.step.distanceMeters)}`
            : `${currentLeg.durationMinutes} דק׳ לשלב הבא`}
        />
      ) : (
        <SectionCard title="המפה לא נשמרה" eyebrow="הגנה על המיקום שלך">
          <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 21, textAlign: 'right' }}>
            אפשר להמשיך לפי שלבי הנסיעה השמורים. לצפייה במפה או לחישוב מסלול חדש, בחרו שוב מוצא ויעד ממסך הבית.
          </Text>
        </SectionCard>
      )}

      <View style={{ flexDirection: 'row-reverse', gap: 6 }}>
        {itinerary.legs.map((leg, index) => (
          <View key={leg.id} style={{ flex: 1, height: 6, borderRadius: 99, backgroundColor: index <= step ? modeColors[leg.mode] : colors.separator }} />
        ))}
      </View>

      <SectionCard eyebrow={`שלב ${step + 1} מתוך ${itinerary.legs.length}`} title="ההנחיה הבאה">
        <RouteLeg leg={currentLeg} isLast />
        <TransitStopGuide key={currentLeg.id} leg={currentLeg} />
        <WalkingStepGuide leg={currentLeg} stepIndex={progress.currentWalkingStep} />
        <JourneyVoiceGuidance
          enabled={voiceGuidanceEnabled}
          instruction={voiceInstruction}
          setEnabled={setVoiceGuidanceEnabled}
        />
        {walkingProgress && companion.nearWalkingTurn ? (
          <View
            accessibilityRole="alert"
            style={{ backgroundColor: colors.blueSoft, borderRadius: 16, borderCurve: 'continuous', padding: 13, gap: 4 }}>
            <Text selectable style={{ color: colors.blue, fontFamily: fonts.black, textAlign: 'right' }}>
              {walkingProgress.hasNext ? 'נראה שהתקרבת לפנייה הבאה' : 'נראה שהתקרבת לסוף מקטע ההליכה'}
            </Text>
            <Text selectable style={{ color: colors.label, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
              התקבלו שתי מדידות מדויקות במרחק של כ־{walkingDistanceLabel(companion.walkingTurnDistanceMeters ?? 0)}. בדקו את הסביבה ואשרו לפני המעבר.
            </Text>
          </View>
        ) : null}
        {walkingProgress && companion.status !== 'watching' ? (
          <PrimaryButton
            secondary
            disabled={companion.status === 'requesting'}
            onPress={() => void companion.start()}>
            {companion.status === 'requesting' ? 'מאתרים את המיקום…' : 'הפעלת רמזי פנייה לפי מיקום'}
          </PrimaryButton>
        ) : null}
        <TransferMarginNotice itinerary={itinerary} currentStep={step} />
        <PrimaryButton
          disabled={!walkingProgress?.hasNext && step >= itinerary.legs.length - 1}
          accessibilityLabel={walkingActionLabel}
          onPress={() => {
            if (walkingProgress?.hasNext) {
              progress.setCurrentWalkingStep(walkingProgress.index + 1);
              return;
            }
            progress.setCurrentStep(Math.min(step + 1, itinerary.legs.length - 1));
          }}>
          {walkingActionLabel}
        </PrimaryButton>
        {walkingProgress ? (
          <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
            המעבר בין הנחיות ההליכה נעשה ידנית. האפליקציה לא מסמנת פנייה כהושלמה לפי המיקום בלי אישור שלך.
          </Text>
        ) : null}
        <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right' }}>
          ההתקדמות נשמרת רק במכשיר, כדי לחזור לנסיעה לאחר סגירת האפליקציה.
        </Text>
        <Link href="/(tabs)/(nearby)" asChild>
          <Pressable style={{ paddingVertical: 8 }}>
            <Text style={{ color: colors.primary, fontFamily: fonts.bold, textAlign: 'right' }}>
              שמירת התראה לנסיעה הבאה נעשית מרשימת התחנות
            </Text>
          </Pressable>
        </Link>
      </SectionCard>

      {currentLeg.journeyPointId ? (
        <CurrentJourneyEvidence
          journeyPointId={currentLeg.journeyPointId}
          online={online}
        />
      ) : null}

      <SectionCard title="התראות למסע" eyebrow="ללא מיקום ברקע">
        <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 21, textAlign: 'right' }}>
          נשמור במכשיר תזכורות ליציאה, לעלייה, להכנה לירידה, להחלפה ולהגעה לפי הזמנים במסלול הזה. שינוי חי דורש לפתוח את האפליקציה ולבדוק שוב.
        </Text>
        <PrimaryButton secondary disabled={alertBusy} onPress={() => void toggleJourneyAlerts()}>
          {alertBusy
            ? 'מעדכנים…'
            : progress.alertsEnabled ? 'ביטול התראות המסע' : 'הפעלת התראות למסע'}
        </PrimaryButton>
        {alertMessage ? (
          <Text accessibilityRole="alert" selectable style={{ color: colors.primary, fontFamily: fonts.bold, textAlign: 'right' }}>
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
          <Text selectable style={{ color: colors.amber, fontFamily: fonts.bold, textAlign: 'right', lineHeight: 20 }}>
            {destinationCoordinate
              ? 'לשלב הזה אין עדיין תוואי מפה מספיק לזיהוי סטייה אוטומטי. עדיין אפשר לחשב מסלול מחדש ידנית.'
              : 'למסלול השמור אין תוואי מפה או יעד מדויק. כדי לחשב מחדש צריך לבחור שוב יעד ממסך הבית.'}
          </Text>
        ) : null}
        {companion.deviated ? (
          <View style={{ backgroundColor: colors.amberSoft, borderRadius: 16, padding: 13, gap: 4 }}>
            <Text selectable style={{ color: colors.amber, fontFamily: fonts.black, textAlign: 'right' }}>ייתכן שסטיתם מהמסלול</Text>
            <Text selectable style={{ color: colors.label, textAlign: 'right', lineHeight: 20 }}>
              התקבלו שתי מדידות מדויקות במרחק של יותר מ־250 מטר מתוואי השלב. לא שינינו את המסלול בלי אישורכם.
            </Text>
          </View>
        ) : null}
        <PrimaryButton
          disabled={!online || !destinationCoordinate || !companion.position || rerouteBusy}
          onPress={() => void rerouteFromCurrentPosition()}
        >
          {rerouteBusy ? 'מחשבים מסלול חדש…' : 'חישוב מסלול מחדש מהמיקום שלי'}
        </PrimaryButton>
        {displayedRerouteMessage ? (
          <Text accessibilityRole="alert" selectable style={{ color: colors.primary, fontFamily: fonts.bold, textAlign: 'right' }}>
            {displayedRerouteMessage}
          </Text>
        ) : null}
      </SectionCard>

      <SectionCard title="כל הנסיעה">
        {itinerary.legs.map((leg, index) => <RouteLeg key={leg.id} leg={leg} isLast={index === itinerary.legs.length - 1} />)}
      </SectionCard>

      <Link
        href={currentLeg.journeyPointId
          ? {
              pathname: '/(tabs)/(report)',
              params: { journeyPointId: currentLeg.journeyPointId },
            }
          : '/(tabs)/(report)'}
        asChild
      >
        <Pressable style={{ padding: 14 }}>
          <Text style={{ color: colors.primary, fontFamily: fonts.bold, textAlign: 'center' }}>
            {currentLeg.journeyPointId ? 'דיווח על הנסיעה הנוכחית' : 'דיווח על נסיעה קרובה'}
          </Text>
        </Pressable>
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
): Coordinate | undefined {
  const parsedLatitude = Number(latitude);
  const parsedLongitude = Number(longitude);
  if (!latitude || !longitude || !Number.isFinite(parsedLatitude) || !Number.isFinite(parsedLongitude)) {
    return undefined;
  }
  return { latitude: parsedLatitude, longitude: parsedLongitude };
}
