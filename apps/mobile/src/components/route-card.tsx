import type { Itinerary } from '@derech/contracts';
import { Pressable, Text, View } from 'react-native';

import { EvidenceBadge } from '@/components/evidence-badge';
import { ModeMark } from '@/components/mode-mark';
import { colors } from '@/theme/colors';
import { formatClock } from '@/utils/format';

const labelCopy: Record<Itinerary['label'], string> = {
  recommended: 'מומלץ',
  fastest: 'הכי מהיר',
  fewest_transfers: 'פחות החלפות',
  least_walking: 'פחות הליכה',
  accessible: 'נגיש',
};

export function RouteCard({ itinerary, onPress }: { itinerary: Itinerary; onPress: () => void }) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${labelCopy[itinerary.label]}, ${itinerary.durationMinutes} דקות, ${itinerary.transfers} החלפות`}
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
          <Text selectable style={{ color: colors.primary, fontSize: 12, fontWeight: '800', textAlign: 'right' }}>
            {labelCopy[itinerary.label]}
          </Text>
          <Text selectable style={{ color: colors.label, fontSize: 25, fontWeight: '900', textAlign: 'right', fontVariant: ['tabular-nums'] }}>
            {itinerary.durationMinutes} דק׳
          </Text>
        </View>
        <View style={{ alignItems: 'flex-start', gap: 5 }}>
          <Text selectable style={{ color: colors.label, fontSize: 15, fontWeight: '700' }}>
            {formatClock(itinerary.departureAt)}–{formatClock(itinerary.arrivalAt)}
          </Text>
          <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12 }}>
            {itinerary.walkingMinutes} דק׳ הליכה · {itinerary.transfers} החלפות
          </Text>
        </View>
      </View>

      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 7, flexWrap: 'wrap' }}>
        {itinerary.legs.map((leg) => <ModeMark key={leg.id} mode={leg.mode} line={leg.line} />)}
      </View>

      <Text selectable style={{ color: colors.secondaryLabel, fontSize: 13, lineHeight: 19, textAlign: 'right' }}>
        {itinerary.reason}
      </Text>

      <View style={{ flexDirection: 'row-reverse', gap: 8, alignItems: 'center' }}>
        <EvidenceBadge status={itinerary.legs.some((leg) => leg.status === 'live') ? 'live' : 'scheduled_only'} compact />
        <Text selectable style={{ color: colors.primary, fontSize: 12, fontWeight: '700' }}>
          אמינות {itinerary.reliabilityScore ?? '—'}%
        </Text>
      </View>
    </Pressable>
  );
}
