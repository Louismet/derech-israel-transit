import type {
  IssuePatternSummary,
  JourneyPointDetail,
  Itinerary,
  ItineraryPreference,
  NearbyPoint,
  NavigationPlanResponse,
  OperatorReliabilitySummary,
  PlaceSearchItem,
  ReliabilitySummary,
  RouteSearchItem,
  RouteSearchResponse,
  ServiceAlertsResponse,
  SourceCapability,
  StopDeparturesResponse,
  StopSearchResponse,
  TransitDirectionId,
} from '@derech/contracts';

const now = new Date();
const at = (minutes: number) => new Date(now.getTime() + minutes * 60_000).toISOString();

export const fixturePlaces: PlaceSearchItem[] = [
  {
    id: 'google:fixture-azrieli',
    label: 'מרכז עזריאלי',
    address: 'דרך מנחם בגין 132, תל אביב–יפו',
    coordinate: { latitude: 32.0741, longitude: 34.7924 },
    primaryType: 'shopping_mall',
  },
  {
    id: 'google:fixture-jaffa',
    label: 'יפו העתיקה',
    address: 'כיכר קדומים, תל אביב–יפו',
    coordinate: { latitude: 32.0542, longitude: 34.7519 },
    primaryType: 'tourist_attraction',
  },
  {
    id: 'google:fixture-jerusalem-central',
    label: 'התחנה המרכזית ירושלים',
    address: 'רחוב יפו 224, ירושלים',
    coordinate: { latitude: 31.7891, longitude: 35.2031 },
    primaryType: 'transit_station',
  },
];

export const fixtureRoutes: RouteSearchItem[] = [
  {
    routeId: 'route-480',
    lineLabel: '480',
    longName: 'תל אביב–יפו — ירושלים',
    operatorId: 'egged',
    operatorName: 'אגד',
    mode: 'bus',
    destinations: ['ירושלים — התחנה המרכזית', 'תל אביב — מסוף ארלוזורוב'],
    color: '#2878C8',
  },
  {
    routeId: 'route-rail-haifa',
    lineLabel: 'רכבת',
    longName: 'מודיעין מרכז — נהריה',
    operatorId: 'israel-railways',
    operatorName: 'רכבת ישראל',
    mode: 'rail',
    destinations: ['נהריה', 'מודיעין מרכז'],
    color: '#6D3FD1',
  },
  {
    routeId: 'route-red-line',
    lineLabel: 'R1',
    longName: 'הקו האדום — בת ים עד פתח תקווה',
    operatorId: 'tevel',
    operatorName: 'תבל מטרו',
    mode: 'light_rail',
    destinations: ['בת ים', 'פתח תקווה מרכז'],
    color: '#D32F2F',
  },
];

export const fixtureServiceAlerts: ServiceAlertsResponse = {
  status: 'current',
  environment: 'demo',
  feedHealth: 'healthy',
  sourceLabel: 'תרחיש הדגמה מקומי · לא מידע רשמי פעיל',
  feedTimestamp: at(-1),
  generatedAt: at(0),
  totalActive: 3,
  truncated: false,
  alerts: [
    {
      id: 'fixture-rail-cancel',
      kind: 'trip_cancelled',
      cause: 'TECHNICAL_PROBLEM',
      effect: 'NO_SERVICE',
      title: 'תרחיש הדגמה: ביטול נסיעת רכבת מסוימת',
      description: 'הודעת הדגמה לבדיקת הצגת ביטול רשמי לנסיעה מסוימת. אין ביטול פעיל בשירות האמיתי.',
      startsAt: at(-12),
      endsAt: at(78),
      sourceLabel: 'תרחיש הדגמה מקומי · לא מידע רשמי פעיל',
      exactTripCancellation: true,
      scope: 'trip',
      modes: ['rail'],
      affectedRoutes: [fixtureRoutes[1]],
      affectedRouteCount: 1,
      affectedStopCount: 0,
      exactTripCancellationCount: 1,
    },
    {
      id: 'fixture-bus-change',
      kind: 'stop_change',
      cause: 'DEMONSTRATION',
      effect: 'STOP_MOVED',
      title: 'תרחיש הדגמה: תחנה זמנית בקו 480',
      description: 'הודעת הדגמה לבדיקת שינוי תחנה. פרטי התחנה הפעילה יופיעו כאן מתוך ההודעה הרשמית.',
      startsAt: at(-30),
      endsAt: at(180),
      sourceLabel: 'תרחיש הדגמה מקומי · לא מידע רשמי פעיל',
      exactTripCancellation: false,
      scope: 'stop',
      modes: ['bus'],
      affectedRoutes: [fixtureRoutes[0]],
      affectedRouteCount: 1,
      affectedStopCount: 2,
      exactTripCancellationCount: 0,
    },
    {
      id: 'fixture-light-rail-change',
      kind: 'route_change',
      cause: 'CONSTRUCTION',
      effect: 'DETOUR',
      title: 'תרחיש הדגמה: שינוי זמני בקו האדום',
      description: 'הודעת הדגמה לבדיקת שינוי מסלול ברכבת הקלה. אין שינוי פעיל בשירות האמיתי.',
      startsAt: at(-20),
      endsAt: at(240),
      sourceLabel: 'תרחיש הדגמה מקומי · לא מידע רשמי פעיל',
      exactTripCancellation: false,
      scope: 'route',
      modes: ['light_rail'],
      affectedRoutes: [fixtureRoutes[2]],
      affectedRouteCount: 1,
      affectedStopCount: 0,
      exactTripCancellationCount: 0,
    },
  ],
};

