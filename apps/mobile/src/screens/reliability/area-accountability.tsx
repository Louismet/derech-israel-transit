import type { IssuePatternSummary } from '@derech/contracts';
import { useMemo } from 'react';
import { Pressable, View } from 'react-native';

import { SectionCard } from '@/components/section-card';
import { Text } from '@/components/text';
import { TransitMap } from '@/components/transit-map';
import type { TransitMapMarker } from '@/components/transit-map.types';
import { reportCopy } from '@/content/he';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

import { describeAreaIssue } from './view-model';

interface AreaAccountabilityProps {
  summary?: IssuePatternSummary;
  loading: boolean;
  failed: boolean;
  fixtureMode: boolean;
  retry: () => void;
}

export function AreaAccountability({
  summary,
  loading,
  failed,
  fixtureMode,
  retry,
}: AreaAccountabilityProps) {
  const areas = useMemo(() => summary?.areas ?? [], [summary?.areas]);
  const eligibleCount = areas.filter((area) => area.measurementStatus === 'eligible').length;
  const markers = useMemo<TransitMapMarker[]>(() => areas.slice(0, 12).map((area) => {
    const presentation = describeAreaIssue(area);
    return {
      id: area.id,
      coordinate: { latitude: area.latitude, longitude: area.longitude },
      title: `${reportCopy[area.reportType].label} · ${presentation.locationLabel}`,
      description: presentation.scopeLabel,
      color: area.measurementStatus === 'eligible' ? colors.primary : colors.amber,
    };
  }), [areas]);

  return (
    <SectionCard
      title="מפת בעיות חוזרות בארץ"
      eyebrow={fixtureMode ? 'תרחיש הדגמה אזורי' : summary?.periodLabel ?? 'אחריות ציבורית לפי אזור'}
    >
      {loading && !summary ? (
        <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right' }}>בונים תמונה אזורית…</Text>
      ) : null}
      {failed && !summary ? (
        <View style={{ gap: 8 }}>
          <Text selectable style={{ color: colors.red, fontFamily: fonts.bold, textAlign: 'right' }}>
            לא ניתן לטעון כרגע את הדפוסים האזוריים.
          </Text>
          <Pressable accessibilityRole="button" onPress={retry}>
            <Text style={{ color: colors.primary, fontFamily: fonts.black, textAlign: 'right' }}>ניסיון נוסף</Text>
          </Pressable>
        </View>
      ) : null}
      {!loading && !failed && summary && !areas.length ? (
        <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 20, textAlign: 'right' }}>
          עדיין אין מספיק אירועים עצמאיים כדי להציג דפוס אזורי. היעדר דפוס אינו אומר שאין בעיה.
        </Text>
      ) : null}
      {areas.length ? (
        <>
          <TransitMap
            markers={markers}
            height={225}
            accessibilityLabel="מפת Google של דפוסי שירות אזוריים מצטברים"
            overlayTitle={eligibleCount
              ? `${eligibleCount} ${eligibleCount === 1 ? 'דפוס אזורי עבר' : 'דפוסים אזוריים עברו'} את סף האימות`
              : 'הדפוסים האזוריים עדיין בלמידה'}
            overlayDetail="סמן מייצג תא תחנות ציבורי מעוגל — לא מיקום של נוסע"
          />
          {areas.slice(0, 6).map((area, index) => {
            const presentation = describeAreaIssue(area);
            const eligible = area.measurementStatus === 'eligible';
            return (
              <View
                key={area.id}
                style={{
                  borderTopWidth: index ? 1 : 0,
                  borderTopColor: colors.separator,
                  paddingTop: index ? 12 : 0,
                  gap: 5,
                }}
              >
                <View style={{ flexDirection: 'row-reverse', justifyContent: 'space-between', gap: 12 }}>
                  <Text selectable style={{ color: colors.label, fontFamily: fonts.black, textAlign: 'right', flex: 1 }}>
                    {reportCopy[area.reportType].label}
                  </Text>
                  <Text selectable style={{ color: eligible ? colors.primary : colors.amber, fontSize: 12, fontFamily: fonts.black }}>
                    {presentation.statusLabel}
                  </Text>
                </View>
                <Text selectable style={{ color: colors.label, textAlign: 'right', lineHeight: 20 }}>
                  {presentation.locationLabel}
                </Text>
                <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right', lineHeight: 18 }}>
                  {presentation.scopeLabel}
                </Text>
                {presentation.networkLabel ? (
                  <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right', lineHeight: 18 }}>
                    {presentation.networkLabel}
                  </Text>
                ) : null}
              </View>
            );
          })}
          <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
            דפוס אזורי מאומת דורש לפחות חמישה אירועים נפרדים עם אישורים עצמאיים. המפה משתמשת רק בתחנות, קווים ומפעילים ציבוריים; מיקום מדווחים אינו נשמר ואינו מוצג.
          </Text>
        </>
      ) : null}
    </SectionCard>
  );
}
