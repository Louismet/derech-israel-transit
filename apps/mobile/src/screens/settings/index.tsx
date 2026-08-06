import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { ScrollView, Switch, Text, View } from 'react-native';

import { PrimaryButton } from '@/components/primary-button';
import { SectionCard } from '@/components/section-card';
import { useStorage } from '@/hooks/use-storage';
import { clearTransitCache, TRANSIT_CACHE_MAX_AGE_HOURS } from '@/offline/transit-cache';
import { colors } from '@/theme/colors';

function SettingRow({ label, helper, value, setValue }: { label: string; helper: string; value: boolean; setValue: (value: boolean) => void }) {
  return (
    <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 14, paddingVertical: 8 }}>
      <View style={{ flex: 1, gap: 4 }}>
        <Text selectable style={{ color: colors.label, fontSize: 16, fontWeight: '800', textAlign: 'right' }}>{label}</Text>
        <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 17, textAlign: 'right' }}>{helper}</Text>
      </View>
      <Switch value={value} onValueChange={setValue} trackColor={{ true: colors.primary }} />
    </View>
  );
}

export function SettingsScreen() {
  const queryClient = useQueryClient();
  const [savedWarnings, setSavedWarnings] = useStorage('settings.savedWarnings', true);
  const [accessibility, setAccessibility] = useStorage('settings.accessibility', false);
  const [anonymousAnalytics, setAnonymousAnalytics] = useStorage('settings.analytics', false);
  const [cacheMessage, setCacheMessage] = useState<string>();

  async function clearOfflineData() {
    await clearTransitCache(queryClient);
    setCacheMessage('המידע השמור נמחק מהמכשיר');
  }

  return (
    <ScrollView contentInsetAdjustmentBehavior="automatic" contentContainerStyle={{ padding: 18, paddingBottom: 40, gap: 16 }}>
      <SectionCard title="העדפות נסיעה">
        <SettingRow label="אזהרות לנסיעות שמורות" helper="התראה רק כשהראיות חזקות והקו עבר בדיקת איכות" value={savedWarnings} setValue={setSavedWarnings} />
        <View style={{ height: 1, backgroundColor: colors.separator }} />
        <SettingRow label="מסלולים נגישים" helper="נעדיף מעברים ורציפים המסומנים כנגישים" value={accessibility} setValue={setAccessibility} />
        <View style={{ height: 1, backgroundColor: colors.separator }} />
        <SettingRow label="מדדי שימוש אנונימיים" helper="כבוי כברירת מחדל; לעולם לא כולל מסלול מיקום" value={anonymousAnalytics} setValue={setAnonymousAnalytics} />
      </SectionCard>

      <SectionCard title="איך דרך מחליטה מה אמין?" eyebrow="כללים שאי אפשר לעקוף">
        {[
          ['חי', 'רק כאשר התקבל אות רשמי טרי שמקושר לנסיעה.'],
          ['אומת', 'נוסעים עצמאיים ליד התחנה אישרו את האירוע.'],
          ['כנראה לא מגיע', 'דורש מקור בריא, חלון זמן נכון וכמה ראיות שאינן סותרות.'],
          ['אין מידע', 'תקלה במקור מוצגת כתקלה — לא כביטול.'],
        ].map(([title, body]) => (
          <View key={title} style={{ gap: 3 }}>
            <Text selectable style={{ color: colors.label, fontWeight: '800', textAlign: 'right' }}>{title}</Text>
            <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 20, textAlign: 'right' }}>{body}</Text>
          </View>
        ))}
      </SectionCard>

      <SectionCard title="פרטיות">
        <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 22, textAlign: 'right' }}>
          מיקום מדויק משמש באופן רגעי לתכנון מסלול ולאימות קרבה לתחנה. השרת מקבל בדיווח רק טווח מרחק, רמת דיוק, תחנה ושעה. אין יומן תנועה אישי.
        </Text>
        <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 22, textAlign: 'right' }}>
          מסלולים ותחנות אחרונים יכולים להישמר רק במכשיר עד {TRANSIT_CACHE_MAX_AGE_HOURS} שעות כדי לעבוד בזמן ניתוק. הם אינם נשלחים לחשבון או לשרת אחר.
        </Text>
        <PrimaryButton secondary onPress={() => void clearOfflineData()}>מחיקת מידע תחבורתי שמור</PrimaryButton>
        {cacheMessage ? (
          <Text accessibilityRole="alert" selectable style={{ color: colors.primary, fontWeight: '800', textAlign: 'right' }}>
            {cacheMessage}
          </Text>
        ) : null}
      </SectionCard>

      <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'center' }}>דרך 0.1 · סביבת בטא עם נתוני הדגמה</Text>
    </ScrollView>
  );
}