export function fixtureRouteSearch(query: string): RouteSearchResponse {
  const normalized = query.trim().replace(/\s+/g, ' ');
  const terms = normalized.split(' ').filter(Boolean);
  return {
    query: normalized,
    results: fixtureRoutes.filter((route) => {
      const searchable = [
        route.lineLabel,
        route.longName,
        route.operatorName,
        ...route.destinations,
      ].filter(Boolean).join(' ');
      return terms.every((term) => searchable.includes(term));
    }),
    attribution: 'נתוני הדגמה מקומיים',
    generatedAt: new Date().toISOString(),
  };
}

export const fixtureNearby: NearbyPoint[] = [
  {
    id: 'stop-arlozorov-terminal',
    name: 'מסוף ארלוזורוב',
    secondaryName: 'תל אביב–יפו',
    coordinate: { latitude: 32.0838, longitude: 34.7967 },
    kind: 'stop',
    distanceMeters: 180,
    modes: ['bus'],
    arrivals: [
      {
        id: 'arrival-480', journeyPointId: 'jp-480-01', routeId: 'route-480', mode: 'bus', line: '480',
        destination: 'ירושלים — התחנה המרכזית', scheduledAt: at(4), expectedAt: at(6),
        minutes: 6, status: 'live', feedHealth: 'healthy',
        sourceLabel: 'מיקום רכב ממשרד התחבורה', observedAt: at(0), crowding: 'standing',
        confidence: 0.94,
        communityEvidence: [{
          type: 'completely_full', reportCount: 1, supporterCount: 3,
          disagreementCount: 0, agreementStatus: 'supported',
          occurredAt: at(-1), expiresAt: at(19),
        }],
      },
      {
        id: 'arrival-66', journeyPointId: 'jp-66-02', routeId: 'route-66', mode: 'bus', line: '66',
        destination: 'פתח תקווה', scheduledAt: at(12), expectedAt: at(12), minutes: 12,
        status: 'scheduled_only', feedHealth: 'healthy', sourceLabel: 'לוח זמנים — אין אות חי',
        crowding: 'unknown',
        officialServiceAlerts: [{
          id: 'fixture-service-change-66',
          kind: 'service_change',
          cause: 'OTHER_CAUSE',
          effect: 'MODIFIED_SERVICE',
          title: 'תרחיש הדגמה: שינוי זמני בשירות',
          description: 'הודעה כללית לקו לצורך בדיקת הממשק. זו אינה הודעה רשמית פעילה.',
          startsAt: at(-5),
          endsAt: at(90),
          sourceLabel: 'תרחיש הדגמה מקומי · לא מידע רשמי פעיל',
          exactTripCancellation: false,
        }],
        communityEvidence: [{
          type: 'wrong_prediction', reportCount: 1, supporterCount: 1,
          disagreementCount: 0, agreementStatus: 'awaiting',
          occurredAt: at(7), expiresAt: at(37),
        }],
        riskAdvisory: {
          status: 'higher_risk', riskLevel: 'elevated',
          message: 'דפוס היסטורי מאומת מצביע על סיכון גבוה מהרגיל לנסיעה הזו. זו אינה הודעת ביטול; מומלץ לבדוק מידע חי לפני היציאה.',
          sourceLabel: 'מודל היסטורי מבוקר', modelVersion: '1.0.0', sourceCutoffAt: at(-2),
          exactEvidenceCount: 12, routeEvidenceCount: 286,
        },
      },
    ],
  },
  {
    id: 'station-savidor-center',
    name: 'תל אביב סבידור מרכז',
    secondaryName: 'רכבת ישראל',
    coordinate: { latitude: 32.0834, longitude: 34.7982 },
    kind: 'station',
    distanceMeters: 320,
    modes: ['rail'],
    arrivals: [
      {
        id: 'arrival-rail-haifa', journeyPointId: 'jp-rail-31', routeId: 'route-rail-haifa', mode: 'rail', line: 'רכבת',
        destination: 'נהריה', scheduledAt: at(9), expectedAt: at(11), minutes: 11,
        status: 'live', feedHealth: 'healthy', sourceLabel: 'עדכון רכבת ישראל',
        observedAt: at(-1), platform: '2', confidence: 0.97,
      },
    ],
  },
  {
    id: 'station-yehudit-red',
    name: 'יהודית',
    secondaryName: 'הקו האדום',
    coordinate: { latitude: 32.0829, longitude: 34.7957 },
    kind: 'station',
    distanceMeters: 390,
    modes: ['light_rail'],
    arrivals: [
      {
        id: 'arrival-red-upcoming', journeyPointId: 'jp-red-upcoming', routeId: 'route-red-line', mode: 'light_rail', line: 'R1',
        destination: 'פתח תקווה מרכז', scheduledAt: at(18), expectedAt: at(18), minutes: 18,
        status: 'data_unavailable', feedHealth: 'unsupported',
        sourceLabel: 'לוח זמנים — מקור חי אינו זמין',
      },
    ],
  },
];

export function fixtureStopDeparturesFor(pointId: string): StopDeparturesResponse | undefined {
  const point = fixtureNearby.find((candidate) => candidate.id === pointId);
  if (!point) return undefined;
  return {
    point: {
      id: point.id,
      name: point.name,
      secondaryName: point.secondaryName,
      coordinate: point.coordinate,
      kind: point.kind,
      modes: point.modes,
    },
    arrivals: point.arrivals,
    generatedAt: new Date().toISOString(),
  };
}

export function fixtureStopSearch(query: string): StopSearchResponse {
  const normalized = query.trim().replace(/\s+/g, ' ');
  const terms = normalized ? normalized.split(' ') : [];
  return {
    query: normalized,
    results: fixtureNearby
      .filter((point) => {
        const searchable = [point.id, point.name, point.secondaryName]
          .filter(Boolean)
          .join(' ');
        return terms.length > 0 && terms.every((term) => searchable.includes(term));
      })
      .map((point) => ({
        id: point.id,
        name: point.name,
        secondaryName: point.secondaryName,
        coordinate: point.coordinate,
        kind: point.kind,
        modes: point.modes,
      })),
    attribution: 'נתוני הדגמה מקומיים',
    generatedAt: new Date().toISOString(),
  };
}

