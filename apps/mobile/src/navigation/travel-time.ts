import { israelParts, israelWallTimeToInstant } from '../saved/journey-schedule';

export type TravelTimeMode = 'now' | 'depart_at' | 'arrive_by';

export const travelTimeModeOptions: { value: TravelTimeMode; label: string }[] = [
  { value: 'now', label: 'עכשיו' },
  { value: 'depart_at', label: 'יציאה בשעה' },
  { value: 'arrive_by', label: 'הגעה עד' },
];

export interface TravelTimeRequest {
  departureAt?: string;
  arriveBy?: boolean;
  error?: string;
}

export function initialTravelTime(now = new Date()) {
  const parts = israelParts(new Date(now.getTime() + 30 * 60_000));
  const roundedMinute = Math.ceil(parts.minute / 5) * 5;
  return israelWallTimeToInstant(parts.year, parts.month, parts.day, parts.hour, roundedMinute);
}

export function buildTravelTimeRequest(
  mode: TravelTimeMode,
  selectedTime: Date,
  now = new Date(),
): TravelTimeRequest {
  if (mode === 'now') return {};
  if (Number.isNaN(selectedTime.getTime())) return { error: 'יש לבחור תאריך ושעה תקינים' };
  if (selectedTime.getTime() < now.getTime() - 60_000) return { error: 'יש לבחור זמן עתידי' };
  if (selectedTime.getTime() > now.getTime() + 30 * 86_400_000) {
    return { error: 'אפשר לתכנן נסיעה עד 30 יום מראש' };
  }
  return {
    departureAt: selectedTime.toISOString(),
    arriveBy: mode === 'arrive_by',
  };
}

export function formatIsraelDateInput(date: Date) {
  const parts = israelParts(date);
  return `${parts.year}-${pad(parts.month)}-${pad(parts.day)}`;
}

export function formatIsraelTimeInput(date: Date) {
  const parts = israelParts(date);
  return `${pad(parts.hour)}:${pad(parts.minute)}`;
}

export function updateIsraelDate(date: Date, dateInput: string) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(dateInput);
  if (!match) return undefined;
  const current = israelParts(date);
  return validIsraelWallTime(
    Number(match[1]),
    Number(match[2]),
    Number(match[3]),
    current.hour,
    current.minute,
  );
}

export function updateIsraelTime(date: Date, timeInput: string) {
  const match = /^(\d{2}):(\d{2})$/.exec(timeInput);
  if (!match) return undefined;
  const current = israelParts(date);
  return validIsraelWallTime(
    current.year,
    current.month,
    current.day,
    Number(match[1]),
    Number(match[2]),
  );
}

function validIsraelWallTime(year: number, month: number, day: number, hour: number, minute: number) {
  if (month < 1 || month > 12 || hour < 0 || hour > 23 || minute < 0 || minute > 59) return undefined;
  const calendarDate = new Date(Date.UTC(year, month - 1, day));
  if (
    calendarDate.getUTCFullYear() !== year
    || calendarDate.getUTCMonth() + 1 !== month
    || calendarDate.getUTCDate() !== day
  ) return undefined;
  const instant = israelWallTimeToInstant(year, month, day, hour, minute);
  const represented = israelParts(instant);
  if (
    represented.year !== year
    || represented.month !== month
    || represented.day !== day
    || represented.hour !== hour
    || represented.minute !== minute
  ) return undefined;
  return instant;
}

function pad(value: number) {
  return String(value).padStart(2, '0');
}
