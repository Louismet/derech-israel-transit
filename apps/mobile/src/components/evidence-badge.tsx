import type { EvidenceStatus } from '@derech/contracts';
import { Text, View } from 'react-native';

import { evidenceCopy } from '@/content/he';
import { colors } from '@/theme/colors';

const palette: Record<EvidenceStatus, { foreground: string; background: string }> = {
  live: { foreground: colors.primary, background: colors.primarySoft },
  confirmed: { foreground: colors.blue, background: colors.blueSoft },
  scheduled_only: { foreground: colors.muted, background: '#ECEAE4' },
  higher_risk: { foreground: colors.amber, background: colors.amberSoft },
  likely_not_arriving: { foreground: colors.red, background: colors.redSoft },
  data_unavailable: { foreground: colors.purple, background: colors.purpleSoft },
  learning: { foreground: colors.muted, background: '#ECEAE4' },
};

export function EvidenceBadge({ status, compact = false }: { status: EvidenceStatus; compact?: boolean }) {
  const style = palette[status];
  return (
    <View accessibilityLabel={`${evidenceCopy[status].label}: ${evidenceCopy[status].explanation}`} style={{
      alignSelf: 'flex-start',
      borderRadius: 999,
      backgroundColor: style.background,
      paddingHorizontal: compact ? 9 : 11,
      paddingVertical: compact ? 4 : 6,
    }}>
      <Text style={{ color: style.foreground, fontSize: compact ? 11 : 12, fontWeight: '800' }}>
        {evidenceCopy[status].label}
      </Text>
    </View>
  );
}

