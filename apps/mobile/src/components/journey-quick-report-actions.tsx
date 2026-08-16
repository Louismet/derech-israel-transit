import type { ActivePassengerReport, Arrival } from '@derech/contracts';
import { router } from 'expo-router';
import { Pressable, View } from 'react-native';

import {
  detailedReportAvailable,
  quickReportAvailability,
} from '@/reporting/quick-report';
import { Text } from '@/components/text';
import { reportCopy } from '@/content/he';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

export function JourneyQuickReportActions({
  arrival,
  online,
  activeReport,
}: {
  arrival: Arrival;
  online: boolean;
  activeReport?: ActivePassengerReport;
}) {
  const actions = quickReportAvailability(arrival);
  const detailedAvailable = detailedReportAvailable(arrival);
  const verificationAvailable = online && Boolean(activeReport);
  if (!actions.length && !detailedAvailable && !verificationAvailable) return null;

  return (
    <View style={{ gap: 6, paddingBottom: 8 }}>
      {activeReport && verificationAvailable ? (
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={`אימות דיווח נוסעים על קו ${arrival.line}: ${reportCopy[activeReport.type].label}`}
          onPress={() => router.push({
            pathname: '/(tabs)/(report)',
            params: {
              focusReportId: activeReport.id,
              journeyPointId: arrival.journeyPointId,
            },
          })}
          style={({ pressed }) => ({
            alignItems: 'center',
            backgroundColor: colors.amberSoft,
            borderColor: colors.amber,
            borderCurve: 'continuous',
            borderRadius: 14,
            borderWidth: 1,
            flexDirection: 'row-reverse',
            gap: 8,
            justifyContent: 'space-between',
            minHeight: 44,
            opacity: pressed ? 0.72 : 1,
            paddingHorizontal: 12,
            paddingVertical: 8,
          })}
        >
          <View style={{ flex: 1, gap: 2 }}>
            <Text style={{ color: colors.label, fontSize: 12, fontFamily: fonts.black, textAlign: 'right' }}>
              אימות דיווח: {reportCopy[activeReport.type].label}
            </Text>
            <Text style={{ color: colors.secondaryLabel, fontSize: 10, lineHeight: 15, textAlign: 'right' }}>
              ראיתם גם? פתחו ואשרו ליד התחנה
            </Text>
          </View>
          <Text style={{ color: colors.amber, fontSize: 12, fontFamily: fonts.black }}>
            לאימות ←
          </Text>
        </Pressable>
      ) : null}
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
            <Text style={{ color: action.enabled && online ? colors.primary : colors.secondaryLabel, fontSize: 11, fontFamily: fonts.black }}>
              {action.label}
            </Text>
          </Pressable>
        ))}
        {detailedAvailable ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={`דיווח נוסף על קו ${arrival.line}: רכב מלא, עבר בלי לעצור, שינוי מסלול, רציף או נגישות`}
            accessibilityState={{ disabled: !online }}
            disabled={!online}
            onPress={() => router.push({
              pathname: '/(tabs)/(report)',
              params: {
                journeyPointId: arrival.journeyPointId,
                reportType: 'completely_full',
              },
            })}
            style={({ pressed }) => ({
              backgroundColor: online ? colors.blueSoft : colors.elevated,
              borderColor: online ? colors.blue : colors.separator,
              borderRadius: 999,
              borderWidth: 1,
              minHeight: 38,
              justifyContent: 'center',
              opacity: online ? (pressed ? 0.72 : 1) : 0.58,
              paddingHorizontal: 12,
              paddingVertical: 7,
            })}
          >
            <Text style={{ color: online ? colors.blue : colors.secondaryLabel, fontSize: 11, fontFamily: fonts.black }}>
              מלא / בעיה אחרת
            </Text>
          </Pressable>
        ) : null}
      </View>
      <Text selectable style={{ color: colors.secondaryLabel, fontSize: 10, lineHeight: 15, textAlign: 'right' }}>
        {online
          ? 'הפעולה רק פותחת בחירה מדויקת לנסיעה. המיקום ייבדק אחרי אישור במסך הבא ולא יישמר.'
          : 'צריך חיבור לרשת כדי לדווח בזמן אמת.'}
      </Text>
    </View>
  );
}