export function fixtureJourneyPointFor(journeyPointId: string): JourneyPointDetail | undefined {
  if (journeyPointId === 'jp-red-11') {
    return {
      point: {
        id: 'station-yehudit-red',
        name: 'יהודית',
        secondaryName: 'הקו האדום',
        coordinate: { latitude: 32.0829, longitude: 34.7957 },
        kind: 'station',
      },
      arrival: {
        id: 'arrival-red-active', journeyPointId, routeId: 'route-red-line', mode: 'light_rail', line: 'R1',
        destination: 'בת ים', scheduledAt: at(11), expectedAt: at(11), minutes: 11,
        status: 'data_unavailable', feedHealth: 'unsupported',
        sourceLabel: 'לוח זמנים — מקור חי אינו זמין',
        officialServiceAlerts: [{
          id: 'fixture-red-line-change',
          kind: 'route_change',
          cause: 'CONSTRUCTION',
          effect: 'DETOUR',
          title: 'תרחיש הדגמה: שינוי זמני במסלול',
          description: 'הודעה מדומה לבדיקת הצגת התראה רשמית במסלול. אין שינוי פעיל בשירות.',
          startsAt: at(-5),
          endsAt: at(90),
          sourceLabel: 'תרחיש הדגמה מקומי · לא מידע רשמי פעיל',
          exactTripCancellation: false,
        }],
        communityEvidence: [{
          type: 'accessibility_problem', reportCount: 1, supporterCount: 3,
          disagreementCount: 0, agreementStatus: 'supported',
          occurredAt: at(-1), expiresAt: at(29),
        }],
      },
    };
  }
  for (const point of fixtureNearby) {
    const arrival = point.arrivals.find((candidate) => (
      candidate.journeyPointId === journeyPointId
    ));
    if (arrival) {
      return {
        point: {
          id: point.id,
          name: point.name,
          secondaryName: point.secondaryName,
          coordinate: point.coordinate,
          kind: point.kind,
        },
        arrival,
      };
    }
  }
  return undefined;
}

