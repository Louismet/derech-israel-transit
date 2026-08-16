import type { SavedJourney } from '@derech/contracts';
import { Link, router, useLocalSearchParams } from 'expo-router';
import { useEffect, useRef } from 'react';
import { Platform, Pressable, ScrollView, useWindowDimensions, View } from 'react-native';

import { ArrivalRow } from '@/components/arrival-row';
import { Icon } from '@/components/icon';
import { MoreLink } from '@/components/more-link';
import { OfflineDataNotice } from '@/components/offline-data-notice';
import { PrimaryButton } from '@/components/primary-button';
import { SectionCard } from '@/components/section-card';
import { Text } from '@/components/text';
import { useActiveJourney } from '@/hooks/use-active-journey';
import { arrivalWithoutLiveEvidence, useOnlineStatus } from '@/hooks/use-connectivity';
import { useFavoriteLines } from '@/hooks/use-favorite-lines';
import { useFavoriteStops } from '@/hooks/use-favorite-stops';
import { useSavedJourneys } from '@/hooks/use-saved-journeys';
import { useNearby } from '@/hooks/use-transit-data';
import { usePassengerLocation } from '@/location/passenger-location';
import { resultsParams } from '@/navigation/results-link';
import { cancelSavedJourneyReminders } from '@/notifications/saved-journey-reminders';
import { formatWeekdays, nextIsraeliOccurrence } from '@/saved/journey-schedule';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';
import { formatClock, formatDistance } from '@/utils/format';

/** Saved-journey cards grow with Dynamic Type, but stay narrow enough to stay a rail. */
const MAXIMUM_CARD_SCALE = 1.5;

