import type { Arrival } from '@derech/contracts';
import { Text, View } from 'react-native';

import { EvidenceBadge } from '@/components/evidence-badge';
import { ModeMark } from '@/components/mode-mark';
import { colors } from '@/theme/colors';
import { formatClock, relativeSignalTime } from '@/utils/format';

export function ArrivalRow({ arrival }: { arrival: Arrival }) {
  return (
    <View style={{ gap: 9, paddingVertical: 11 }}>
      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 12 }}>
        <ModeMark mode={arrival.mode} line={arrival.line} />
        <View style={{ flex: 1, gap: 5 }}>
          <Text selectable numberOfLines={1} style={{ color: colors.label, fontSize: 16, fontWeight: '700', textAlign: 'right' }}>
            {arrival.destination}
          </Text>
          <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right' }}>
            {arrival.platform ? `רציף ${arrival.platform} · ` : ''}{arrival.sourceLabel}
          </Text>
          <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 7, flexWrap: 'wrap' }}>
            <EvidenceBadge status={arrival.status} compact />
            <Text selectable style={{ color: colors.secondaryLabel, fontSize: 11 }}>
              {arrival.observedAt ? relativeSignalTime(arrival.observedAt) : `מתוכנן ${formatClock(arrival.scheduledAt)}`}
            </Text>
          </View>
        </View>
        <View style={{ minWidth: 48, alignItems: 'center' }}>
          <Text selectable style={{ color: colors.label, fontSize: 25, fontWeight: '900', fontVariant: ['tabular-nums'] }}>
            {arrival.minutes}
          </Text>
          <Text style={{ color: colors.secondaryLabel, fontSize: 11 }}>דק׳</Text>
        </View>
      </View>
      {arrival.riskAdvisory ? (
        <View
          accessibilityLabel={`סיכון מוגבר: ${arrival.riskAdvisory.message}`}
          style={{ backgroundColor: colors.amberSoft, borderRadius: 14, padding: 10, gap: 6 }}
        >
          <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <EvidenceBadge status="higher_risk" compact />
            <Text selectable style={{ color: colors.amber, fontSize: 11, fontWeight: '800', textAlign: 'right' }}>
              {arrival.riskAdvisory.sourceLabel}
            </Text>
          </View>
          <Text selectable style={{ color: colors.label, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
            {arrival.riskAdvisory.message}
          </Text>
        </View>
      ) : null}
    </View>
  );
}
