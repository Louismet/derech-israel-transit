import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { ScrollView, Switch, View } from 'react-native';

import {
  type RuntimeDataEnvironment,
  useRuntimeDataEnvironment,
} from '@/api/data-environment';
import { PrimaryButton } from '@/components/primary-button';
import { SectionCard } from '@/components/section-card';
import { Text } from '@/components/text';
import { contributorImpactCopy } from '@/contribution/contributor-impact';
import { useFavoriteLines } from '@/hooks/use-favorite-lines';
import { useFavoriteStops } from '@/hooks/use-favorite-stops';
import { useSavedJourneys } from '@/hooks/use-saved-journeys';
import { useSavedPlaces } from '@/hooks/use-saved-places';
import { useStorage } from '@/hooks/use-storage';
import { useContributorReputation } from '@/hooks/use-transit-data';
import { cancelSavedJourneyReminders } from '@/notifications/saved-journey-reminders';
import { clearTransitCache, TRANSIT_CACHE_MAX_AGE_HOURS } from '@/offline/transit-cache';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

function SettingRow({ label, helper, value, setValue }: { label: string; helper: string; value: boolean; setValue: (value: boolean) => void }) {
  return (
    <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 14, paddingVertical: 8 }}>
      <View style={{ flex: 1, gap: 4 }}>
        <Text selectable style={{ color: colors.label, fontSize: 16, fontFamily: fonts.bold, textAlign: 'right' }}>{label}</Text>
        <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 17, textAlign: 'right' }}>{helper}</Text>
      </View>
      <Switch
        accessibilityLabel={label}
        accessibilityHint={helper}
        value={value}
        onValueChange={setValue}
        trackColor={{ true: colors.primary }}
      />
    </View>
  );
}