export function HomeScreen() {
  const params = useLocalSearchParams<{ savedJourneyRef?: string }>();
  const handledSavedJourneyRef = useRef<string | undefined>(undefined);
  const savedJourneyRail = useRef<ScrollView>(null);
  const { fontScale } = useWindowDimensions();
  const passengerLocation = usePassengerLocation();
  const activeJourney = useActiveJourney();
  const nearby = useNearby(passengerLocation.coordinate);
  const { favorites } = useFavoriteStops();
  const favoriteLines = useFavoriteLines();
  const savedJourneys = useSavedJourneys();
  const online = useOnlineStatus();
  const nearestPoint = nearby.data?.[0];
  const firstArrival = nearestPoint?.arrivals[0];

  useEffect(() => {
    const reference = params.savedJourneyRef;
    if (!reference || handledSavedJourneyRef.current === reference) return;
    handledSavedJourneyRef.current = reference;
    const journey = savedJourneys.journeys.find(
      (candidate) => candidate.notificationReference === reference,
    );
    const target = journey && savedJourneyParams(journey);
    if (!target) return;
    router.replace({ pathname: '/results', params: target });
  }, [params.savedJourneyRef, savedJourneys.journeys]);

  function openSavedJourney(journey: SavedJourney) {
    const target = savedJourneyParams(journey);
    if (!target) return;
    router.push({ pathname: '/results', params: target });
  }

  async function removeSavedJourney(journey: SavedJourney) {
    await cancelSavedJourneyReminders(journey.reminderNotificationIds);
    savedJourneys.remove(journey.id);
  }

  return (
    <ScrollView
      contentInsetAdjustmentBehavior="automatic"
      contentContainerStyle={{ padding: 18, paddingTop: Platform.OS === 'web' ? 82 : 18, paddingBottom: 40, gap: 18 }}>
      <Text selectable style={{ color: colors.primary, fontSize: 13, fontFamily: fonts.medium, letterSpacing: 0.2, textAlign: 'right' }}>
        התחבורה הציבורית, עם הוכחות
      </Text>

      <Link href="/plan" asChild>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="תכנון מסלול חדש"
          style={({ pressed }) => ({
            flexDirection: 'row-reverse',
            alignItems: 'center',
            gap: 12,
            minHeight: 62,
            paddingHorizontal: 18,
            backgroundColor: colors.surface,
            borderRadius: 20,
            borderCurve: 'continuous',
            boxShadow: '0 3px 18px rgba(31, 45, 37, 0.07)',
            opacity: pressed ? 0.84 : 1,
          })}
        >
          <Icon name="search" size={20} color={colors.primary} />
          <Text style={{ flex: 1, color: colors.secondaryLabel, fontSize: 17, fontFamily: fonts.regular, textAlign: 'right' }}>
            לאן נוסעים?
          </Text>
          <Icon name="forward" size={18} color={colors.primary} />
        </Pressable>
      </Link>

      <Link href="/service-alerts" asChild>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="פתיחת שיבושים ועדכונים רשמיים"
          style={({ pressed }) => ({
            flexDirection: 'row-reverse',
            alignItems: 'center',
            gap: 10,
            minHeight: 48,
            paddingHorizontal: 16,
            backgroundColor: colors.blueSoft,
            borderRadius: 16,
            borderCurve: 'continuous',
            opacity: pressed ? 0.82 : 1,
          })}
        >
          <Icon name="alerts" size={18} color={colors.blue} />
          <Text style={{ flex: 1, color: colors.blue, fontSize: 14, fontFamily: fonts.bold, textAlign: 'right' }}>
            שיבושים ועדכונים רשמיים
          </Text>
          <Icon name="forward" size={16} color={colors.blue} />
        </Pressable>
      </Link>

      <OfflineDataNotice online={online} updatedAt={nearby.dataUpdatedAt || undefined} />

      {activeJourney.snapshot ? (
        <SectionCard title="המשך הנסיעה" eyebrow="נשמרה רק במכשיר">
          <Text selectable style={{ color: colors.label, fontSize: 17, fontFamily: fonts.black, textAlign: 'right' }}>
            {activeJourney.snapshot.originLabel} ← {activeJourney.snapshot.destinationLabel}
          </Text>
          <Text selectable style={{ color: colors.primary, fontFamily: fonts.bold, textAlign: 'right' }}>
            שלב {Math.min(activeJourney.currentStep + 1, activeJourney.snapshot.itinerary.legs.length)} מתוך {activeJourney.snapshot.itinerary.legs.length}
            {activeJourney.updatedAt ? ` · נשמרה ב־${formatClock(activeJourney.updatedAt)}` : ''}
          </Text>
          <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 19, textAlign: 'right' }}>
            המסלול השמור אינו כולל מיקום מדויק או מידע חי. כדי לבדוק עדכונים או לחשב מחדש, צריך לבחור שוב יעד עם חיבור לרשת.
          </Text>
          <PrimaryButton secondary onPress={() => router.push('/active-trip')}>
            המשך מהמקום שבו עצרתי
          </PrimaryButton>
        </SectionCard>
      ) : null}

      {savedJourneys.journeys.length ? (
        <View style={{ gap: 10 }}>
          <Text selectable style={{ color: colors.label, fontSize: 17, fontFamily: fonts.black, textAlign: 'right' }}>
            נסיעות קבועות
          </Text>
          <ScrollView
            ref={savedJourneyRail}
            horizontal
            showsHorizontalScrollIndicator={false}
            // The rail lays out right-to-left, so the newest journey lives at the far end.
            onContentSizeChange={() => savedJourneyRail.current?.scrollToEnd({ animated: false })}
            contentContainerStyle={{ flexDirection: 'row-reverse', gap: 10, paddingVertical: 3 }}>
            {savedJourneys.journeys.map((journey) => {
              const departure = nextIsraeliOccurrence(journey.weekdays, journey.departureTime);
              return (
                <View
                  key={journey.id}
                  style={{
                    width: 208 * Math.min(fontScale || 1, MAXIMUM_CARD_SCALE),
                    gap: 7,
                    padding: 15,
                    backgroundColor: colors.surface,
                    borderRadius: 18,
                    borderCurve: 'continuous',
                    boxShadow: '0 3px 18px rgba(31, 45, 37, 0.07)',
                  }}
                >
                  <View style={{ flexDirection: 'row-reverse', alignItems: 'flex-start', gap: 8 }}>
                    <Text selectable numberOfLines={2} style={{ flex: 1, color: colors.label, fontFamily: fonts.black, textAlign: 'right' }}>
                      {journey.title}
                    </Text>
                    <Pressable
                      accessibilityRole="button"
                      accessibilityLabel={`מחיקת הנסיעה ${journey.title}`}
                      hitSlop={10}
                      onPress={() => void removeSavedJourney(journey)}
                    >
                      <Icon name="remove" size={15} color={colors.muted} />
                    </Pressable>
                  </View>
                  <Pressable
                    accessibilityRole="button"
                    accessibilityLabel={`פתיחת ${journey.title} אל ${journey.destination.label}`}
                    onPress={() => openSavedJourney(journey)}
                    style={({ pressed }) => ({ gap: 5, opacity: pressed ? 0.72 : 1 })}
                  >
                    <Text selectable numberOfLines={1} style={{ color: colors.secondaryLabel, fontSize: 13, fontFamily: fonts.regular, textAlign: 'right' }}>
                      {journey.destination.label}
                    </Text>
                    <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 6 }}>
                      <Icon name="clock" size={13} color={colors.primary} />
                      <Text style={{ flex: 1, color: colors.primary, fontSize: 13, fontFamily: fonts.bold, textAlign: 'right' }}>
                        {departure
                          ? `${journey.arriveBy ? 'הגעה עד' : 'יציאה'} ${formatClock(departure.toISOString())}`
                          : formatWeekdays(journey.weekdays)}
                      </Text>
                      <Icon name="forward" size={14} color={colors.primary} />
                    </View>
                  </Pressable>
                </View>
              );
            })}
          </ScrollView>
        </View>
      ) : null}

      {firstArrival && nearestPoint ? (
        <SectionCard title="היציאה הקרובה אליך" eyebrow={`${nearestPoint.name} · ${formatDistance(nearestPoint.distanceMeters)}`}>
          <ArrivalRow arrival={arrivalWithoutLiveEvidence(firstArrival, online)} />
          <Link href="/(tabs)/(nearby)" asChild>
            <Pressable accessibilityRole="button"><MoreLink>כל התחנות בסביבה</MoreLink></Pressable>
          </Link>
        </SectionCard>
      ) : !passengerLocation.coordinate ? (
        <SectionCard title="מה יוצא עכשיו לידך?" eyebrow="המיקום אינו נשמר כהיסטוריה">
          <PrimaryButton
            secondary
            disabled={passengerLocation.locating}
            onPress={() => void passengerLocation.locate()}
          >
            {passengerLocation.locating ? 'מאתרים את המיקום…' : 'הצגת התחנות שלידי'}
          </PrimaryButton>
          {passengerLocation.message ? (
            <Text accessibilityRole="alert" selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right' }}>
              {passengerLocation.message}
            </Text>
          ) : null}
        </SectionCard>
      ) : null}

      {favorites.length ? (
        <SectionCard title="תחנות שמורות" eyebrow="נשמרות רק במכשיר שלך">
          {favorites.slice(0, 4).map((favorite, index) => (
            <View key={favorite.id} style={{ gap: 4 }}>
              {index ? <View style={{ height: 1, backgroundColor: colors.separator }} /> : null}
              <Pressable
                accessibilityRole="button"
                accessibilityLabel={`פתיחת ${favorite.name} והיציאות הקרובות`}
                onPress={() => router.push({ pathname: '/stop/[pointId]', params: { pointId: favorite.id } })}
                style={{ gap: 4, paddingVertical: 5 }}
              >
                <Text selectable style={{ color: colors.label, fontFamily: fonts.bold, textAlign: 'right' }}>
                  {favorite.name}
                </Text>
                {favorite.secondaryName ? (
                  <Text selectable style={{ color: colors.secondaryLabel, fontSize: 13, fontFamily: fonts.regular, textAlign: 'right' }}>
                    {favorite.secondaryName}
                  </Text>
                ) : null}
                <MoreLink size={12}>כל היציאות הקרובות</MoreLink>
              </Pressable>
            </View>
          ))}
        </SectionCard>
      ) : null}

      {favoriteLines.lines.length ? (
        <SectionCard title="קווים שמורים" eyebrow="גישה מהירה למדדי האמינות">
          <View style={{ flexDirection: 'row-reverse', flexWrap: 'wrap', gap: 9 }}>
            {favoriteLines.lines.map((line) => (
              <Pressable
                key={line.id}
                accessibilityRole="button"
                onPress={() => router.push({ pathname: '/(tabs)/(reliability)', params: { routeId: line.id } })}
                style={{ backgroundColor: colors.primarySoft, borderRadius: 16, paddingHorizontal: 14, paddingVertical: 10, gap: 2 }}
              >
                <Text style={{ color: colors.primary, fontFamily: fonts.black, textAlign: 'right' }}>קו {line.label}</Text>
                <Text style={{ color: colors.secondaryLabel, fontSize: 11, textAlign: 'right' }}>{line.operator}</Text>
              </Pressable>
            ))}
          </View>
        </SectionCard>
      ) : null}

      <Link href="/settings" asChild>
        <Pressable accessibilityRole="button" style={{ paddingVertical: 6, gap: 6 }}>
          <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 19, fontFamily: fonts.regular, textAlign: 'right' }}>
            זמן ירוק אינו הבטחה. בכל שורה נראה אם הרכב זוהה, מתי התקבל האות האחרון ומה נוסעים אחרים ראו.
          </Text>
          <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 6 }}>
            <Icon name="settings" size={13} color={colors.primary} />
            <Text style={{ color: colors.primary, fontSize: 12, fontFamily: fonts.bold }}>הגדרות ואמון · איך אנחנו קובעים אמינות?</Text>
          </View>
        </Pressable>
      </Link>
    </ScrollView>
  );
}

function savedJourneyParams(journey: SavedJourney) {
  const departure = nextIsraeliOccurrence(journey.weekdays, journey.departureTime);
  if (!departure) return undefined;
  return resultsParams({
    origin: journey.origin,
    destination: journey.destination,
    departureAt: departure.toISOString(),
    arriveBy: journey.arriveBy,
    accessible: journey.accessible,
    preference: journey.preference,
  });
}
