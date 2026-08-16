import { useState } from 'react';
import { TextInput, View } from 'react-native';

import { Text } from '@/components/text';
import type { TravelTimePickerProps } from '@/components/travel-time-picker.types';
import {
  formatIsraelDateInput,
  formatIsraelTimeInput,
  updateIsraelDate,
  updateIsraelTime,
} from '@/navigation/travel-time';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

export function TravelTimePicker({ value, onChange }: TravelTimePickerProps) {
  const [dateInput, setDateInput] = useState(() => formatIsraelDateInput(value));
  const [timeInput, setTimeInput] = useState(() => formatIsraelTimeInput(value));

  function changeDate(next: string) {
    setDateInput(next);
    const parsed = updateIsraelDate(value, next);
    if (parsed) onChange(parsed);
  }

  function changeTime(next: string) {
    setTimeInput(next);
    const parsed = updateIsraelTime(value, next);
    if (parsed) onChange(parsed);
  }

  return (
    <View style={{ flexDirection: 'row-reverse', gap: 10 }}>
      <Field
        label="תאריך"
        accessibilityLabel="תאריך לנסיעה, שנה חודש יום"
        value={dateInput}
        placeholder="2026-08-07"
        maxLength={10}
        onChangeText={changeDate}
      />
      <Field
        label="שעה"
        accessibilityLabel="שעה לנסיעה"
        value={timeInput}
        placeholder="08:30"
        maxLength={5}
        onChangeText={changeTime}
      />
    </View>
  );
}

function Field(props: {
  label: string;
  accessibilityLabel: string;
  value: string;
  placeholder: string;
  maxLength: number;
  onChangeText: (value: string) => void;
}) {
  return (
    <View style={{ flex: props.label === 'תאריך' ? 1.45 : 1, gap: 5 }}>
      <Text selectable style={{ color: colors.secondaryLabel, fontSize: 11, fontFamily: fonts.bold, textAlign: 'right' }}>{props.label}</Text>
      <TextInput
        accessibilityLabel={props.accessibilityLabel}
        value={props.value}
        placeholder={props.placeholder}
        placeholderTextColor={colors.secondaryLabel}
        maxLength={props.maxLength}
        inputMode="numeric"
        onChangeText={props.onChangeText}
        style={{ minHeight: 46, borderRadius: 14, borderWidth: 1, borderColor: colors.separator, backgroundColor: colors.elevated, paddingHorizontal: 12, color: colors.label, textAlign: 'center', fontVariant: ['tabular-nums'] }}
      />
    </View>
  );
}
