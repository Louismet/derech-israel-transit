import type { OfficialServiceAlertNotice } from '@derech/contracts';
import { View } from 'react-native';

import {
  officialServiceAlertPresentation,
  type OfficialServiceAlertTone,
  visibleOfficialServiceAlerts,
} from '@/service-alerts/presentation';
import { Text } from '@/components/text';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

export function OfficialServiceAlerts({
  notices,
}: {
  notices: OfficialServiceAlertNotice[] | undefined;
}) {
  return visibleOfficialServiceAlerts(notices).map((notice) => {
    const presentation = officialServiceAlertPresentation(notice);
    const tone = officialAlertTone(presentation.tone);
    return (
      <View
        accessible
        accessibilityLabel={[
          presentation.statusLabel,
          notice.title,
          notice.description,
          presentation.safetyNote,
          notice.sourceLabel,
        ].filter(Boolean).join('. ')}
        key={notice.id}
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
          <Text selectable style={{ color: colors.label, flexShrink: 1, fontSize: 12, fontFamily: fonts.black, textAlign: 'right' }}>
            {notice.title}
          </Text>
          <View style={{ backgroundColor: colors.white, borderRadius: 999, paddingHorizontal: 8, paddingVertical: 3 }}>
            <Text selectable style={{ color: tone.foreground, fontSize: 10, fontFamily: fonts.black, textAlign: 'right' }}>
              {presentation.statusLabel}
            </Text>
          </View>
        </View>
        <Text selectable numberOfLines={3} style={{ color: colors.label, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
          {notice.description}
        </Text>
        {presentation.safetyNote ? (
          <Text selectable style={{ color: tone.foreground, fontSize: 11, fontFamily: fonts.bold, lineHeight: 17, textAlign: 'right' }}>
            {presentation.safetyNote}
          </Text>
        ) : null}
        <Text selectable style={{ color: tone.foreground, fontSize: 10, fontFamily: fonts.bold, textAlign: 'right' }}>
          {notice.sourceLabel}
        </Text>
      </View>
    );
  });
}

function officialAlertTone(tone: OfficialServiceAlertTone) {
  if (tone === 'danger') {
    return {
      foreground: colors.red,
      backgroundColor: colors.redSoft,
      borderColor: '#E8B4B0',
    };
  }
  if (tone === 'warning') {
    return {
      foreground: colors.amber,
      backgroundColor: colors.amberSoft,
      borderColor: '#E6C681',
    };
  }
  return {
    foreground: colors.blue,
    backgroundColor: colors.blueSoft,
    borderColor: '#B8CCE4',
  };
}
