export const NOTIFICATION_KIND = {
  journeyPoint: 'journey_point',
  activeJourney: 'active_journey',
  savedJourney: 'saved_journey',
} as const;

const APP_SCHEME = 'derech';
const HOME_PATH = '/(tabs)/(home)';
const REPORT_PATH = '/(tabs)/(report)';
const ACTIVE_TRIP_PATH = '/active-trip';
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const CONTROL_CHARACTER_PATTERN = /[\u0000-\u001f\u007f]/;

export type NotificationDestination =
  | { pathname: typeof REPORT_PATH; params: { journeyPointId: string } }
  | { pathname: typeof ACTIVE_TRIP_PATH; params: { id: string } }
  | { pathname: typeof HOME_PATH; params: { savedJourneyRef: string } };

export function journeyPointNotificationUrl(journeyPointId: string) {
  return appUrl(REPORT_PATH, 'journeyPointId', requiredIdentifier(journeyPointId, 3, 128));
}

export function activeJourneyNotificationUrl(itineraryId: string) {
  return appUrl(ACTIVE_TRIP_PATH, 'id', requiredIdentifier(itineraryId, 1, 128));
}

export function savedJourneyNotificationUrl(notificationReference: string) {
  return appUrl(
    HOME_PATH,
    'savedJourneyRef',
    requiredNotificationReference(notificationReference),
  );
}

export function savedJourneyReminderContent(notificationReference: string) {
  const reference = requiredNotificationReference(notificationReference);
  return {
    title: 'דרך · תזכורת לנסיעה קבועה',
    body: 'כדאי לפתוח את האפליקציה ולבדוק את המסלול והעדכונים לפני היציאה.',
    data: {
      kind: NOTIFICATION_KIND.savedJourney,
      savedJourneyRef: reference,
      url: savedJourneyNotificationUrl(reference),
    },
  } as const;
}

export function validSavedJourneyNotificationReference(value: unknown): value is string {
  return typeof value === 'string' && UUID_PATTERN.test(value);
}

export function notificationDestination(data: unknown): NotificationDestination | undefined {
  if (!isRecord(data)) return undefined;
  if (data.kind === NOTIFICATION_KIND.journeyPoint) {
    const journeyPointId = optionalIdentifier(data.journeyPointId, 3, 128);
    return journeyPointId
      ? { pathname: REPORT_PATH, params: { journeyPointId } }
      : undefined;
  }
  if (data.kind === NOTIFICATION_KIND.activeJourney) {
    const itineraryId = optionalIdentifier(data.itineraryId, 1, 128);
    return itineraryId
      ? { pathname: ACTIVE_TRIP_PATH, params: { id: itineraryId } }
      : undefined;
  }
  if (data.kind === NOTIFICATION_KIND.savedJourney) {
    const savedJourneyRef = data.savedJourneyRef;
    return validSavedJourneyNotificationReference(savedJourneyRef)
      ? { pathname: HOME_PATH, params: { savedJourneyRef } }
      : undefined;
  }
  return undefined;
}

export function safeIncomingAppPath(path: string) {
  if (typeof path !== 'string' || path.length > 512) return HOME_PATH;
  try {
    const url = new URL(path, `${APP_SCHEME}:///`);
    if (url.protocol !== `${APP_SCHEME}:` || url.hostname || url.hash) return HOME_PATH;
    if (url.pathname === '/' && !url.search) return HOME_PATH;

    if (url.pathname === REPORT_PATH && hasOnlyQuery(url, 'journeyPointId')) {
      const destination = notificationDestination({
        kind: NOTIFICATION_KIND.journeyPoint,
        journeyPointId: url.searchParams.get('journeyPointId'),
      });
      return destination ? destinationPath(destination) : HOME_PATH;
    }
    if (url.pathname === ACTIVE_TRIP_PATH && hasOnlyQuery(url, 'id')) {
      const destination = notificationDestination({
        kind: NOTIFICATION_KIND.activeJourney,
        itineraryId: url.searchParams.get('id'),
      });
      return destination ? destinationPath(destination) : HOME_PATH;
    }
    if (url.pathname === HOME_PATH && hasOnlyQuery(url, 'savedJourneyRef')) {
      const destination = notificationDestination({
        kind: NOTIFICATION_KIND.savedJourney,
        savedJourneyRef: url.searchParams.get('savedJourneyRef'),
      });
      return destination ? destinationPath(destination) : HOME_PATH;
    }
  } catch {
    return HOME_PATH;
  }
  return HOME_PATH;
}

function destinationPath(destination: NotificationDestination) {
  const entries = Object.entries(destination.params);
  const query = entries
    .map(([key, value]) => `${encodeURIComponent(key)}=${encodeURIComponent(value)}`)
    .join('&');
  return `${destination.pathname}?${query}`;
}

function appUrl(pathname: string, key: string, value: string) {
  return `${APP_SCHEME}:///${pathname.replace(/^\//, '')}?${encodeURIComponent(key)}=${encodeURIComponent(value)}`;
}

function hasOnlyQuery(url: URL, key: string) {
  return [...url.searchParams.keys()].length === 1 && url.searchParams.getAll(key).length === 1;
}

function requiredIdentifier(value: string, minimum: number, maximum: number) {
  const identifier = optionalIdentifier(value, minimum, maximum);
  if (!identifier) throw new Error('Invalid notification identifier');
  return identifier;
}

function requiredNotificationReference(value: string) {
  if (!validSavedJourneyNotificationReference(value)) {
    throw new Error('Invalid saved journey notification reference');
  }
  return value;
}

function optionalIdentifier(value: unknown, minimum: number, maximum: number) {
  if (typeof value !== 'string') return undefined;
  if (
    value.length < minimum
    || value.length > maximum
    || value.trim() !== value
    || CONTROL_CHARACTER_PATTERN.test(value)
  ) return undefined;
  return value;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}
