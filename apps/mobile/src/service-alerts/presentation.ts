import type {
  OfficialServiceAlertKind,
  OfficialServiceAlertNotice,
} from '@derech/contracts';

export type OfficialServiceAlertTone = 'danger' | 'warning' | 'information';

export interface OfficialServiceAlertPresentation {
  statusLabel: string;
  tone: OfficialServiceAlertTone;
  safetyNote?: string;
}

const statusCopy: Record<OfficialServiceAlertKind, string> = {
  trip_cancelled: 'ביטול רשמי לנסיעה',
  stop_change: 'שינוי רשמי בתחנה',
  route_change: 'שינוי רשמי במסלול',
  delay: 'עיכוב משמעותי רשמי',
  service_change: 'שינוי רשמי בשירות',
  notice: 'הודעת שירות רשמית',
};

const priority: Record<OfficialServiceAlertKind, number> = {
  trip_cancelled: 0,
  stop_change: 1,
  route_change: 2,
  delay: 3,
  service_change: 4,
  notice: 5,
};

export function visibleOfficialServiceAlerts(
  notices: OfficialServiceAlertNotice[] | undefined,
  now = new Date(),
): OfficialServiceAlertNotice[] {
  const nowMs = now.getTime();
  if (!Number.isFinite(nowMs)) return [];
  return (notices ?? [])
    .filter((notice) => {
      const startsAt = Date.parse(notice.startsAt);
      const endsAt = Date.parse(notice.endsAt);
      return Number.isFinite(startsAt)
        && Number.isFinite(endsAt)
        && startsAt <= nowMs
        && nowMs < endsAt;
    })
    .sort((left, right) => (
      priority[left.kind] - priority[right.kind]
      || left.id.localeCompare(right.id)
    ));
}

export function officialServiceAlertPresentation(
  notice: OfficialServiceAlertNotice,
): OfficialServiceAlertPresentation {
  if (notice.exactTripCancellation) {
    return {
      statusLabel: 'ביטול רשמי לנסיעה הזו',
      tone: 'danger',
      safetyNote: 'הביטול תואם למזהה הרשמי של הנסיעה.',
    };
  }
  return {
    statusLabel: statusCopy[notice.kind],
    tone: notice.kind === 'notice' ? 'information' : 'warning',
    safetyNote: notice.kind === 'service_change'
      ? 'ההודעה נוגעת לשירות, אך אינה מוכיחה שהנסיעה המסוימת בוטלה.'
      : undefined,
  };
}