export function SettingsScreen() {
  const dataEnvironment = useRuntimeDataEnvironment();
  const queryClient = useQueryClient();
  const [savedWarnings, setSavedWarnings] = useStorage('settings.savedWarnings', true);
  const [accessibility, setAccessibility] = useStorage('settings.accessibility', false);
  const [voiceGuidance, setVoiceGuidance] = useStorage('settings.voiceGuidance', false);
  const [anonymousAnalytics, setAnonymousAnalytics] = useStorage('settings.analytics', false);
  const [cacheMessage, setCacheMessage] = useState<string>();
  const [savedDataMessage, setSavedDataMessage] = useState<string>();
  const savedJourneys = useSavedJourneys();
  const savedPlaces = useSavedPlaces();
  const favoriteStops = useFavoriteStops();
  const favoriteLines = useFavoriteLines();
  const reputation = useContributorReputation();
  const contributionImpact = reputation.data
    ? contributorImpactCopy(reputation.data)
    : undefined;

  async function clearOfflineData() {
    await clearTransitCache(queryClient);
    setCacheMessage('המידע השמור נמחק מהמכשיר');
  }

  async function clearSavedJourneys() {
    await Promise.all(savedJourneys.journeys.map((journey) =>
      cancelSavedJourneyReminders(journey.reminderNotificationIds)));
    savedJourneys.clear();
    setSavedDataMessage('הנסיעות הקבועות והתזכורות שלהן נמחקו');
  }

  return (
    <ScrollView contentInsetAdjustmentBehavior="automatic" contentContainerStyle={{ padding: 18, paddingBottom: 40, gap: 16 }}>
      <SectionCard title="העדפות נסיעה">
        <SettingRow label="אזהרות לנסיעות שמורות" helper="התראה רק כשהראיות חזקות והקו עבר בדיקת איכות" value={savedWarnings} setValue={setSavedWarnings} />
        <View style={{ height: 1, backgroundColor: colors.separator }} />
        <SettingRow label="מסלולים נגישים" helper="נעדיף מעברים ורציפים המסומנים כנגישים" value={accessibility} setValue={setAccessibility} />
        <View style={{ height: 1, backgroundColor: colors.separator }} />
        <SettingRow label="הנחיות קוליות בעברית" helper="הקראה בחזית בלבד בזמן מסע פעיל; ללא מיקרופון או מיקום ברקע" value={voiceGuidance} setValue={setVoiceGuidance} />
        <View style={{ height: 1, backgroundColor: colors.separator }} />
        <SettingRow label="מדדי שימוש אנונימיים" helper="כבוי כברירת מחדל; לעולם לא כולל מסלול מיקום" value={anonymousAnalytics} setValue={setAnonymousAnalytics} />
      </SectionCard>

      <SectionCard title="התרומה שלי" eyebrow="לא נקודות ולא תחרות">
        {reputation.data && contributionImpact ? (
          <>
            <Text selectable style={{ color: colors.label, fontSize: 18, fontFamily: fonts.black, textAlign: 'right' }}>
              {reputation.data.statusLabel}
            </Text>
            {contributionImpact.activeText ? (
              <View
                accessibilityLiveRegion="polite"
                style={{ backgroundColor: colors.primarySoft, borderRadius: 14, padding: 11 }}
              >
                <Text selectable style={{ color: colors.primary, fontFamily: fonts.bold, textAlign: 'right' }}>
                  {contributionImpact.activeText}
                </Text>
              </View>
            ) : null}
            <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 20, textAlign: 'right' }}>
              {contributionImpact.verifiedText}
            </Text>
            <Text selectable style={{ color: colors.label, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
              {contributionImpact.eligibilityText}
            </Text>
            <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
              {reputation.data.measurementNote}
            </Text>
          </>
        ) : reputation.error ? (
          <>
            <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right' }}>
              היסטוריית התרומות עדיין אינה זמינה בשרת הזה.
            </Text>
            <PrimaryButton secondary onPress={() => void reputation.refetch()}>
              ניסיון נוסף
            </PrimaryButton>
          </>
        ) : (
          <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right' }}>בודקים את סיכום התרומה…</Text>
        )}
      </SectionCard>

      <SectionCard title="מידע אישי במכשיר" eyebrow="אינו מסונכרן לחשבון">
        <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 20, textAlign: 'right' }}>
          {savedJourneys.journeys.length} {savedJourneys.journeys.length === 1 ? 'נסיעה קבועה' : 'נסיעות קבועות'} ·{' '}
          {savedPlaces.places.length} {savedPlaces.places.length === 1 ? 'מקום' : 'מקומות'} ·{' '}
          {favoriteStops.favorites.length} {favoriteStops.favorites.length === 1 ? 'תחנה' : 'תחנות'} ·{' '}
          {favoriteLines.lines.length} {favoriteLines.lines.length === 1 ? 'קו' : 'קווים'}
        </Text>
        {savedJourneys.journeys.length ? (
          <PrimaryButton secondary onPress={() => void clearSavedJourneys()}>מחיקת כל הנסיעות והתזכורות</PrimaryButton>
        ) : null}
        {savedPlaces.places.length ? (
          <PrimaryButton secondary onPress={savedPlaces.clear}>מחיקת כל המקומות השמורים</PrimaryButton>
        ) : null}
        {favoriteStops.favorites.length ? (
          <PrimaryButton secondary onPress={favoriteStops.clear}>מחיקת כל התחנות השמורות</PrimaryButton>
        ) : null}
        {favoriteLines.lines.length ? (
          <PrimaryButton secondary onPress={favoriteLines.clear}>מחיקת כל הקווים השמורים</PrimaryButton>
        ) : null}
        {savedDataMessage ? (
          <Text accessibilityRole="alert" selectable style={{ color: colors.primary, fontFamily: fonts.bold, textAlign: 'right' }}>
            {savedDataMessage}
          </Text>
        ) : null}
      </SectionCard>

      <SectionCard title="איך דרך מחליטה מה אמין?" eyebrow="כללים שאי אפשר לעקוף">
        {[
          ['חי', 'רק כאשר התקבל אות רשמי טרי שמקושר לנסיעה.'],
          ['אומת', 'נוסעים עצמאיים ליד התחנה אישרו את האירוע.'],
          ['כנראה לא מגיע', 'דורש מקור בריא, חלון זמן נכון וכמה ראיות שאינן סותרות.'],
          ['אין מידע', 'תקלה במקור מוצגת כתקלה — לא כביטול.'],
        ].map(([title, body]) => (
          <View key={title} style={{ gap: 3 }}>
            <Text selectable style={{ color: colors.label, fontFamily: fonts.bold, textAlign: 'right' }}>{title}</Text>
            <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 20, textAlign: 'right' }}>{body}</Text>
          </View>
        ))}
      </SectionCard>

      <SectionCard title="פרטיות">
        <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 22, textAlign: 'right' }}>
          מיקום מדויק משמש באופן רגעי לתכנון מסלול ולאימות קרבה לתחנה. השרת מקבל בדיווח רק טווח מרחק, רמת דיוק, תחנה ושעה. אין יומן תנועה אישי.
        </Text>
        <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 22, textAlign: 'right' }}>
          לוחות זמנים, תחנות ומדדי אמינות ציבוריים יכולים להישמר רק במכשיר עד {TRANSIT_CACHE_MAX_AGE_HOURS} שעות כדי לעבוד בזמן ניתוק. חיפוש מקום, תחנות לידך ובקשות מסלול אינם נשמרים במטמון הזה.
        </Text>
        <PrimaryButton secondary onPress={() => void clearOfflineData()}>מחיקת מידע תחבורתי שמור</PrimaryButton>
        {cacheMessage ? (
          <Text accessibilityRole="alert" selectable style={{ color: colors.primary, fontFamily: fonts.bold, textAlign: 'right' }}>
            {cacheMessage}
          </Text>
        ) : null}
      </SectionCard>

      <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'center' }}>
        דרך 0.1 · {dataEnvironmentLabel(dataEnvironment)}
      </Text>
    </ScrollView>
  );
}

function dataEnvironmentLabel(environment: RuntimeDataEnvironment) {
  if (environment === 'official') return 'מקור רשמי מאומת בשרת הבטא';
  if (environment === 'server_demo') return 'שרת הדגמה — לא מידע רשמי';
  if (environment === 'server_unknown') return 'מקור השרת טרם אומת';
  return 'מצב הדגמה מקומי';
}