export const fixturePlan: NavigationPlanResponse = {
  generatedAt: at(0),
  sourceHealth: 'healthy',
  itineraries: [
    {
      id: 'route-recommended', label: 'recommended', departureAt: at(3), arrivalAt: at(34),
      highlights: ['recommended'], durationMinutes: 31, walkingMinutes: 7, transfers: 1,
      transferRisk: 'medium', minimumTransferSlackMinutes: 3,
      transferMargins: [{
        fromLegId: 'leg-red-1', toLegId: 'leg-bus-1', availableMinutes: 6,
        walkingMinutes: 0, safetyBufferMinutes: 3, slackMinutes: 3, risk: 'medium',
      }],
      reason: 'האיזון הטוב ביותר בין זמן, הליכה והחלפות',
      legs: [
        {
          id: 'leg-walk-1', mode: 'walk', from: 'המיקום שלך', to: 'תחנת יהודית',
          departureAt: at(3), arrivalAt: at(9), durationMinutes: 6, walkingMeters: 430,
          status: 'scheduled_only', instruction: 'לכו 430 מטר לכניסה B של תחנת יהודית',
          steps: [
            {
              instruction: 'צאו לכיוון רחוב הארבעה',
              distanceMeters: 140,
              coordinate: { latitude: 32.0818, longitude: 34.7958 },
            },
            {
              instruction: 'פנו ימינה אל דרך מנחם בגין',
              distanceMeters: 210,
              coordinate: { latitude: 32.0789, longitude: 34.7936 },
            },
            {
              instruction: 'המשיכו לכניסה B של תחנת יהודית',
              distanceMeters: 80,
              coordinate: { latitude: 32.0768, longitude: 34.7921 },
            },
          ],
          geometry: [
            { latitude: 32.0835, longitude: 34.7970 },
            { latitude: 32.0768, longitude: 34.7921 },
          ],
        },
        {
          id: 'leg-red-1', journeyPointId: 'jp-red-11', mode: 'light_rail', line: 'R1', color: '#D32F2F', from: 'יהודית',
          to: 'אליפלט', direction: 'בת ים', departureAt: at(11), arrivalAt: at(23),
          durationMinutes: 12, status: 'scheduled_only', instruction: 'עלו על הקו האדום לכיוון בת ים',
          stops: [
            { id: 'red-yehudit', name: 'יהודית', platform: '2' },
            { id: 'red-carlebach', name: 'קרליבך' },
            { id: 'red-allenby', name: 'אלנבי' },
            { id: 'red-elifelet', name: 'אליפלט' },
          ],
          geometry: [
            { latitude: 32.0768, longitude: 34.7921 },
            { latitude: 32.0618, longitude: 34.7680 },
          ],
        },
        {
          id: 'leg-bus-1', mode: 'bus', line: '44', color: '#2878C8', from: 'אליפלט',
          to: 'יפו העתיקה', direction: 'מסוף כרמלית', departureAt: at(29), arrivalAt: at(34),
          durationMinutes: 5, status: 'live', instruction: 'עלו על קו 44 ורדו אחרי 4 תחנות',
          stops: [
            { id: 'bus-elifelet', name: 'תחנת אליפלט' },
            { id: 'bus-shalma', name: 'דרך שלמה / אליפלט' },
            { id: 'bus-flea-market', name: 'שוק הפשפשים' },
            { id: 'bus-clock-tower', name: 'כיכר השעון' },
            { id: 'bus-old-jaffa', name: 'יפו העתיקה' },
          ],
          geometry: [
            { latitude: 32.0618, longitude: 34.7680 },
            { latitude: 32.0542, longitude: 34.7519 },
          ],
        },
      ],
    },
    {
      id: 'route-fewer-transfers', label: 'fewest_transfers', departureAt: at(7), arrivalAt: at(42),
      highlights: ['fewest_transfers'], durationMinutes: 35, walkingMinutes: 9, transfers: 0,
      transferRisk: 'low', reason: 'קו אחד בלבד — פחות סיכון להחמצת החלפה',
      legs: [
        {
          id: 'leg-walk-2', mode: 'walk', from: 'המיקום שלך', to: 'דרך בגין / החשמונאים',
          departureAt: at(7), arrivalAt: at(16), durationMinutes: 9, walkingMeters: 650,
          status: 'scheduled_only', instruction: 'לכו 650 מטר לתחנה בדרך בגין',
          geometry: [
            { latitude: 32.0835, longitude: 34.7970 },
            { latitude: 32.0709, longitude: 34.7863 },
          ],
        },
        {
          id: 'leg-bus-2', mode: 'bus', line: '18', color: '#2878C8',
          from: 'דרך בגין / החשמונאים', to: 'יפו העתיקה', direction: 'מסוף וולפסון',
          departureAt: at(18), arrivalAt: at(42), durationMinutes: 24, status: 'confirmed',
          instruction: 'עלו על קו 18; נוסעים אישרו שהגיע',
          geometry: [
            { latitude: 32.0709, longitude: 34.7863 },
            { latitude: 32.0542, longitude: 34.7519 },
          ],
        },
      ],
    },
    {
      id: 'route-fastest', label: 'fastest', highlights: ['fastest'], departureAt: at(4), arrivalAt: at(34),
      durationMinutes: 30, walkingMinutes: 5, transfers: 2, transferRisk: 'medium',
      minimumTransferSlackMinutes: 2,
      transferMargins: [
        {
          fromLegId: 'leg-red-fast', toLegId: 'leg-bus-fast-1', availableMinutes: 5,
          walkingMinutes: 0, safetyBufferMinutes: 3, slackMinutes: 2, risk: 'medium',
        },
        {
          fromLegId: 'leg-bus-fast-1', toLegId: 'leg-bus-fast-2', availableMinutes: 5,
          walkingMinutes: 0, safetyBufferMinutes: 3, slackMinutes: 2, risk: 'medium',
        },
      ],
      reason: 'זמן הנסיעה הקצר ביותר מבין החלופות',
      legs: [
        {
          id: 'leg-walk-fast', mode: 'walk', from: 'המיקום שלך', to: 'תחנת יהודית',
          departureAt: at(4), arrivalAt: at(9), durationMinutes: 5, walkingMeters: 380,
          status: 'scheduled_only', instruction: 'לכו 380 מטר לתחנת יהודית',
          geometry: [
            { latitude: 32.0835, longitude: 34.7970 },
            { latitude: 32.0768, longitude: 34.7921 },
          ],
        },
        {
          id: 'leg-red-fast', mode: 'light_rail', line: 'R1', color: '#D32F2F', from: 'יהודית', to: 'אליפלט',
          direction: 'בת ים', departureAt: at(10), arrivalAt: at(18), durationMinutes: 8,
          status: 'scheduled_only', instruction: 'עלו על הקו האדום לכיוון בת ים',
        },
        {
          id: 'leg-bus-fast-1', mode: 'bus', line: '44', from: 'אליפלט', to: 'שוק הפשפשים',
          departureAt: at(23), arrivalAt: at(27), durationMinutes: 4, status: 'live',
          instruction: 'עלו על קו 44 עד שוק הפשפשים',
        },
        {
          id: 'leg-bus-fast-2', mode: 'bus', line: '10', from: 'שוק הפשפשים', to: 'יפו העתיקה',
          departureAt: at(32), arrivalAt: at(34), durationMinutes: 2, status: 'scheduled_only',
          instruction: 'החליפו לקו 10 עד יפו העתיקה',
        },
      ],
    },
    {
      id: 'route-least-walking', label: 'least_walking', highlights: ['least_walking'], departureAt: at(5), arrivalAt: at(45),
      durationMinutes: 40, walkingMinutes: 2, transfers: 1, transferRisk: 'medium',
      minimumTransferSlackMinutes: 3,
      transferMargins: [{
        fromLegId: 'leg-bus-short-1', toLegId: 'leg-bus-short-2', availableMinutes: 6,
        walkingMinutes: 0, safetyBufferMinutes: 3, slackMinutes: 3, risk: 'medium',
      }],
      reason: 'מרחק ההליכה הקצר ביותר מבין החלופות',
      legs: [
        {
          id: 'leg-walk-short', mode: 'walk', from: 'המיקום שלך', to: 'דרך נמיר',
          departureAt: at(5), arrivalAt: at(7), durationMinutes: 2, walkingMeters: 130,
          status: 'scheduled_only', instruction: 'לכו 130 מטר לתחנה בדרך נמיר',
        },
        {
          id: 'leg-bus-short-1', mode: 'bus', line: '70', from: 'דרך נמיר', to: 'המסגר',
          departureAt: at(8), arrivalAt: at(24), durationMinutes: 16, status: 'live',
          instruction: 'עלו על קו 70 לכיוון התחנה המרכזית',
        },
        {
          id: 'leg-bus-short-2', mode: 'bus', line: '46', from: 'המסגר', to: 'יפו העתיקה',
          departureAt: at(30), arrivalAt: at(45), durationMinutes: 15, status: 'scheduled_only',
          instruction: 'החליפו לקו 46 עד יפו העתיקה',
        },
      ],
    },
    {
      id: 'route-accessible', label: 'accessible', highlights: ['accessible'], departureAt: at(6), arrivalAt: at(46),
      durationMinutes: 40, walkingMinutes: 6, transfers: 0, accessibilityScore: 0.93,
      transferRisk: 'low', reason: 'ציון הנגישות היחסי הגבוה ביותר בנתוני המסלול',
      legs: [
        {
          id: 'leg-walk-accessible', mode: 'walk', from: 'המיקום שלך', to: 'מסוף ארלוזורוב',
          departureAt: at(6), arrivalAt: at(12), durationMinutes: 6, walkingMeters: 320,
          status: 'scheduled_only', instruction: 'לכו בדרך ללא מדרגות למסוף ארלוזורוב',
        },
        {
          id: 'leg-bus-accessible', mode: 'bus', line: '10', from: 'מסוף ארלוזורוב', to: 'יפו העתיקה',
          departureAt: at(14), arrivalAt: at(46), durationMinutes: 32, status: 'scheduled_only',
          instruction: 'עלו על קו 10 עם נתון עלייה נגישה',
        },
      ],
    },
  ],
};

