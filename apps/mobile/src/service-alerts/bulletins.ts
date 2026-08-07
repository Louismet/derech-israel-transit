import type { ServiceAlertBulletin, TransitMode } from '@derech/contracts';

export type ServiceAlertModeFilter = 'all' | Exclude<TransitMode, 'walk'>;

export const SERVICE_ALERT_CLIENT_MAX_AGE_MS = 2 * 60_000;

export const serviceAlertModeFilters: readonly {
  id: ServiceAlertModeFilter;
  label: string;
}[] = [
  { id: 'all', label: 'הכול' },
  { id: 'bus', label: 'אוטובוסים' },
  { id: 'rail', label: 'רכבת ישראל' },
  { id: 'light_rail', label: 'רכבת קלה' },
];

export function filterServiceAlertBulletins(
  alerts: ServiceAlertBulletin[],
  mode: ServiceAlertModeFilter,
  query: string,
) {
  const terms = query.trim().replace(/\s+/g, ' ').split(' ').filter(Boolean);
  return alerts.filter((alert) => {
    const modeMatches = mode === 'all'
      || alert.modes.length === 0
      || alert.modes.includes(mode);
    if (!modeMatches) return false;
    if (!terms.length) return true;
    const searchable = [
      alert.title,
      alert.description,
      ...alert.affectedRoutes.flatMap((route) => [route.lineLabel, route.operatorName]),
    ].join(' ');
    return terms.every((term) => searchable.includes(term));
  });
}

export function serviceAlertScopeLabel(alert: ServiceAlertBulletin) {
  if (alert.scope === 'network') return 'כלל רשת התחבורה';
  if (alert.scope === 'operator') return 'שירות של מפעיל';
  if (alert.scope === 'trip') {
    return alert.exactTripCancellationCount === 1
      ? 'נסיעה מסוימת אחת'
      : `${alert.exactTripCancellationCount} נסיעות מסוימות`;
  }
  const parts: string[] = [];
  if (alert.affectedRouteCount === 1) parts.push('קו אחד');
  else if (alert.affectedRouteCount > 1) parts.push(`${alert.affectedRouteCount} קווים`);
  if (alert.affectedStopCount === 1) parts.push('תחנה אחת');
  else if (alert.affectedStopCount > 1) parts.push(`${alert.affectedStopCount} תחנות`);
  return parts.join(' · ') || 'היקף מפורט בהודעה';
}

export function serviceAlertKindLabel(alert: ServiceAlertBulletin) {
  if (alert.kind === 'trip_cancelled') return 'ביטול רשמי לנסיעה מסוימת';
  if (alert.kind === 'stop_change') return 'שינוי תחנה';
  if (alert.kind === 'route_change') return 'שינוי מסלול';
  if (alert.kind === 'delay') return 'עיכוב משמעותי';
  if (alert.kind === 'service_change') return 'שינוי בשירות';
  return 'הודעה רשמית';
}

export function formatServiceAlertWindow(startsAt: string, endsAt: string) {
  const formatter = new Intl.DateTimeFormat('he-IL', {
    timeZone: 'Asia/Jerusalem',
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
  return `${formatter.format(new Date(startsAt))}–${formatter.format(new Date(endsAt))}`;
}

export function isFreshServiceAlertResponse(
  dataUpdatedAt: number,
  now = Date.now(),
) {
  const age = now - dataUpdatedAt;
  return dataUpdatedAt > 0 && age >= 0 && age <= SERVICE_ALERT_CLIENT_MAX_AGE_MS;
}
