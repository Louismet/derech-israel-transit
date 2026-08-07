import type { Arrival } from '@derech/contracts';
import { router } from 'expo-router';
import { Pressable, Text, View } from 'react-native';

import { quickReportAvailability } from '@/reporting/quick-report';
import { colors } from '@/theme/colors';

export function JourneyQuickReportActions({
  arrival,
  online,
}: {
  arrival: Arrival;
  online: boolean;
}) {
  const actions = quickReportAvailability(arrival);
  if (!actions.length) return null;

  return (
    <View style={{ gap: 6, paddingBottom: 8 }}>
      <View style={{ flexDirection: 'row-reverse', flexWrap: 'wrap', gap: 7 }}>
        {actions.map((action) => (
          <Pressable
            key={action.type}
            accessibilityRole="button"
            accessibilityLabel={`דיווח על קו ${arrival.line}: ${action.label}`}
            accessibilityState={{ disabled: !action.enabled || !online }}
            disabled={!action.enabled || !online}
            onPress={() => router.push({
              pathname: '/(tabs)/(report)',
              params: {
                journeyPointId: arrival.journeyPointId,
                reportType: action.type,
              },
            })}
            style={({ pressed }) => ({
              backgroundColor: action.enabled && online ? colors.primarySoft : colors.elevated,
              borderColor: action.enabled && online ? colors.primary : colors.separator,
              borderRadius: 999,
              borderWidth: 1,
              minHeight: 38,
              justifyContent: 'center',
              opacity: action.enabled && online ? (pressed ? 0.72 : 1) : 0.58,
              paddingHorizontal: 12,
              paddingVertical: 7,
            })}
          >
            <Text style={{ color: action.enabled && online ? colors.primary : colors.secondaryLabel, fontSize: 11, fontWeight: '900' }}>
              {action.label}
            </Text>
          </Pressable>
        ))}
      </View>
      <Text selectable style={{ color: colors.secondaryLabel, fontSize: 10, lineHeight: 15, textAlign: 'right' }}>
        {online
          ? 'בחירת דיווח אינה שולחת אותו. המיקום ייבדק רק אחרי אישור במסך הבא ולא יישמר.'
          : 'צריך חיבור לרשת כדי לדווח בזמן אמת.'}
      </Text>
    </View>
  );
}
