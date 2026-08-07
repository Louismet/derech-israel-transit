import type { Itinerary } from '@derech/contracts';
import { Pressable, Text, View } from 'react-native';

import { EvidenceBadge } from '@/components/evidence-badge';
import { ModeMark } from '@/components/mode-mark';
import { routePreferenceLabels } from '@/navigation/route-preferences';
import { colors } from '@/theme/colors';
import { formatClock, formatTransfers } from '@/utils/format';

export function RouteCard({ itinerary, onPress }: { itinerary: Itinerary; onPress: () => void }) {
  const highlights = itinerary.highlights?.length ? itinerary.highlights : [itinerary.label];
  const transitLegs = itinerary.legs.filter((leg) => leg.mode !== 'walk');
  const liveLegs = transitLegs.filter((leg) => leg.status === 'live').length;
  const everyTransitLegIsLive = transitLegs.length > 0 && liveLegs === transitLegs.length;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${highlights.map((item) => routePreferenceLabels[item]).join(', ')}, ${itinerary.durationMinutes} דקות, ${formatTransfers(itinerary.transfers)}`}
      onPress={onPress}
      style={({ pressed }) => ({
      backgroundColor: colors.surface,
      borderRadius: 22,
      borderCurve: 'continuous',
      padding: 18,
      gap: 14,
      opacity: pressed ? 0.84 : 1,
      boxShadow: '0 3px 18px rgba(31, 45, 37, 0.07)',
      })}
    >
      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
        <View style={{ gap: 3 }}>
          <View style={{ flexDirection: 'row-reverse', flexWrap: 'wrap', gap: 5 }}>
            {highlights.map((item) => (
              <View key={item} style={{ backgroundColor: colors.primarySoft, borderRadius: 999, paddingHorizontal: 8, paddingVertical: 4 }}>
                <Text style={{ color: colors.primary, fontSize: 11, fontWeight: '900' }}>
                  {routePreferenceLabels[item]}
                </Text>
              </View>
            ))}
          </View>
          <Text selectable style={{ color: colors.label, fontSize: 25, fontWeight: '900', textAlign: 'right', fontVariant: ['tabular-nums'] }}>
            {itinerary.durationMinutes} דק׳
          </Text>
        </View>
        <View style={{ alignItems: 'flex-start', gap: 5 }}>
          <Text selectable style={{ color: colors.label, fontSize: 15, fontWeight: '700' }}>
            {formatClock(itinerary.departureAt)}–{formatClock(itinerary.arrivalAt)}
          </Text>
          <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12 }}>
            {itinerary.walkingMinutes} דק׳ הליכה · {formatTransfers(itinerary.transfers)}
          </Text>
        </View>
      </View>

      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 7, flexWrap: 'wrap' }}>
        {itinerary.legs.map((leg) => <ModeMark key={leg.id} mode={leg.mode} line={leg.line} />)}
      </View>

      <Text selectable style={{ color: colors.secondaryLabel, fontSize: 13, lineHeight: 19, textAlign: 'right' }}>
        {itinerary.reason}
      </Text>

      {itinerary.accessibilityScore !== undefined ? (
        <Text selectable style={{ color: colors.amber, fontSize: 12, fontWeight: '800', textAlign: 'right' }}>
          ציון נגישות יחסי {Math.round(itinerary.accessibilityScore * 100)}% · לפי הנתונים הזמינים
        </Text>
      ) : null}

      <View style={{ flexDirection: 'row-reverse', gap: 8, alignItems: 'center' }}>
        <EvidenceBadge status={everyTransitLegIsLive ? 'live' : 'scheduled_only'} compact />
        {liveLegs > 0 && !everyTransitLegIsLive ? (
          <Text selectable style={{ color: colors.secondaryLabel, fontSize: 11, fontWeight: '700' }}>
            {liveLegs} מתוך {transitLegs.length} קטעים עם אות חי
          </Text>
        ) : null}
        <Text selectable style={{ color: colors.primary, fontSize: 12, fontWeight: '700' }}>
          {itinerary.reliabilityScore === undefined
            ? 'אמינות: עדיין בלמידה'
            : `אמינות ${itinerary.reliabilityScore}%`}
        </Text>
      </View>
    </Pressable>
  );
}
