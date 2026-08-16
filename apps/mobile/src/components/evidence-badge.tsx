import type { EvidenceStatus } from '@derech/contracts';
import { View } from 'react-native';

import { Icon } from '@/components/icon';
import { Text } from '@/components/text';
import { evidenceCopy } from '@/content/he';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

export const evidencePalette: Record<EvidenceStatus, { foreground: string; background: string }> = {
  live: { foreground: colors.primary, background: colors.primarySoft },
  confirmed: { foreground: colors.blue, background: colors.blueSoft },
  scheduled_only: { foreground: colors.muted, background: '#ECEAE4' },
  higher_risk: { foreground: colors.amber, background: colors.amberSoft },
  likely_not_arriving: { foreground: colors.red, background: colors.redSoft },
  data_unavailable: { foreground: colors.purple, background: colors.purpleSoft },
  learning: { foreground: colors.muted, background: '#ECEAE4' },
};

export function EvidenceBadge({ status, compact = false }: { status: EvidenceStatus; compact?: boolean }) {
  const style = evidencePalette[status];
  return (
    <View accessibilityLabel={`${evidenceCopy[status].label}: ${evidenceCopy[status].explanation}`} style={{
      alignSelf: 'flex-start',
      flexDirection: 'row-reverse',
      alignItems: 'center',
      gap: 4,
      borderRadius: 999,
      backgroundColor: style.background,
      paddingHorizontal: compact ? 9 : 11,
      paddingVertical: compact ? 4 : 6,
    }}>
      {status === 'live' ? <Icon name="live" size={compact ? 11 : 13} color={style.foreground} /> : null}
      <Text style={{ color: style.foreground, fontSize: compact ? 11 : 12, fontFamily: fonts.bold }}>
        {evidenceCopy[status].label}
      </Text>
    </View>
  );
}

