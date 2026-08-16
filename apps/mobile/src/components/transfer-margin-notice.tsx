import type { Itinerary } from '@derech/contracts';
import { View } from 'react-native';

import {
  activeTransferMargin,
  routeTransferMargin,
  transferMarginCopy,
  type TransferMarginTone,
} from '@/navigation/transfer-margin';
import { Text } from '@/components/text';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

export function TransferMarginNotice({
  itinerary,
  currentStep,
}: {
  itinerary: Itinerary;
  currentStep?: number;
}) {
  const margin = currentStep === undefined
    ? routeTransferMargin(itinerary)
    : activeTransferMargin(itinerary, currentStep);
  if (currentStep !== undefined && !margin && itinerary.transferRisk !== 'unknown') return null;
  const copy = transferMarginCopy(itinerary, margin);
  if (!copy) return null;
  const tone = toneColors(copy.tone);

  return (
    <View
      accessibilityRole="summary"
      style={{ backgroundColor: tone.backgroundColor, borderRadius: 14, borderCurve: 'continuous', padding: 11, gap: 3 }}
    >
      <Text selectable style={{ color: tone.color, fontSize: 12, fontFamily: fonts.black, textAlign: 'right' }}>
        {currentStep === undefined ? copy.title : `ההחלפה הבאה · ${copy.title}`}
      </Text>
      <Text selectable style={{ color: colors.label, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
        {copy.detail}
      </Text>
    </View>
  );
}

function toneColors(tone: TransferMarginTone) {
  if (tone === 'positive') return { color: colors.primary, backgroundColor: colors.primarySoft };
  if (tone === 'danger') return { color: colors.red, backgroundColor: colors.redSoft };
  if (tone === 'unknown') return { color: colors.purple, backgroundColor: colors.purpleSoft };
  return { color: colors.amber, backgroundColor: colors.amberSoft };
}
