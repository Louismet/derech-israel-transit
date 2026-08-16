import type { OperatorReliabilitySummary, ReliabilityMetric } from '@derech/contracts';
import { useState } from 'react';
import { Pressable, View } from 'react-native';

import { SectionCard } from '@/components/section-card';
import { Text } from '@/components/text';
import { presentMetricTrend } from '@/reliability/metric-trend';
import {
  filterOperatorReliability,
  type OperatorModeFilter,
  presentOperatorReliability,
} from '@/reliability/operator-reliability';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

interface OperatorReliabilitySectionProps {
  summary?: OperatorReliabilitySummary;
  loading: boolean;
  failed: boolean;
  fixtureMode: boolean;
  retry: () => void;
}

const modeFilters: { id: OperatorModeFilter; label: string }[] = [
  { id: 'all', label: 'הכול' },
  { id: 'bus', label: 'אוטובוסים' },
  { id: 'rail', label: 'רכבת ישראל' },
  { id: 'light_rail', label: 'רכבת קלה' },
];

const modeLabels = {
  bus: 'אוטובוסים',
  rail: 'רכבת ישראל',
  light_rail: 'רכבת קלה',
} as const;

export function OperatorReliabilitySection({
  summary,
  loading,
  failed,
  fixtureMode,
  retry,
}: OperatorReliabilitySectionProps) {
  const [mode, setMode] = useState<OperatorModeFilter>('all');
  const [showAll, setShowAll] = useState(false);
  const operators = filterOperatorReliability(summary, mode);
  const visibleOperators = showAll ? operators : operators.slice(0, 6);

  return (
    <SectionCard
      title="אמינות לפי מפעיל"
      eyebrow={fixtureMode ? 'תרחיש הדגמה ארצי' : summary?.periodLabel ?? 'אחריות ציבורית ארצית'}
    >
      <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 20, textAlign: 'right', writingDirection: 'rtl' }}>
        אין כאן ציון כולל או טבלת ניצחון. כל מפעיל נמדד בנפרד לפי נסיעות מתוכננות, כיסוי ראיות ותוצאות שניתן היה להכריע.
      </Text>
      <View accessibilityRole="radiogroup" style={{ flexDirection: 'row-reverse', flexWrap: 'wrap', gap: 8 }}>
        {modeFilters.map((filter) => {
          const selected = filter.id === mode;
          return (
            <Pressable
              key={filter.id}
              accessibilityRole="radio"
              accessibilityState={{ checked: selected }}
              accessibilityLabel={`סינון מפעילים: ${filter.label}`}
              aria-checked={selected}
              onPress={() => {
                setMode(filter.id);
                setShowAll(false);
              }}
              style={{
                minHeight: 44,
                justifyContent: 'center',
                borderRadius: 999,
                paddingHorizontal: 14,
                backgroundColor: selected ? colors.primarySoft : colors.elevated,
                borderWidth: 1,
                borderColor: selected ? colors.primary : colors.separator,
              }}
            >
              <Text style={{ color: selected ? colors.primary : colors.label, fontFamily: fonts.bold }}>
                {filter.label}
              </Text>
            </Pressable>
          );
        })}
      </View>
      {loading && !summary ? (
        <Text accessibilityLiveRegion="polite" selectable style={{ color: colors.secondaryLabel, textAlign: 'right' }}>
          מחשבים מדדים לפי מפעיל…
        </Text>
      ) : null}
      {failed && !summary ? (
        <View style={{ gap: 8 }}>
          <Text accessibilityRole="alert" selectable style={{ color: colors.red, fontFamily: fonts.bold, textAlign: 'right' }}>
            לא ניתן לטעון כרגע את מדדי המפעילים.
          </Text>
          <Pressable accessibilityRole="button" onPress={retry} style={{ alignSelf: 'flex-end', minHeight: 44, justifyContent: 'center' }}>
            <Text style={{ color: colors.primary, fontFamily: fonts.black }}>ניסיון נוסף</Text>
          </Pressable>
        </View>
      ) : null}
      {!loading && summary && !summary.available ? (
        <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 20, textAlign: 'right' }}>
          איסוף היסטוריית האמינות עדיין אינו פעיל בשרת. היעדר נתון אינו מעיד על איכות השירות.
        </Text>
      ) : null}
      {summary?.available && !operators.length ? (
        <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 20, textAlign: 'right' }}>
          עדיין אין מדגם למפעילים בסוג התחבורה שנבחר.
        </Text>
      ) : null}
      {visibleOperators.map((operator, index) => (
        <OperatorRow key={`${operator.operatorId}:${operator.mode}`} operator={operator} divided={index > 0} />
      ))}
      {operators.length > 6 ? (
        <Pressable
          accessibilityRole="button"
          accessibilityState={{ expanded: showAll }}
          onPress={() => setShowAll((current) => !current)}
          style={{ alignSelf: 'flex-end', minHeight: 44, justifyContent: 'center' }}
        >
          <Text style={{ color: colors.primary, fontFamily: fonts.black }}>
            {showAll ? 'הצגת פחות מפעילים' : `הצגת כל ${operators.length} המפעילים`}
          </Text>
        </Pressable>
      ) : null}
      {summary?.measurementNote ? (
        <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 18, textAlign: 'right', writingDirection: 'rtl' }}>
          {summary.measurementNote}
        </Text>
      ) : null}
    </SectionCard>
  );
}

