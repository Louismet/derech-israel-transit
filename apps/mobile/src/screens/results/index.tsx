import type { Coordinate, Itinerary, ItineraryPreference } from '@derech/contracts';
import { router, useLocalSearchParams } from 'expo-router';
import { useMemo, useState } from 'react';
import { Pressable, ScrollView, Switch, TextInput, View } from 'react-native';

import { OfflineDataNotice } from '@/components/offline-data-notice';
import { PrimaryButton } from '@/components/primary-button';
import { RouteCard } from '@/components/route-card';
import { Icon } from '@/components/icon';
import { ErrorState, LoadingState } from '@/components/screen-state';
import { SectionCard } from '@/components/section-card';
import { Text } from '@/components/text';
import {
  itineraryWithoutLiveEvidence,
  useOnlineStatus,
} from '@/hooks/use-connectivity';
import { useActiveJourney } from '@/hooks/use-active-journey';
import { useSavedJourneys } from '@/hooks/use-saved-journeys';
import { useStorage } from '@/hooks/use-storage';
import {
  defaultCoordinate,
  useJourneyPoints,
  usePlan,
} from '@/hooks/use-transit-data';
import {
  cancelSavedJourneyReminders,
  scheduleSavedJourneyReminders,
} from '@/notifications/saved-journey-reminders';
import {
  routePreferenceOptions,
  validRoutePreference,
} from '@/navigation/route-preferences';
import { swappedResultsParams } from '@/navigation/results-link';
import { formatIsraelTime, israelWeekday, isValidDepartureTime } from '@/saved/journey-schedule';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';
import { formatClock } from '@/utils/format';

const dayLabels = ['א׳', 'ב׳', 'ג׳', 'ד׳', 'ה׳', 'ו׳', 'ש׳'];

