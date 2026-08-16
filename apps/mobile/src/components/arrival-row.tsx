import type { Arrival } from '@derech/contracts';
import { View } from 'react-native';

import { EvidenceBadge, evidencePalette } from '@/components/evidence-badge';
import { ModeMark } from '@/components/mode-mark';
import { OfficialServiceAlerts } from '@/components/official-service-alerts';
import { PredictionRiskAdvisoryCard } from '@/components/prediction-risk-advisory-card';
import { Text } from '@/components/text';
import {
  communityEvidencePresentation,
  type CommunityEvidenceTone,
  visibleCommunityEvidence,
} from '@/reporting/community-evidence';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';
import { formatClock, relativeSignalTime } from '@/utils/format';

export function ArrivalRow({ arrival }: { arrival: Arrival }) {
  const communityEvidence = visibleCommunityEvidence(arrival.communityEvidence);

  return (
    <View style={{ gap: 9, paddingVertical: 11 }}>
      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 12 }}>
        <ModeMark mode={arrival.mode} line={arrival.line} />
        <View style={{ flex: 1, gap: 5 }}>
          <Text selectable numberOfLines={1} style={{ color: colors.label, fontSize: 16, fontFamily: fonts.bold, textAlign: 'right' }}>
            {arrival.destination}
          </Text>
          <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 17, textAlign: 'right' }}>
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
          {/* The countdown carries the evidence colour, so a schedule-only time never reads as observed. */}
          <Text selectable style={{ color: evidencePalette[arrival.status].foreground, fontSize: 26, lineHeight: 30, fontFamily: fonts.black, fontVariant: ['tabular-nums'] }}>
            {arrival.minutes}
          </Text>
          <Text style={{ color: colors.secondaryLabel, fontSize: 11 }}>דק׳</Text>
        </View>
      </View>
      <OfficialServiceAlerts notices={arrival.officialServiceAlerts} />
      {arrival.riskAdvisory ? <PredictionRiskAdvisoryCard advisory={arrival.riskAdvisory} /> : null}
      {communityEvidence.map((notice) => {
        const presentation = communityEvidencePresentation(notice);
        const tone = communityEvidenceTone(presentation.tone);
        return (
          <View
            accessible
            accessibilityLabel={[
              presentation.title,
              presentation.statusLabel,
              presentation.detail,
              presentation.safetyNote,
            ].filter(Boolean).join('. ')}
            key={`${notice.type}:${notice.occurredAt}`}
            style={{
              backgroundColor: tone.backgroundColor,
              borderColor: tone.borderColor,
              borderRadius: 14,
              borderWidth: 1,
              gap: 5,
              padding: 10,
            }}
          >
            <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 7, flexWrap: 'wrap' }}>
              <Text selectable style={{ color: colors.label, flexShrink: 1, fontSize: 12, fontFamily: fonts.bold, textAlign: 'right' }}>
                {presentation.title}
              </Text>
              <View style={{ backgroundColor: tone.badgeBackground, borderRadius: 999, paddingHorizontal: 8, paddingVertical: 3 }}>
                <Text selectable style={{ color: tone.foreground, fontSize: 10, fontFamily: fonts.bold, textAlign: 'right' }}>
                  {presentation.statusLabel}
                </Text>
              </View>
            </View>
            <Text selectable style={{ color: colors.label, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
              {presentation.detail}
            </Text>
            {presentation.safetyNote ? (
              <Text selectable style={{ color: tone.foreground, fontSize: 11, fontFamily: fonts.medium, lineHeight: 17, textAlign: 'right' }}>
                {presentation.safetyNote}
              </Text>
            ) : null}
          </View>
        );
      })}
    </View>
  );
}

function communityEvidenceTone(tone: CommunityEvidenceTone) {
  if (tone === 'supported') {
    return {
      foreground: colors.primary,
      backgroundColor: colors.primarySoft,
      badgeBackground: colors.white,
      borderColor: '#B9D7CA',
    };
  }
  if (tone === 'disputed') {
    return {
      foreground: colors.amber,
      backgroundColor: colors.amberSoft,
      badgeBackground: colors.white,
      borderColor: '#E6C681',
    };
  }
  return {
    foreground: colors.blue,
    backgroundColor: colors.blueSoft,
    badgeBackground: colors.white,
    borderColor: '#B8CCE4',
  };
}
