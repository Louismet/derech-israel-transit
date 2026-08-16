import type { OperationRiskAdvisory } from '@derech/contracts';
import { useState } from 'react';
import { LayoutAnimation, Pressable, View } from 'react-native';

import { EvidenceBadge } from '@/components/evidence-badge';
import { Text } from '@/components/text';
import { presentRiskAdvisory } from '@/prediction/risk-advisory';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

export function PredictionRiskAdvisoryCard({
  advisory,
}: {
  advisory: OperationRiskAdvisory;
}) {
  const [expanded, setExpanded] = useState(false);
  const presentation = presentRiskAdvisory(advisory);

  const toggle = () => {
    if (process.env.EXPO_OS !== 'web') {
      LayoutAnimation.configureNext(LayoutAnimation.Presets.easeInEaseOut);
    }
    setExpanded((current) => !current);
  };

  return (
    <View
      style={{
        backgroundColor: colors.amberSoft,
        borderColor: '#E6C681',
        borderCurve: 'continuous',
        borderRadius: 14,
        borderWidth: 1,
        gap: 7,
        padding: 10,
      }}
    >
      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <EvidenceBadge status="higher_risk" compact />
        <Text
          selectable
          style={{ color: colors.amber, fontSize: 11, fontFamily: fonts.bold, textAlign: 'right' }}
        >
          {advisory.sourceLabel}
        </Text>
      </View>
      <Text
        selectable
        style={{ color: colors.label, fontSize: 12, lineHeight: 18, textAlign: 'right' }}
      >
        {advisory.message}
      </Text>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={expanded ? 'סגירת ההסבר לאזהרת החיזוי' : 'פתיחת ההסבר לאזהרת החיזוי'}
        accessibilityState={{ expanded }}
        aria-expanded={expanded}
        onPress={toggle}
        style={{ alignSelf: 'flex-end', minHeight: 44, justifyContent: 'center' }}
      >
        <Text style={{ color: colors.amber, fontSize: 12, fontFamily: fonts.black, textAlign: 'right' }}>
          {expanded ? 'הסתרת ההסבר' : 'למה הופיעה האזהרה?'}
        </Text>
      </Pressable>
      {expanded ? (
        <View
          accessibilityLabel={presentation.accessibilityLabel}
          accessible
          style={{ borderTopColor: '#E6C681', borderTopWidth: 1, gap: 6, paddingTop: 9 }}
        >
          <EvidenceLine label={presentation.exactEvidenceLabel} />
          <EvidenceLine label={presentation.routeEvidenceLabel} />
          <EvidenceLine label={presentation.cutoffLabel} />
          <EvidenceLine label={presentation.modelLabel} />
          <Text
            selectable
            style={{ color: colors.amber, fontSize: 11, fontFamily: fonts.bold, lineHeight: 17, textAlign: 'right' }}
          >
            התחזית אינה הודעת ביטול ואינה משנה את מצב הנסיעה הרשמי.
          </Text>
        </View>
      ) : null}
    </View>
  );
}

function EvidenceLine({ label }: { label: string }) {
  return (
    <View style={{ flexDirection: 'row-reverse', alignItems: 'flex-start', gap: 7 }}>
      <Text style={{ color: colors.amber, fontSize: 12, lineHeight: 18 }}>•</Text>
      <Text
        selectable
        style={{ color: colors.label, flex: 1, fontSize: 11, lineHeight: 18, textAlign: 'right', writingDirection: 'rtl' }}
      >
        {label}
      </Text>
    </View>
  );
}