export function ResultsScreen() {
  const params = useLocalSearchParams<{
    originLat?: string;
    originLon?: string;
    destinationLat?: string;
    destinationLon?: string;
    originLabel?: string;
    destinationLabel?: string;
    departureAt?: string;
    arriveBy?: string;
    accessible?: string;
    preference?: string;
  }>();
  const online = useOnlineStatus();
  const activeJourney = useActiveJourney();
  const [accessibilityPreference] = useStorage('settings.accessibility', false);
  const savedJourneys = useSavedJourneys();
  const origin: Coordinate = coordinateFromParams(params.originLat, params.originLon, defaultCoordinate);
  const destination: Coordinate = coordinateFromParams(
    params.destinationLat,
    params.destinationLon,
    { latitude: 32.0542, longitude: 34.7519 },
  );
  const requestedDepartureAt = validIsoDate(params.departureAt);
  const arriveBy = params.arriveBy === 'true';
  const [routePreference, setRoutePreference] = useState<ItineraryPreference>(
    validRoutePreference(params.preference),
  );
  const accessible = routePreference === 'accessible' || (params.accessible === undefined
    ? accessibilityPreference
    : params.accessible === 'true');
  const [journeyTitle, setJourneyTitle] = useState(params.destinationLabel ?? 'הנסיעה הקבועה שלי');
  const [departureTime, setDepartureTime] = useState(
    requestedDepartureAt ? formatIsraelTime(new Date(requestedDepartureAt)) : '08:00',
  );
  const [weekdays, setWeekdays] = useState(
    requestedDepartureAt ? [israelWeekday(new Date(requestedDepartureAt))] : [0, 1, 2, 3, 4],
  );
  const [remindersEnabled, setRemindersEnabled] = useState(false);
  const [savingJourney, setSavingJourney] = useState(false);
  const [saveMessage, setSaveMessage] = useState<string>();
  const [savePanelOpen, setSavePanelOpen] = useState(false);
  const query = usePlan({
    origin,
    destination,
    departureAt: requestedDepartureAt,
    arriveBy,
    accessible,
    maxWalkingMeters: 1200,
    preference: routePreference,
  });
  const journeyPointIds = useMemo(() => [
    ...new Set(
      (query.data?.itineraries ?? [])
        .flatMap((itinerary) => itinerary.legs)
        .map((leg) => leg.journeyPointId)
        .filter((value): value is string => Boolean(value)),
    ),
  ].sort(), [query.data?.itineraries]);
  const currentEvidence = useJourneyPoints(online ? journeyPointIds : []);
  const currentArrivals = useMemo(() => {
    const fresh = online
      && currentEvidence.data
      && !currentEvidence.isError
      && !(currentEvidence.isFetching && currentEvidence.isStale);
    if (!fresh) return {};
    return Object.fromEntries(
      currentEvidence.data.journeys.map((detail) => [
        detail.arrival.journeyPointId,
        detail.arrival,
      ]),
    );
  }, [
    currentEvidence.data,
    currentEvidence.isError,
    currentEvidence.isFetching,
    currentEvidence.isStale,
    online,
  ]);
  const latestDataUpdatedAt = Math.max(
    query.dataUpdatedAt || 0,
    currentEvidence.dataUpdatedAt || 0,
  );

  function toggleWeekday(day: number) {
    setWeekdays((current) => current.includes(day)
      ? current.filter((value) => value !== day)
      : [...current, day].sort());
    setSaveMessage(undefined);
  }

  async function saveRecurringJourney() {
    if (!isValidDepartureTime(departureTime)) {
      setSaveMessage('יש להזין שעה בפורמט 08:30');
      return;
    }
    if (!weekdays.length) {
      setSaveMessage('יש לבחור לפחות יום אחד');
      return;
    }
    const input = {
      title: journeyTitle,
      origin: { label: params.originLabel ?? 'המיקום שלי', coordinate: origin },
      destination: { label: params.destinationLabel ?? 'היעד', coordinate: destination },
      departureTime,
      arriveBy,
      weekdays,
      accessible,
      preference: routePreference,
      remindersEnabled: false,
      reminderNotificationIds: [] as string[],
    };
    setSavingJourney(true);
    try {
      const saved = savedJourneys.save(input);
      if (!saved) {
        setSaveMessage('לא ניתן לשמור בלי שם תקין');
        return;
      }
      const previous = savedJourneys.journeys.find((journey) => journey.id === saved.id);
      if (arriveBy) {
        await cancelSavedJourneyReminders(previous?.reminderNotificationIds);
        savedJourneys.save({
          ...input,
          notificationReference: saved.notificationReference,
        });
        setSaveMessage('הנסיעה נשמרה; זמן היציאה יחושב מחדש בכל פתיחה ולכן לא נקבעה תזכורת קבועה');
        return;
      }
      if (!remindersEnabled) {
        await cancelSavedJourneyReminders(previous?.reminderNotificationIds);
        savedJourneys.save({
          ...input,
          notificationReference: saved.notificationReference,
        });
        setSaveMessage('הנסיעה נשמרה במכשיר');
        return;
      }
      const result = await scheduleSavedJourneyReminders(saved, previous?.reminderNotificationIds);
      savedJourneys.save({
        ...input,
        notificationReference: saved.notificationReference,
        remindersEnabled: result.accepted,
        reminderNotificationIds: result.notificationIds,
      });
      setSaveMessage(result.message);
    } catch {
      setSaveMessage('הנסיעה נשמרה, אך לא ניתן היה לעדכן את התזכורת');
    } finally {
      setSavingJourney(false);
    }
  }

  async function openItinerary(itinerary: Itinerary) {
    const originLabel = params.originLabel ?? 'המיקום שלי';
    const destinationLabel = params.destinationLabel ?? 'היעד';
    try {
      await activeJourney.start(itinerary, { originLabel, destinationLabel });
    } catch {
      // Opening the chosen route remains useful if device-local storage is unavailable.
    } finally {
      router.push({
        pathname: '/active-trip',
        params: {
          id: itinerary.id,
          originLat: String(origin.latitude),
          originLon: String(origin.longitude),
          destinationLat: String(destination.latitude),
          destinationLon: String(destination.longitude),
          originLabel,
          destinationLabel,
          departureAt: requestedDepartureAt,
          arriveBy: String(arriveBy),
          accessible: String(accessible),
          preference: routePreference,
        },
      });
    }
  }
  return (
    <ScrollView contentInsetAdjustmentBehavior="automatic" contentContainerStyle={{ padding: 18, paddingBottom: 40, gap: 16 }}>
      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 12 }}>
        <View style={{ flex: 1, gap: 5 }}>
          <Text selectable style={{ color: colors.label, fontSize: 21, fontFamily: fonts.bold, textAlign: 'right' }}>
            {params.originLabel ?? 'המיקום שלי'} ← {params.destinationLabel ?? 'יפו העתיקה'}
          </Text>
          <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right' }}>
            {requestedDepartureAt
              ? `${arriveBy ? 'הגעה עד' : 'יציאה'} ${formatClock(requestedDepartureAt)}`
              : 'עכשיו'} · אוטובוס, רכבת, רכבת קלה והליכה
          </Text>
        </View>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="חישוב המסלול בכיוון ההפוך"
          onPress={() => router.replace({ pathname: '/results', params: swappedResultsParams(params) })}
          style={({ pressed }) => ({
            width: 46,
            height: 46,
            borderRadius: 99,
            alignItems: 'center',
            justifyContent: 'center',
            backgroundColor: colors.primarySoft,
            opacity: pressed ? 0.72 : 1,
          })}
        >
          <Icon name="swap" size={20} color={colors.primary} />
        </Pressable>
      </View>
      <ScrollView
        accessibilityRole="radiogroup"
        aria-label="מה חשוב יותר במסלול?"
        horizontal
        showsHorizontalScrollIndicator={false}
        style={{ marginHorizontal: -18 }}
        contentContainerStyle={{ flexDirection: 'row-reverse', gap: 8, paddingHorizontal: 18 }}>
        {routePreferenceOptions.map((item) => {
          const selected = routePreference === item.value;
          return (
            <Pressable
              key={item.value}
              accessibilityRole="radio"
              aria-checked={selected}
              accessibilityState={{ checked: selected }}
              onPress={() => setRoutePreference(item.value)}
              style={{
                backgroundColor: selected ? colors.primary : colors.elevated,
                borderRadius: 999,
                borderWidth: 1,
                borderColor: selected ? colors.primary : colors.separator,
                paddingHorizontal: 14,
                paddingVertical: 9,
              }}
            >
              <Text style={{ color: selected ? colors.white : colors.primary, fontFamily: fonts.bold, fontSize: 13 }}>
                {item.label}
              </Text>
            </Pressable>
          );
        })}
      </ScrollView>
      {routePreference === 'accessible' ? (
        <Text selectable style={{ color: colors.amber, fontSize: 11, lineHeight: 17, textAlign: 'right' }}>
          נגישות מחושבת לפי המידע הקיים בלוחות הזמנים ובמפה. מידע חסר לא הופך מסלול למובטח כנגיש.
        </Text>
      ) : null}
      <OfflineDataNotice online={online} updatedAt={latestDataUpdatedAt || undefined} />
      {query.isLoading ? <LoadingState label="מחשבים מסלולים והחלפות…" /> : null}
      {query.error && !query.data ? <ErrorState message={query.error.message} retry={() => void query.refetch()} /> : null}
      {online && journeyPointIds.length > 0 && currentEvidence.isError ? (
        <View accessibilityRole="alert" style={{ backgroundColor: colors.amberSoft, borderRadius: 14, gap: 4, padding: 12 }}>
          <Text selectable style={{ color: colors.amber, fontFamily: fonts.black, textAlign: 'right' }}>
            מצב הנסיעות לא התעדכן
          </Text>
          <Text selectable style={{ color: colors.label, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
            המסלולים עדיין מוצגים לפי התכנון, ללא מסקנה שהשירות בוטל.
          </Text>
        </View>
      ) : null}
      {query.data?.itineraries.map((itinerary) => {
        const displayItinerary = itineraryWithoutLiveEvidence(itinerary, online);
        return (
          <RouteCard
            key={itinerary.id}
            itinerary={displayItinerary}
            currentArrivals={currentArrivals}
            onPress={() => void openItinerary(displayItinerary)}
          />
        );
      })}
      <SectionCard eyebrow="נשמרת רק במכשיר">
        <Pressable
          accessibilityRole="button"
          accessibilityState={{ expanded: savePanelOpen }}
          onPress={() => setSavePanelOpen((open) => !open)}
          style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 10 }}
        >
          <Icon name="saved" size={17} color={colors.primary} />
          <Text style={{ flex: 1, color: colors.label, fontSize: 19, fontFamily: fonts.black, textAlign: 'right' }}>
            שמירת נסיעה קבועה
          </Text>
          <Icon name={savePanelOpen ? 'collapse' : 'expand'} size={17} color={colors.primary} />
        </Pressable>
        {savePanelOpen ? (
        <>
        <TextInput
          accessibilityLabel="שם הנסיעה השמורה"
          value={journeyTitle}
          onChangeText={(value) => {
            setJourneyTitle(value);
            setSaveMessage(undefined);
          }}
          maxLength={60}
          placeholder="לדוגמה: לעבודה"
          placeholderTextColor={colors.secondaryLabel}
          style={{ minHeight: 48, borderWidth: 1, borderColor: colors.separator, borderRadius: 14, paddingHorizontal: 13, color: colors.label, textAlign: 'right', writingDirection: 'rtl' }}
        />
        <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 12 }}>
          <Text selectable style={{ flex: 1, color: colors.label, fontFamily: fonts.bold, textAlign: 'right' }}>
            {arriveBy ? 'שעת הגעה רצויה' : 'שעת יציאה רגילה'}
          </Text>
          <TextInput
            accessibilityLabel={arriveBy ? 'שעת הגעה רצויה' : 'שעת יציאה רגילה'}
            value={departureTime}
            onChangeText={(value) => {
              setDepartureTime(value);
              setSaveMessage(undefined);
            }}
            keyboardType="numbers-and-punctuation"
            maxLength={5}
            placeholder="08:30"
            placeholderTextColor={colors.secondaryLabel}
            style={{ width: 86, minHeight: 44, borderWidth: 1, borderColor: colors.separator, borderRadius: 13, paddingHorizontal: 12, color: colors.label, textAlign: 'center', fontVariant: ['tabular-nums'] }}
          />
        </View>
        <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right' }}>באילו ימים הנסיעה חוזרת?</Text>
        <View style={{ flexDirection: 'row-reverse', flexWrap: 'wrap', gap: 8 }}>
          {dayLabels.map((label, day) => {
            const selected = weekdays.includes(day);
            return (
              <Pressable
                key={label}
                accessibilityRole="button"
                accessibilityState={{ selected }}
                onPress={() => toggleWeekday(day)}
                style={{ width: 39, height: 39, borderRadius: 99, alignItems: 'center', justifyContent: 'center', backgroundColor: selected ? colors.primary : colors.elevated, borderWidth: 1, borderColor: selected ? colors.primary : colors.separator }}
              >
                <Text style={{ color: selected ? colors.white : colors.label, fontFamily: fonts.black }}>{label}</Text>
              </Pressable>
            );
          })}
        </View>
        <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
          {accessible ? 'הנסיעה תיפתח עם העדפת מסלול נגיש.' : 'אפשר להפעיל העדפת מסלול נגיש בהגדרות.'}
        </Text>
        <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 12, paddingVertical: 3 }}>
          <View style={{ flex: 1, gap: 3 }}>
            <Text selectable style={{ color: colors.label, fontFamily: fonts.bold, textAlign: 'right' }}>
              {arriveBy ? 'התזכורת תחושב בעתיד לפי המסלול' : 'תזכורת 15 דקות לפני'}
            </Text>
            <Text selectable style={{ color: colors.secondaryLabel, fontSize: 11, lineHeight: 16, textAlign: 'right' }}>
              {arriveBy
                ? 'שעת היציאה יכולה להשתנות, ולכן לא נקבע תזכורת שבועית מטעה.'
                : 'תזכורת מקומית בלבד; לא נשלח את לוח הנסיעות לשרת.'}
            </Text>
          </View>
          <Switch
            disabled={arriveBy}
            value={arriveBy ? false : remindersEnabled}
            onValueChange={setRemindersEnabled}
            trackColor={{ true: colors.primary }}
          />
        </View>
        <PrimaryButton secondary disabled={savingJourney} onPress={() => void saveRecurringJourney()}>
          {savingJourney ? 'שומרים…' : 'שמירת הנסיעה הקבועה'}
        </PrimaryButton>
        {saveMessage ? (
          <Text
            accessibilityRole="alert"
            selectable
            style={{
              color: saveMessage.includes('אך') ? colors.amber : saveMessage.startsWith('הנסיעה') ? colors.primary : colors.red,
              fontFamily: fonts.bold,
              textAlign: 'right',
            }}
          >
            {saveMessage}
          </Text>
        ) : null}
        </>
        ) : null}
      </SectionCard>
      <View style={{ backgroundColor: colors.amberSoft, borderRadius: 18, borderCurve: 'continuous', padding: 15, gap: 5 }}>
        <Text selectable style={{ color: colors.amber, fontFamily: fonts.bold, textAlign: 'right' }}>למה יש מסלול “מומלץ”?</Text>
        <Text selectable style={{ color: colors.label, lineHeight: 20, textAlign: 'right' }}>
          הוא מאזן זמן, הליכה והחלפות. אמינות היסטורית לא משפיעה על הדירוג לפני שהיא עוברת בדיקות דיוק על מידע עתידי.
        </Text>
      </View>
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
