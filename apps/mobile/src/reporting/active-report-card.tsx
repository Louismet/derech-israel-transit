import type { ActivePassengerReport } from '@derech/contracts';
import { Pressable, View } from 'react-native';

import { Text } from '@/components/text';
import { reportCopy } from '@/content/he';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';
import { formatClock } from '@/utils/format';

import { activeReportStatusLabel, confirmationCountLabel } from './active-report-copy';

interface ActiveReportCardProps {
  report: ActivePassengerReport;
  disabled: boolean;
  pending: boolean;
  onRespond: (agrees: boolean) => void;
}

export function ActiveReportCard({ report, disabled, pending, onRespond }: ActiveReportCardProps) {
  const disputed = report.agreementStatus === 'disputed';
  return (
    <View
      style={{
        borderWidth: 1,
        borderColor: disputed ? colors.amber : colors.separator,
        backgroundColor: disputed ? colors.amberSoft : colors.elevated,
        borderRadius: 17,
        padding: 13,
        gap: 8,
      }}
    >
      <View style={{ flexDirection: 'row-reverse', justifyContent: 'space-between', gap: 10 }}>
        <Text selectable style={{ flex: 1, color: colors.label, fontFamily: fonts.black, textAlign: 'right' }}>
          {reportCopy[report.type].label}
        </Text>
        <Text selectable style={{ color: colors.secondaryLabel, fontSize: 11 }}>
          {formatClock(report.occurredAt)}
        </Text>
      </View>
      <Text selectable style={{ color: disputed ? colors.amber : colors.primary, fontSize: 12, fontFamily: fonts.bold, textAlign: 'right' }}>
        {activeReportStatusLabel(report.agreementStatus)} · {confirmationCountLabel(report.independentConfirmations)}
      </Text>
      <Text selectable style={{ color: colors.secondaryLabel, fontSize: 11, lineHeight: 16, textAlign: 'right' }}>
        זהו דיווח של נוסע אחר, לא הודעה רשמית. האישור שלך ייספר רק לאחר בדיקת קרבה לתחנה.
      </Text>
      <View style={{ flexDirection: 'row-reverse', gap: 8 }}>
        <ResponseButton
          label="גם אני ראיתי כך"
          disabled={disabled}
          pending={pending}
          onPress={() => onRespond(true)}
          primary
        />
        <ResponseButton
          label="ראיתי אחרת"
          disabled={disabled}
          pending={pending}
          onPress={() => onRespond(false)}
        />
      </View>
    </View>
  );
}

function ResponseButton({
  label,
  disabled,
  pending,
  onPress,
  primary = false,
}: {
  label: string;
  disabled: boolean;
  pending: boolean;
  onPress: () => void;
  primary?: boolean;
}) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ busy: pending, disabled }}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => ({
        flex: 1,
        minHeight: 43,
        alignItems: 'center',
        justifyContent: 'center',
        borderRadius: 13,
        borderWidth: 1,
        borderColor: primary ? colors.primary : colors.separator,
        backgroundColor: primary ? colors.primary : colors.surface,
        opacity: disabled ? 0.45 : pressed ? 0.8 : 1,
        paddingHorizontal: 8,
      })}
    >
      <Text style={{ color: primary ? colors.white : colors.label, fontSize: 12, fontFamily: fonts.black, textAlign: 'center' }}>
        {pending ? 'שומרים…' : label}
      </Text>
    </Pressable>
  );
}