export function fixturePlanFor(
  departureAt?: string,
  preference?: ItineraryPreference,
  accessible = false,
  arriveBy = false,
): NavigationPlanResponse {
  const available = accessible || preference === 'accessible'
    ? fixturePlan.itineraries
    : fixturePlan.itineraries.filter((itinerary) => itinerary.id !== 'route-accessible');
  const itineraries = preference
    ? orderFixtureItineraries(available, preference)
    : available;
  if (!departureAt) return { ...fixturePlan, itineraries };
  const target = new Date(departureAt);
  const availableBoundary = arriveBy
    ? Math.max(...available.map((itinerary) => new Date(itinerary.arrivalAt).getTime()))
    : Math.min(...available.map((itinerary) => new Date(itinerary.departureAt).getTime()));
  if (Number.isNaN(target.getTime()) || !Number.isFinite(availableBoundary)) {
    return { ...fixturePlan, itineraries };
  }
  const shift = target.getTime() - availableBoundary;
  const shifted = (value: string) => new Date(new Date(value).getTime() + shift).toISOString();
  return {
    ...fixturePlan,
    generatedAt: new Date().toISOString(),
    itineraries: itineraries.map((itinerary) => ({
      ...itinerary,
      departureAt: shifted(itinerary.departureAt),
      arrivalAt: shifted(itinerary.arrivalAt),
      legs: itinerary.legs.map((leg) => ({
        ...leg,
        departureAt: shifted(leg.departureAt),
        arrivalAt: shifted(leg.arrivalAt),
      })),
    })),
  };
}

function orderFixtureItineraries(
  itineraries: Itinerary[],
  preference: ItineraryPreference,
) {
  const score = (itinerary: Itinerary) => {
    if (itinerary.highlights?.includes(preference)) return -1_000_000;
    if (preference === 'fastest') return itinerary.durationMinutes;
    if (preference === 'fewest_transfers') return itinerary.transfers * 10_000 + itinerary.durationMinutes;
    if (preference === 'least_walking') return itinerary.walkingMinutes * 10_000 + itinerary.durationMinutes;
    if (preference === 'accessible') return -(itinerary.accessibilityScore ?? -1) * 10_000 + itinerary.durationMinutes;
    return itinerary.durationMinutes + itinerary.transfers * 8 + itinerary.walkingMinutes * 0.5;
  };
  return [...itineraries].sort((left, right) => score(left) - score(right));
}

export const fixtureReliability: ReliabilitySummary = {
  lineId: 'route-480', lineLabel: '480', operator: 'אגד', mode: 'bus',
  periodLabel: '28 הימים האחרונים', sampleSize: 1248, coveragePercent: 96.4,
  comparisonPeriodLabel: 'לעומת 28 הימים שקדמו להם',
  availableDirections: [
    { directionId: 0, label: 'ירושלים — התחנה המרכזית' },
    { directionId: 1, label: 'תל אביב — מסוף ארלוזורוב' },
  ],
  selectedDirectionId: null,
  metrics: [
    { label: 'נסיעות שנצפו', value: 94.1, unit: 'percent', trend: 1.2, trendDirection: 'higher_is_better' },
    { label: 'איחור חציוני', value: 4.2, unit: 'minutes', trend: 0.6, trendDirection: 'lower_is_better' },
    { label: 'מועמדות לרפאים', value: 17, unit: 'count' },
    { label: 'דיווחי עומס מלא', value: 23, unit: 'count' },
  ],
  delayDistribution: {
    sampleSize: 1104,
    measurementStatus: 'eligible',
    definition: 'חלוקה תיאורית של דרך, לא תקן רשמי. מבוססת רק על תצפיות רשמיות שבהן הרכב זוהה בתחנה.',
    buckets: [
      { id: 'early', label: 'הקדימה ביותר מדקה', count: 62, percent: 5.6 },
      { id: 'near_schedule', label: 'מדקה לפני עד 2 דקות אחרי', count: 376, percent: 34.1 },
      { id: 'delay_2_5', label: '2–5 דקות אחרי', count: 304, percent: 27.5 },
      { id: 'delay_5_10', label: '5–10 דקות אחרי', count: 224, percent: 20.3 },
      { id: 'delay_10_20', label: '10–20 דקות אחרי', count: 104, percent: 9.4 },
      { id: 'delay_over_20', label: 'יותר מ־20 דקות אחרי', count: 34, percent: 3.1 },
    ],
  },
  byHour: [
    { hour: 7, observedPercent: 96, medianDelayMinutes: 3.1 },
    { hour: 8, observedPercent: 91, medianDelayMinutes: 6.8 },
    { hour: 9, observedPercent: 93, medianDelayMinutes: 5.4 },
    { hour: 16, observedPercent: 95, medianDelayMinutes: 4.6 },
    { hour: 17, observedPercent: 89, medianDelayMinutes: 8.2 },
    { hour: 18, observedPercent: 90, medianDelayMinutes: 7.7 },
  ],
  byWeekday: [
    { weekday: 0, observedPercent: 95.4, medianDelayMinutes: 3.8, coveragePercent: 97.4, sampleSize: 196, measurementStatus: 'eligible' },
    { weekday: 1, observedPercent: 94.8, medianDelayMinutes: 4.1, coveragePercent: 96.5, sampleSize: 202, measurementStatus: 'eligible' },
    { weekday: 2, observedPercent: 93.2, medianDelayMinutes: 5.3, coveragePercent: 96.1, sampleSize: 204, measurementStatus: 'eligible' },
    { weekday: 3, observedPercent: 91.7, medianDelayMinutes: 6.2, coveragePercent: 95.5, sampleSize: 202, measurementStatus: 'eligible' },
    { weekday: 4, observedPercent: 94.6, medianDelayMinutes: 4.7, coveragePercent: 96.9, sampleSize: 196, measurementStatus: 'eligible' },
    { weekday: 5, observedPercent: 96.1, medianDelayMinutes: 3.2, coveragePercent: 97.2, sampleSize: 176, measurementStatus: 'eligible' },
    { weekday: 6, observedPercent: 97.3, medianDelayMinutes: 2.4, coveragePercent: 94.4, sampleSize: 72, measurementStatus: 'eligible' },
  ],
};

