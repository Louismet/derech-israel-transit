import DateTimePicker, { DateTimePickerAndroid, type DateTimePickerEvent } from '@react-native-community/datetimepicker';
import { Platform, Pressable, View } from 'react-native';

import { Text } from '@/components/text';
import type { TravelTimePickerProps } from '@/components/travel-time-picker.types';
import { ISRAEL_TIME_ZONE } from '@/saved/journey-schedule';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

const maximumDate = () => new Date(Date.now() + 30 * 86_400_000);

export function TravelTimePicker({ value, onChange }: TravelTimePickerProps) {
  function acceptChange(event: DateTimePickerEvent, selected?: Date) {
    if (event.type === 'set' && selected) onChange(selected);
  }

  if (Platform.OS === 'android') {
    return (
      <View style={{ flexDirection: 'row-reverse', gap: 10 }}>
        <PickerButton
          label="תאריך"
          value={formatDate(value)}
          onPress={() => DateTimePickerAndroid.open({
            value,
            mode: 'date',
            minimumDate: new Date(),
            maximumDate: maximumDate(),
            timeZoneName: ISRAEL_TIME_ZONE,
            onChange: acceptChange,
          })}
        />
        <PickerButton
          label="שעה"
          value={formatTime(value)}
          onPress={() => DateTimePickerAndroid.open({
            value,
            mode: 'time',
            is24Hour: true,
            timeZoneName: ISRAEL_TIME_ZONE,
            onChange: acceptChange,
          })}
        />
      </View>
    );
  }

  return (
    <View style={{ flexDirection: 'row-reverse', alignItems: 'center', justifyContent: 'flex-start', gap: 8 }}>
      <DateTimePicker
        accessibilityLabel="בחירת תאריך לנסיעה"
        value={value}
        mode="date"
        display="compact"
        locale="he-IL"
        minimumDate={new Date()}
        maximumDate={maximumDate()}
        timeZoneName={ISRAEL_TIME_ZONE}
        accentColor={colors.primary}
        onChange={acceptChange}
      />
      <DateTimePicker
        accessibilityLabel="בחירת שעה לנסיעה"
        value={value}
        mode="time"
        display="compact"
        locale="he-IL"
        timeZoneName={ISRAEL_TIME_ZONE}
        accentColor={colors.primary}
        onChange={acceptChange}
      />
    </View>
  );
}

function PickerButton({ label, value, onPress }: { label: string; value: string; onPress: () => void }) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${label}: ${value}`}
      onPress={onPress}
      style={{ minHeight: 46, minWidth: 112, justifyContent: 'center', borderRadius: 14, borderWidth: 1, borderColor: colors.separator, backgroundColor: colors.elevated, paddingHorizontal: 13 }}
    >
      <Text style={{ color: colors.label, fontFamily: fonts.bold, textAlign: 'center', fontVariant: ['tabular-nums'] }}>{value}</Text>
    </Pressable>
  );
}

function formatDate(value: Date) {
  return new Intl.DateTimeFormat('he-IL', {
    timeZone: ISRAEL_TIME_ZONE,
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
  }).format(value);
}

function formatTime(value: Date) {
  return new Intl.DateTimeFormat('he-IL', {
    timeZone: ISRAEL_TIME_ZONE,
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).format(value);
}
