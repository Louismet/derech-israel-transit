import { Link, router } from 'expo-router';
import { useState } from 'react';
import { Platform, Pressable, ScrollView, Text, TextInput, View } from 'react-native';

import { ArrivalRow } from '@/components/arrival-row';
import { OfflineDataNotice } from '@/components/offline-data-notice';
import { PrimaryButton } from '@/components/primary-button';
import { SectionCard } from '@/components/section-card';
import { arrivalWithoutLiveEvidence, useOnlineStatus } from '@/hooks/use-connectivity';
import { useNearby } from '@/hooks/use-transit-data';
import { useFavoriteStops } from '@/hooks/use-favorite-stops';
import { colors } from '@/theme/colors';

export function HomeScreen() {
  const [origin, setOrigin] = useState('המיקום שלי');
  const [destination, setDestination] = useState('יפו העתיקה');
  const nearby = useNearby();
  const { favorites } = useFavoriteStops();
  const online = useOnlineStatus();
  const firstArrival = nearby.data?.[0]?.arrivals[0];

  return (
    <ScrollView
      contentInsetAdjustmentBehavior="automatic"
      keyboardShouldPersistTaps="handled"
      contentContainerStyle={{ padding: 18, paddingTop: Platform.OS === 'web' ? 82 : 18, paddingBottom: 40, gap: 18 }}>
      <View style={{ gap: 6 }}>
        <Text selectable style={{ color: colors.primary, fontSize: 13, fontWeight: '900', textAlign: 'right' }}>
          התחבורה הציבורית, עם הוכחות
        </Text>
        <Text selectable style={{ color: colors.label, fontSize: 29, lineHeight: 35, fontWeight: '900', textAlign: 'right' }}>
          לא רק מתי אמור להגיע.{`\n`}מה באמת קורה בדרך.
        </Text>
      </View>

      <OfflineDataNotice online={online} updatedAt={nearby.dataUpdatedAt || undefined} />

      <SectionCard>
        <View style={{ gap: 10 }}>
          <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 11 }}>
            <View style={{ width: 11, height: 11, borderRadius: 99, backgroundColor: colors.primary }} />
            <TextInput
              accessibilityLabel="נקודת מוצא"
              value={origin}
              onChangeText={setOrigin}
              placeholder="מאיפה יוצאים?"
              placeholderTextColor={colors.secondaryLabel}
              style={{ flex: 1, minHeight: 48, color: colors.label, fontSize: 16, textAlign: 'right', writingDirection: 'rtl' }}
            />
          </View>
          <View style={{ height: 1, backgroundColor: colors.separator }} />
          <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 11 }}>
            <View style={{ width: 11, height: 11, borderRadius: 3, backgroundColor: colors.red }} />
            <TextInput
              accessibilityLabel="יעד"
              value={destination}
              onChangeText={setDestination}
              placeholder="לאן נוסעים?"
              placeholderTextColor={colors.secondaryLabel}
              returnKeyType="search"
              onSubmitEditing={() => router.push('/results')}
              style={{ flex: 1, minHeight: 48, color: colors.label, fontSize: 16, textAlign: 'right', writingDirection: 'rtl' }}
            />
          </View>
        </View>
        <PrimaryButton onPress={() => router.push('/results')}>מצאו מסלול אמין</PrimaryButton>
        <View style={{ flexDirection: 'row-reverse', gap: 8, flexWrap: 'wrap' }}>
          {['הכי מהיר', 'פחות החלפות', 'פחות הליכה', 'נגיש'].map((label) => (
            <View key={label} style={{ backgroundColor: colors.primarySoft, borderRadius: 999, paddingHorizontal: 11, paddingVertical: 7 }}>
              <Text style={{ color: colors.primary, fontSize: 12, fontWeight: '700' }}>{label}</Text>
            </View>
          ))}
        </View>
      </SectionCard>

      <View accessibilityLabel="מפת תצוגה מקדימה" style={{
        height: 165,
        borderRadius: 24,
        borderCurve: 'continuous',
        backgroundColor: '#DDE5DC',
        overflow: 'hidden',
        position: 'relative',
      }}>
        <View style={{ position: 'absolute', top: 18, left: -20, width: 260, height: 14, backgroundColor: '#F6F2E8', transform: [{ rotate: '-18deg' }] }} />
        <View style={{ position: 'absolute', bottom: 35, right: -30, width: 300, height: 12, backgroundColor: '#F6F2E8', transform: [{ rotate: '25deg' }] }} />
        <View style={{ position: 'absolute', top: 12, right: 70, width: 8, height: 190, backgroundColor: '#D35B50', transform: [{ rotate: '38deg' }] }} />
        <View style={{ position: 'absolute', top: 55, right: 92, width: 18, height: 18, borderRadius: 99, backgroundColor: colors.white, borderWidth: 5, borderColor: colors.red }} />
        <View style={{ position: 'absolute', bottom: 26, left: 58, width: 18, height: 18, borderRadius: 99, backgroundColor: colors.white, borderWidth: 5, borderColor: colors.primary }} />
        <View style={{ position: 'absolute', bottom: 15, right: 15, backgroundColor: 'rgba(255,255,255,0.91)', borderRadius: 15, padding: 11 }}>
          <Text selectable style={{ color: colors.ink, fontWeight: '800', textAlign: 'right' }}>28 דק׳ · אמינות 91%</Text>
        </View>
      </View>

      {firstArrival ? (
        <SectionCard title="היציאה הקרובה אליך" eyebrow="180 מטר ממך">
          <ArrivalRow arrival={arrivalWithoutLiveEvidence(firstArrival, online)} />
          <Link href="/(tabs)/(nearby)" asChild>
            <Pressable><Text style={{ color: colors.primary, fontWeight: '800', textAlign: 'right' }}>כל התחנות בסביבה ←</Text></Pressable>
          </Link>
        </SectionCard>
      ) : null}

      {favorites.length ? (
        <SectionCard title="תחנות שמורות" eyebrow="נשמרות רק במכשיר שלך">
          {favorites.slice(0, 4).map((favorite, index) => (
            <View key={favorite.id} style={{ gap: 4 }}>
              {index ? <View style={{ height: 1, backgroundColor: colors.separator }} /> : null}
              <Text selectable style={{ color: colors.label, fontWeight: '800', textAlign: 'right' }}>
                {favorite.name}
              </Text>
              {favorite.secondaryName ? (
                <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right' }}>
                  {favorite.secondaryName}
                </Text>
              ) : null}
            </View>
          ))}
          <Link href="/(tabs)/(nearby)" asChild>
            <Pressable>
              <Text style={{ color: colors.primary, fontWeight: '800', textAlign: 'right' }}>
                פתיחת התחנות בסביבה
              </Text>
            </Pressable>
          </Link>
        </SectionCard>
      ) : null}

      <SectionCard eyebrow="שקיפות מובנית">
        <Text selectable style={{ color: colors.label, fontSize: 16, lineHeight: 24, textAlign: 'right' }}>
          זמן ירוק אינו הבטחה. בכל שורה נראה אם הרכב זוהה, מתי התקבל האות האחרון ומה נוסעים אחרים ראו.
        </Text>
        <Link href="/settings" asChild>
          <Pressable><Text style={{ color: colors.primary, fontWeight: '800', textAlign: 'right' }}>איך אנחנו קובעים אמינות?</Text></Pressable>
        </Link>
      </SectionCard>
    </ScrollView>
  );
}