const fixtureDirectionProfiles = {
  0: {
    sampleSize: 632,
    coveragePercent: 97.1,
    operation: 96.2,
    delay: 3.4,
    ghosts: 7,
    full: 10,
    delayCounts: [30, 235, 160, 88, 35, 12],
    hours: [[7, 97, 2.7], [8, 95, 4.1], [9, 96, 3.5], [16, 97, 3.2], [17, 93, 5.1], [18, 94, 4.8]],
    weekdays: [[0, 97, 3, 98, 100], [1, 96.2, 3.3, 97.1, 104], [2, 95.4, 4, 96.9, 103], [3, 94.8, 4.6, 96.1, 102], [4, 96, 3.5, 97, 100], [5, 97.2, 2.8, 98, 88], [6, 98, 2.1, 94.3, 35]],
  },
  1: {
    sampleSize: 616,
    coveragePercent: 95.6,
    operation: 91.9,
    delay: 5.3,
    ghosts: 10,
    full: 13,
    delayCounts: [32, 141, 144, 136, 69, 22],
    hours: [[7, 94, 3.8], [8, 87, 8.1], [9, 90, 6.7], [16, 93, 5.9], [17, 85, 10.4], [18, 86, 9.8]],
    weekdays: [[0, 93.8, 4.7, 96.9, 96], [1, 93.2, 5, 95.9, 98], [2, 90.9, 6.6, 95, 101], [3, 88.5, 7.8, 95, 100], [4, 93.1, 5.9, 96.9, 96], [5, 95, 3.6, 96.6, 88], [6, 96.6, 2.7, 94.6, 37]],
  },
} as const;

function fixtureReliabilityForDirection(directionId: TransitDirectionId): ReliabilitySummary {
  const profile = fixtureDirectionProfiles[directionId];
  const selected = fixtureReliability.availableDirections?.find(
    (direction) => direction.directionId === directionId,
  );
  const delaySampleSize = profile.delayCounts.reduce((total, count) => total + count, 0);
  return {
    ...fixtureReliability,
    sampleSize: profile.sampleSize,
    coveragePercent: profile.coveragePercent,
    selectedDirectionId: directionId,
    selectedDirectionLabel: selected?.label,
    metrics: [
      { label: 'נסיעות שנצפו', value: profile.operation, unit: 'percent', trend: 1.2, trendDirection: 'higher_is_better' },
      { label: 'איחור חציוני', value: profile.delay, unit: 'minutes', trend: 0.6, trendDirection: 'lower_is_better' },
      { label: 'מועמדות לרפאים', value: profile.ghosts, unit: 'count' },
      { label: 'דיווחי עומס מלא', value: profile.full, unit: 'count' },
    ],
    delayDistribution: fixtureReliability.delayDistribution && {
      ...fixtureReliability.delayDistribution,
      sampleSize: delaySampleSize,
      buckets: fixtureReliability.delayDistribution.buckets.map((bucket, index) => ({
        ...bucket,
        count: profile.delayCounts[index],
        percent: Math.round((profile.delayCounts[index] / delaySampleSize) * 1_000) / 10,
      })),
    },
    byHour: profile.hours.map(([hour, observedPercent, medianDelayMinutes]) => ({
      hour,
      observedPercent,
      medianDelayMinutes,
    })),
    byWeekday: profile.weekdays.map(([
      weekday,
      observedPercent,
      medianDelayMinutes,
      coveragePercent,
      sampleSize,
    ]) => ({
      weekday,
      observedPercent,
      medianDelayMinutes,
      coveragePercent,
      sampleSize,
      measurementStatus: 'eligible',
    })),
  };
}

