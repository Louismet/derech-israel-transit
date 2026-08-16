import type { NavigationLeg } from '@derech/contracts';
import { View } from 'react-native';

import { EvidenceBadge } from '@/components/evidence-badge';
import { ModeMark } from '@/components/mode-mark';
import { Text } from '@/components/text';
import { vehicleEvidenceStatus } from '@/navigation/route-leg-evidence';
import { transitStopCountLabel, transitStopSequence } from '@/navigation/transit-stop-sequence';
import { colors, modeColors } from '@/theme/colors';
import { fonts } from '@/theme/type';
import { formatClock } from '@/utils/format';

export function RouteLeg({ leg, isLast = false }: { leg: NavigationLeg; isLast?: boolean }) {
  const stopSequence = transitStopSequence(leg);
  const evidenceStatus = vehicleEvidenceStatus(leg);
  return (
    <View style={{ flexDirection: 'row-reverse', gap: 13 }}>
      <View style={{ alignItems: 'center' }}>
        <ModeMark mode={leg.mode} line={leg.line} />
        {!isLast ? <View style={{ width: 3, flex: 1, minHeight: 50, backgroundColor: modeColors[leg.mode], opacity: 0.35 }} /> : null}
      </View>
      <View style={{ flex: 1, gap: 6, paddingBottom: isLast ? 0 : 18 }}>
        <Text selectable style={{ color: colors.label, fontSize: 16, fontFamily: fonts.bold, textAlign: 'right' }}>
          {leg.instruction}
        </Text>
        <Text selectable style={{ color: colors.secondaryLabel, fontSize: 13, textAlign: 'right' }}>
          {formatClock(leg.departureAt)}–{formatClock(leg.arrivalAt)} · {leg.durationMinutes} דק׳
        </Text>
        <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right' }}>
          {leg.from} ← {leg.to}{leg.platform ? ` · רציף ${leg.platform}` : ''}
        </Text>
        {stopSequence ? (
          <Text selectable style={{ color: colors.primary, fontSize: 12, fontFamily: fonts.bold, textAlign: 'right' }}>
            {transitStopCountLabel(stopSequence.stopCount)}
          </Text>
        ) : null}
        {evidenceStatus ? <EvidenceBadge status={evidenceStatus} compact /> : null}
      </View>
    </View>
  );
}
