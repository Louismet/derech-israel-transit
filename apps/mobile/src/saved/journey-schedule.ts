export const ISRAEL_TIME_ZONE = 'Asia/Jerusalem';
const weekdayLabels = ['א׳', 'ב׳', 'ג׳', 'ד׳', 'ה׳', 'ו׳', 'ש׳'];

export interface IsraelDateParts {
  year: number;
  month: number;
  day: number;
  hour: number;
  minute: number;
}

export function isValidDepartureTime(value: string) {
  return /^(?:[01]\d|2[0-3]):[0-5]\d$/.test(value);
}

export function normalizeWeekdays(values: number[]) {
  return [...new Set(values.filter((value) => Number.isInteger(value) && value >= 0 && value <= 6))]
    .sort((left, right) => left - right);
}

export function formatWeekdays(values: number[]) {
  const days = normalizeWeekdays(values);
  if (days.length === 7) return 'כל יום';
  if (days.join(',') === '0,1,2,3,4') return 'א׳–ה׳';
  return days.map((day) => weekdayLabels[day]).join(', ');
}

export function israelWeekday(date = new Date()) {
  const parts = israelParts(date);
  return new Date(Date.UTC(parts.year, parts.month - 1, parts.day)).getUTCDay();
}

export function formatIsraelTime(date = new Date()) {
  const parts = israelParts(date);
  return `${String(parts.hour).padStart(2, '0')}:${String(parts.minute).padStart(2, '0')}`;
}

export function nextIsraeliOccurrence(weekdays: number[], departureTime: string, from = new Date()) {
  const days = normalizeWeekdays(weekdays);
  if (!days.length || !isValidDepartureTime(departureTime)) return undefined;
  const current = israelParts(from);
  const [hour, minute] = departureTime.split(':').map(Number);
  const baseDate = Date.UTC(current.year, current.month - 1, current.day);

  for (let offset = 0; offset <= 7; offset += 1) {
    const candidateDate = new Date(baseDate + offset * 86_400_000);
    if (!days.includes(candidateDate.getUTCDay())) continue;
    const candidate = israelWallTimeToInstant(
      candidateDate.getUTCFullYear(),
      candidateDate.getUTCMonth() + 1,
      candidateDate.getUTCDate(),
      hour,
      minute,
    );
    if (candidate.getTime() > from.getTime()) return candidate;
  }
  return undefined;
}

export function weeklyReminderSlots(weekdays: number[], departureTime: string, leadMinutes = 15) {
  const days = normalizeWeekdays(weekdays);
  if (!days.length || !isValidDepartureTime(departureTime) || leadMinutes < 0) return [];
  const [hour, minute] = departureTime.split(':').map(Number);
  const weekMinutes = 7 * 24 * 60;
  return days.map((weekday) => {
    const reminderMinute = (weekday * 24 * 60 + hour * 60 + minute - leadMinutes + weekMinutes) % weekMinutes;
    return {
      weekday: Math.floor(reminderMinute / (24 * 60)),
      hour: Math.floor((reminderMinute % (24 * 60)) / 60),
      minute: reminderMinute % 60,
    };
  });
}

export function israelWallTimeToInstant(year: number, month: number, day: number, hour: number, minute: number) {
  const wallTime = Date.UTC(year, month - 1, day, hour, minute);
  let candidate = wallTime;
  for (let pass = 0; pass < 3; pass += 1) {
    const represented = israelParts(new Date(candidate));
    const representedWallTime = Date.UTC(
      represented.year,
      represented.month - 1,
      represented.day,
      represented.hour,
      represented.minute,
    );
    candidate -= representedWallTime - wallTime;
  }
  return new Date(candidate);
}

export function israelParts(date: Date): IsraelDateParts {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: ISRAEL_TIME_ZONE,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).formatToParts(date);
  const values = Object.fromEntries(parts.map((part) => [part.type, part.value]));
  return {
    year: Number(values.year),
    month: Number(values.month),
    day: Number(values.day),
    hour: Number(values.hour),
    minute: Number(values.minute),
  };
}