export function fixtureReliabilityFor(
  routeId: string,
  directionId?: TransitDirectionId,
): ReliabilitySummary {
  if (routeId === fixtureReliability.lineId) {
    return directionId === undefined
      ? fixtureReliability
      : fixtureReliabilityForDirection(directionId);
  }
  const arrival = fixtureNearby
    .flatMap((point) => point.arrivals)
    .find((item) => item.routeId === routeId);
  const mode = arrival?.mode ?? 'bus';
  const operator = mode === 'rail'
    ? 'רכבת ישראל'
    : mode === 'light_rail'
      ? 'מפעיל הרכבת הקלה'
      : 'מפעיל בדוגמה';
  const route = fixtureRoutes.find((item) => item.routeId === routeId);
  const availableDirections = route?.destinations.slice(0, 2).map((label, index) => ({
    directionId: index as TransitDirectionId,
    label,
  })) ?? [];
  const selectedDirection = availableDirections.find(
    (direction) => direction.directionId === directionId,
  );
  return {
    lineId: routeId,
    lineLabel: arrival?.line ?? routeId,
    operator,
    mode,
    periodLabel: 'עדיין אין מדגם לקו הזה',
    availableDirections,
    selectedDirectionId: directionId ?? null,
    selectedDirectionLabel: selectedDirection?.label,
    sampleSize: 0,
    coveragePercent: 0,
    measurementStatus: 'learning',
    unknownCount: 0,
    conflictingCount: 0,
    metrics: [
      { label: 'נסיעות שנצפו', value: null, unit: 'percent' },
      { label: 'איחור חציוני', value: null, unit: 'minutes' },
      { label: 'מועמדות לאי-הפעלה', value: null, unit: 'count' },
      { label: 'דיווחי עומס מלא', value: null, unit: 'count' },
    ],
    delayDistribution: {
      sampleSize: 0,
      measurementStatus: 'learning',
      definition: 'חלוקה תיאורית של דרך, לא תקן רשמי. מבוססת רק על תצפיות רשמיות שבהן הרכב זוהה בתחנה.',
      buckets: [
        { id: 'early', label: 'הקדימה ביותר מדקה', count: 0, percent: 0 },
        { id: 'near_schedule', label: 'מדקה לפני עד 2 דקות אחרי', count: 0, percent: 0 },
        { id: 'delay_2_5', label: '2–5 דקות אחרי', count: 0, percent: 0 },
        { id: 'delay_5_10', label: '5–10 דקות אחרי', count: 0, percent: 0 },
        { id: 'delay_10_20', label: '10–20 דקות אחרי', count: 0, percent: 0 },
        { id: 'delay_over_20', label: 'יותר מ־20 דקות אחרי', count: 0, percent: 0 },
      ],
    },
    byHour: [],
    byWeekday: [],
  };
}

export const fixtureOperatorReliability: OperatorReliabilitySummary = {
  generatedAt: new Date().toISOString(),
  periodLabel: '28 הימים המלאים האחרונים',
  comparisonPeriodLabel: 'לעומת 28 הימים שקדמו להם',
  available: true,
  mode: null,
  measurementNote: 'אין ציון משוקלל או דירוג. כל מפעיל מוצג עם גודל המדגם, כיסוי הראיות והנסיעות שלא ניתן היה להכריע.',
  operators: [
    {
      operatorId: 'egged',
      operatorName: 'אגד',
      mode: 'bus',
      sampleSize: 1248,
      coveragePercent: 96.4,
      measurementStatus: 'eligible',
      unknownCount: 45,
      conflictingCount: 2,
      metrics: [
        { label: 'נסיעות שפעלו מתוך המדגם שנפתר', value: 94.1, unit: 'percent', trend: 1.2, trendDirection: 'higher_is_better' },
        { label: 'איחור ממוצע שנצפה', value: 4.8, unit: 'minutes', trend: 0.7, trendDirection: 'lower_is_better' },
        { label: 'מועמדות לאי-הפעלה', value: 17, unit: 'count' },
      ],
    },
    {
      operatorId: 'israel-railways',
      operatorName: 'רכבת ישראל',
      mode: 'rail',
      sampleSize: 620,
      coveragePercent: 97.1,
      measurementStatus: 'eligible',
      unknownCount: 18,
      conflictingCount: 0,
      metrics: [
        { label: 'נסיעות שפעלו מתוך המדגם שנפתר', value: 98.1, unit: 'percent', trend: 0, trendDirection: 'higher_is_better' },
        { label: 'איחור ממוצע שנצפה', value: 3.1, unit: 'minutes', trend: -0.4, trendDirection: 'lower_is_better' },
        { label: 'מועמדות לאי-הפעלה', value: 0, unit: 'count' },
      ],
    },
    {
      operatorId: 'tevel',
      operatorName: 'תבל מטרו',
      mode: 'light_rail',
      sampleSize: 18,
      coveragePercent: 22.2,
      measurementStatus: 'learning',
      unknownCount: 14,
      conflictingCount: 0,
      metrics: [
        { label: 'נסיעות שפעלו מתוך המדגם שנפתר', value: 100, unit: 'percent' },
        { label: 'איחור ממוצע שנצפה', value: null, unit: 'minutes' },
        { label: 'מועמדות לאי-הפעלה', value: 0, unit: 'count' },
      ],
    },
  ],
};

export const fixtureSourceCapabilities: SourceCapability[] = [
  {
    sourceId: 'mot-bus',
    label: 'משרד התחבורה — אוטובוסים',
    mode: 'bus',
    feedHealth: 'healthy',
    serviceAlertsHealth: 'unconfigured',
    schedules: true,
    positions: true,
    tripUpdates: true,
    cancellations: false,
    platforms: false,
    accessibility: true,
  },
  {
    sourceId: 'israel-rail',
    label: 'רכבת ישראל דרך משרד התחבורה',
    mode: 'rail',
    feedHealth: 'healthy',
    serviceAlertsHealth: 'unconfigured',
    schedules: true,
    positions: true,
    tripUpdates: true,
    cancellations: true,
    platforms: true,
    accessibility: true,
  },
  {
    sourceId: 'jerusalem-lrt',
    label: 'הרכבת הקלה ירושלים',
    mode: 'light_rail',
    feedHealth: 'unsupported',
    serviceAlertsHealth: 'unconfigured',
    schedules: true,
    positions: false,
    tripUpdates: false,
    cancellations: false,
    platforms: false,
    accessibility: true,
    note: 'מקור זמן אמת אינו זמין בממשק המפתחים של משרד התחבורה',
  },
  {
    sourceId: 'tel-aviv-lrt',
    label: 'הרכבת הקלה תל אביב — הקו האדום',
    mode: 'light_rail',
    feedHealth: 'unsupported',
    serviceAlertsHealth: 'unconfigured',
    schedules: true,
    positions: false,
    tripUpdates: false,
    cancellations: false,
    platforms: false,
    accessibility: true,
    note: 'מקור זמן אמת אינו זמין בממשק המפתחים של משרד התחבורה',
  },
];