function OperatorRow({
  operator,
  divided,
}: {
  operator: OperatorReliabilitySummary['operators'][number];
  divided: boolean;
}) {
  const presentation = presentOperatorReliability(operator);
  return (
    <View
      style={{
        borderTopWidth: divided ? 1 : 0,
        borderTopColor: colors.separator,
        paddingTop: divided ? 14 : 2,
        gap: 9,
      }}
    >
      <View style={{ flexDirection: 'row-reverse', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12 }}>
        <View style={{ flex: 1, gap: 2 }}>
          <Text selectable style={{ color: colors.label, fontSize: 17, fontFamily: fonts.black, textAlign: 'right', writingDirection: 'rtl' }}>
            {operator.operatorName}
          </Text>
          <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right' }}>
            {modeLabels[operator.mode]}
          </Text>
        </View>
        <Text
          selectable
          style={{
            color: operator.measurementStatus === 'eligible' ? colors.primary : colors.amber,
            fontSize: 12,
            fontFamily: fonts.black,
            textAlign: 'right',
          }}
        >
          {presentation.statusLabel}
        </Text>
      </View>
      <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 18, textAlign: 'right', writingDirection: 'rtl' }}>
        {presentation.scopeLabel}
      </Text>
      <View style={{ flexDirection: 'row-reverse', flexWrap: 'wrap', gap: 8 }}>
        <OperatorMetric metric={presentation.operationMetric} fallbackLabel="נסיעות שפעלו" />
        <OperatorMetric metric={presentation.delayMetric} fallbackLabel="איחור ממוצע" />
      </View>
    </View>
  );
}

function OperatorMetric({
  metric,
  fallbackLabel,
}: {
  metric?: ReliabilityMetric;
  fallbackLabel: string;
}) {
  const trend = metric ? presentMetricTrend(metric) : undefined;
  const value = metric?.value === null || metric?.value === undefined
    ? '—'
    : `${metric.value.toLocaleString('he-IL')}${metric.unit === 'percent' ? '%' : ' דק׳'}`;
  const trendColor = trend?.tone === 'improvement'
    ? colors.primary
    : trend?.tone === 'deterioration'
      ? colors.amber
      : colors.secondaryLabel;
  return (
    <View style={{ flex: 1, minWidth: 110, borderRadius: 14, borderCurve: 'continuous', backgroundColor: colors.elevated, padding: 11, gap: 3 }}>
      <Text selectable style={{ color: colors.secondaryLabel, fontSize: 11, textAlign: 'right' }}>
        {metric?.label ?? fallbackLabel}
      </Text>
      <Text selectable style={{ color: colors.label, fontSize: 20, fontFamily: fonts.black, textAlign: 'right', fontVariant: ['tabular-nums'] }}>
        {value}
      </Text>
      {trend ? (
        <Text accessibilityLabel={trend.accessibilityLabel} selectable style={{ color: trendColor, fontSize: 10, lineHeight: 15, textAlign: 'right', writingDirection: 'rtl' }}>
          {trend.label}
        </Text>
      ) : null}
    </View>
  );
}
