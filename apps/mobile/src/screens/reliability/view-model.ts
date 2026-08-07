import type {
  AreaIssuePattern,
  NearbyPoint,
  SourceCapability,
  TransitMode,
} from '@derech/contracts';

export interface NearbyRouteOption {
  routeId: string;
  line: string;
  mode: Exclude<TransitMode, 'walk'>;
}

export type SourceStatusTone = 'positive' | 'warning' | 'danger' | 'neutral';

export interface SourceCapabilityPresentation {
  statusLabel: string;
  statusTone: SourceStatusTone;
  availableLabel: string;
  explanation: string;
}

export interface AreaIssuePresentation {
  locationLabel: string;
  scopeLabel: string;
  networkLabel: string;
  statusLabel: string;
}

interface SourceCapabilityContext {
  fixtureMode?: boolean;
  liveStatusUnavailable?: boolean;
}

export function nearbyRouteOptions(points: NearbyPoint[] | undefined): NearbyRouteOption[] {
  const routes = new Map<string, NearbyRouteOption>();
  for (const arrival of points?.flatMap((point) => point.arrivals) ?? []) {
    if (!arrival.routeId || routes.has(arrival.routeId)) continue;
    routes.set(arrival.routeId, {
      routeId: arrival.routeId,
      line: arrival.line,
      mode: arrival.mode,
    });
  }
  return [...routes.values()];
}

export function describeAreaIssue(area: AreaIssuePattern): AreaIssuePresentation {
  const stopNames = area.stopNames ?? [];
  const routeLabels = area.routeLabels ?? [];
  const operatorNames = area.operatorNames ?? [];

  return {
    locationLabel: stopNames.length
      ? stopNames.join(' · ')
      : `${area.stopCount} תחנות באזור`,
    scopeLabel: `${area.corroboratedIncidents} ${area.corroboratedIncidents === 1 ? 'אירוע מאושר' : 'אירועים מאושרים'} · ${area.stopCount} ${area.stopCount === 1 ? 'תחנה' : 'תחנות'} · ${area.routeCount} ${area.routeCount === 1 ? 'קו' : 'קווים'}`,
    networkLabel: [
      routeLabels.length ? `קווים: ${routeLabels.join(', ')}` : undefined,
      operatorNames.length ? `מפעילים: ${operatorNames.join(', ')}` : undefined,
    ].filter(Boolean).join(' · '),
    statusLabel: area.measurementStatus === 'eligible' ? 'דפוס אזורי מאומת' : 'עדיין בלמידה',
  };
}

export function describeSourceCapability(
  source: SourceCapability,
  context: SourceCapabilityContext = {},
): SourceCapabilityPresentation {
  const { fixtureMode = false, liveStatusUnavailable = false } = context;
  const hasLiveCapability = source.positions || source.tripUpdates;
  let statusLabel = 'לוחות זמנים בלבד';
  let statusTone: SourceStatusTone = 'neutral';
  let explanation = source.note ?? 'לא פורסם מקור זמן אמת שניתן להציג באפליקציה.';

  if (source.feedHealth === 'healthy' && hasLiveCapability) {
    statusLabel = 'מידע חי פעיל';
    statusTone = 'positive';
    explanation = 'השרת מקבל כרגע עדכון רשמי שניתן לקשר לנסיעות.';
  } else if (source.feedHealth === 'delayed' && hasLiveCapability) {
    statusLabel = 'המידע החי מתעכב';
    statusTone = 'warning';
    explanation = 'העדכון הרשמי ישן מהרגיל; האפליקציה לא תציג אותו כמידע חי טרי.';
  } else if (source.feedHealth === 'outage' && hasLiveCapability) {
    statusLabel = 'מקור הזמן האמיתי בתקלה';
    statusTone = 'danger';
    explanation = 'תקלה במקור אינה ראיה לביטול נסיעה.';
  } else if (source.feedHealth === 'unconfigured' && hasLiveCapability) {
    statusLabel = 'החיבור החי טרם הופעל';
    statusTone = 'warning';
    explanation = source.note ?? 'המקור נתמך, אך שרת הבטא עדיין אינו מחובר אליו.';
  }

  if (fixtureMode) {
    if (hasLiveCapability) statusLabel = 'חי — הדגמה';
    statusTone = 'neutral';
    explanation = source.note
      ? `${source.note}. הסטטוס במסך זה הוא הדגמה מקומית בלבד.`
      : 'הסטטוס במסך זה הוא הדגמה מקומית בלבד ואינו בדיקה של מקור רשמי פעיל.';
  } else if (liveStatusUnavailable) {
    statusLabel = 'אין מידע חי';
    statusTone = 'warning';
    explanation = 'אין כרגע אימות טרי למצב המקור. אין להסיק מכך שהשירות בוטל.';
  }

  const available = [
    source.schedules ? 'לוחות זמנים' : undefined,
    source.positions ? 'מיקום רכב' : undefined,
    source.tripUpdates ? 'זמני הגעה' : undefined,
    source.cancellations ? 'ביטולים רשמיים' : undefined,
    source.platforms ? 'רציפים' : undefined,
    source.accessibility ? 'נגישות' : undefined,
  ].filter((item): item is string => Boolean(item));

  return {
    statusLabel,
    statusTone,
    availableLabel: available.length
      ? `זמין: ${available.join(' · ')}`
      : `אין כרגע מידע זמין עבור ${sourceModeCopy[source.mode]}`,
    explanation,
  };
}

const sourceModeCopy: Record<Exclude<TransitMode, 'walk'>, string> = {
  bus: 'אוטובוסים',
  rail: 'רכבת ישראל',
  light_rail: 'רכבת קלה',
};