export const fixtureIssuePatterns: IssuePatternSummary = {
  generatedAt: new Date().toISOString(),
  periodLabel: '28 הימים האחרונים',
  routeId: 'route-480',
  directionId: null,
  available: true,
  measurementNote: 'דפוס מאומת דורש אירועים נפרדים עם לפחות שני אישורים עצמאיים לכל אירוע',
  patterns: [
    {
      id: 'stop:fixture-full',
      reportType: 'completely_full',
      routeId: 'route-480',
      routeLabel: '480',
      operatorId: 'egged',
      operatorName: 'אגד',
      mode: 'bus',
      stopId: 'stop-savidor',
      stopName: 'סבידור מרכז / על פרשת דרכים',
      latitude: 32.084,
      longitude: 34.797,
      reportCount: 12,
      affectedJourneys: 8,
      corroboratedIncidents: 5,
      independentConfirmations: 14,
      peakHour: 17,
      measurementStatus: 'eligible',
      directionId: 0,
      directionLabel: 'ירושלים — התחנה המרכזית',
      scheduledStopCalls: 140,
      scheduledStopCallsSource: 'versioned_gtfs_archive',
      scheduleHistoryCoveredDays: 28,
      scheduleHistoryTotalDays: 28,
      scheduleHistoryCoveragePercent: 100,
      scheduleHistoryVersionCount: 2,
      participatingStopCalls: 35,
      participationCoveragePercent: 25,
      corroboratedIncidentPercentOfParticipatingCalls: 14.3,
      rateMeasurementStatus: 'eligible',
    },
    {
      id: 'stop:fixture-accessibility',
      reportType: 'accessibility_problem',
      routeId: 'route-480',
      routeLabel: '480',
      operatorId: 'egged',
      operatorName: 'אגד',
      mode: 'bus',
      stopId: 'stop-terminal',
      stopName: 'מסוף ארלוזורוב',
      latitude: 32.083,
      longitude: 34.796,
      reportCount: 3,
      affectedJourneys: 2,
      corroboratedIncidents: 1,
      independentConfirmations: 3,
      peakHour: 8,
      measurementStatus: 'learning',
      directionId: 1,
      directionLabel: 'תל אביב — מסוף ארלוזורוב',
      scheduledStopCalls: 112,
      scheduledStopCallsSource: 'current_gtfs_reconstruction',
      scheduleHistoryCoveredDays: 20,
      scheduleHistoryTotalDays: 28,
      scheduleHistoryCoveragePercent: 71.4,
      scheduleHistoryVersionCount: 2,
      participatingStopCalls: 12,
      participationCoveragePercent: 10.7,
      corroboratedIncidentPercentOfParticipatingCalls: null,
      rateMeasurementStatus: 'learning',
    },
  ],
  areas: [],
};

export const fixtureNationalIssuePatterns: IssuePatternSummary = {
  generatedAt: new Date().toISOString(),
  periodLabel: '28 הימים המלאים האחרונים',
  routeId: null,
  directionId: null,
  available: true,
  measurementNote: 'דפוס אזורי מאומת דורש לפחות חמישה אירועים נפרדים עם אישורים עצמאיים',
  patterns: fixtureIssuePatterns.patterns,
  areas: [
    {
      id: 'area:fixture-savidor-full',
      reportType: 'completely_full',
      latitude: 32.08,
      longitude: 34.80,
      stopCount: 3,
      routeCount: 2,
      reportCount: 18,
      affectedJourneys: 9,
      corroboratedIncidents: 6,
      measurementStatus: 'eligible',
      stopNames: ['מסוף ארלוזורוב', 'תל אביב סבידור מרכז'],
      routeLabels: ['66', '480'],
      operatorNames: ['אגד', 'דן'],
    },
    {
      id: 'area:fixture-jerusalem-accessibility',
      reportType: 'accessibility_problem',
      latitude: 31.79,
      longitude: 35.20,
      stopCount: 2,
      routeCount: 3,
      reportCount: 7,
      affectedJourneys: 4,
      corroboratedIncidents: 3,
      measurementStatus: 'learning',
      stopNames: ['התחנה המרכזית ירושלים', 'תחנת הרכבת הקלה המרכזית'],
      routeLabels: ['1', '74', '75'],
      operatorNames: ['אגד', 'כפיר'],
    },
  ],
};

export function fixtureIssuePatternsFor(
  routeId: string,
  directionId?: TransitDirectionId,
): IssuePatternSummary {
  if (routeId === fixtureIssuePatterns.routeId) {
    return {
      ...fixtureIssuePatterns,
      directionId: directionId ?? null,
      patterns: directionId === undefined
        ? fixtureIssuePatterns.patterns
        : fixtureIssuePatterns.patterns.filter(
          (pattern) => pattern.directionId === directionId,
        ),
    };
  }
  return {
    generatedAt: new Date().toISOString(),
    periodLabel: '28 הימים המלאים האחרונים',
    routeId,
    directionId: directionId ?? null,
    available: false,
    measurementNote: 'עדיין אין בדוגמה אירועים עצמאיים מספיקים לקו הזה',
    patterns: [],
    areas: [],
  };
}
