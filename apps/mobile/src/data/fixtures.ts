import type {
  IssuePatternSummary,
  NearbyPoint,
  NavigationPlanResponse,
  PlaceSearchItem,
  ReliabilitySummary,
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
      },
      {
        id: 'arrival-66', journeyPointId: 'jp-66-02', routeId: 'route-66', mode: 'bus', line: '66',
        destination: 'פתח תקווה', scheduledAt: at(12), expectedAt: at(12), minutes: 12,
        status: 'scheduled_only', feedHealth: 'healthy', sourceLabel: 'לוח זמנים — אין אות חי',
        crowding: 'unknown',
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
    id: 'station-arlazorov-red',
    name: 'ארלוזורוב',
    secondaryName: 'הקו האדום',
    coordinate: { latitude: 32.0829, longitude: 34.7957 },
    kind: 'station',
    distanceMeters: 390,
    modes: ['light_rail'],
    arrivals: [
      {
        id: 'arrival-red-line', journeyPointId: 'jp-red-11', routeId: 'route-red-line', mode: 'light_rail', line: 'R1',
        destination: 'פתח תקווה מרכז', scheduledAt: at(5), expectedAt: at(5), minutes: 5,
        status: 'data_unavailable', feedHealth: 'unsupported',
        sourceLabel: 'לוח זמנים — מקור חי אינו זמין',
      },
    ],
  },
];

export const fixturePlan: NavigationPlanResponse = {
  generatedAt: at(0),
  sourceHealth: 'healthy',
  itineraries: [
    {
      id: 'route-recommended', label: 'recommended', departureAt: at(3), arrivalAt: at(31),
      durationMinutes: 28, walkingMinutes: 7, transfers: 1, reliabilityScore: 91,
      transferRisk: 'low', reason: 'האיזון הטוב ביותר בין זמן, הליכה ואמינות',
      legs: [
        {
          id: 'leg-walk-1', mode: 'walk', from: 'המיקום שלך', to: 'תחנת יהודית',
          departureAt: at(3), arrivalAt: at(9), durationMinutes: 6, walkingMeters: 430,
          status: 'live', instruction: 'לכו 430 מטר לכניסה B של תחנת יהודית',
          geometry: [
            { latitude: 32.0835, longitude: 34.7970 },
            { latitude: 32.0768, longitude: 34.7921 },
          ],
        },
        {
          id: 'leg-red-1', mode: 'light_rail', line: 'R1', color: '#D32F2F', from: 'יהודית',
          to: 'אליפלט', direction: 'בת ים', departureAt: at(11), arrivalAt: at(23),
          durationMinutes: 12, status: 'scheduled_only', instruction: 'עלו על הקו האדום לכיוון בת ים',
          geometry: [
            { latitude: 32.0768, longitude: 34.7921 },
            { latitude: 32.0618, longitude: 34.7680 },
          ],
        },
        {
          id: 'leg-bus-1', mode: 'bus', line: '44', color: '#2878C8', from: 'אליפלט',
          to: 'יפו העתיקה', direction: 'מסוף כרמלית', departureAt: at(25), arrivalAt: at(31),
          durationMinutes: 6, status: 'live', instruction: 'עלו על קו 44 ורדו אחרי 4 תחנות',
          geometry: [
            { latitude: 32.0618, longitude: 34.7680 },
            { latitude: 32.0542, longitude: 34.7519 },
          ],
        },
      ],
    },
    {
      id: 'route-fewer-transfers', label: 'fewest_transfers', departureAt: at(7), arrivalAt: at(42),
      durationMinutes: 35, walkingMinutes: 9, transfers: 0, reliabilityScore: 86,
      transferRisk: 'low', reason: 'קו אחד בלבד — פחות סיכון להחמצת החלפה',
      legs: [
        {
          id: 'leg-walk-2', mode: 'walk', from: 'המיקום שלך', to: 'דרך בגין / החשמונאים',
          departureAt: at(7), arrivalAt: at(16), durationMinutes: 9, walkingMeters: 650,
          status: 'live', instruction: 'לכו 650 מטר לתחנה בדרך בגין',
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
  ],
};

export function fixturePlanFor(departureAt?: string): NavigationPlanResponse {
  if (!departureAt) return fixturePlan;
  const target = new Date(departureAt);
  const firstDeparture = new Date(fixturePlan.itineraries[0]?.departureAt ?? '');
  if (Number.isNaN(target.getTime()) || Number.isNaN(firstDeparture.getTime())) return fixturePlan;
  const shift = target.getTime() - firstDeparture.getTime();
  const shifted = (value: string) => new Date(new Date(value).getTime() + shift).toISOString();
  return {
    ...fixturePlan,
    generatedAt: new Date().toISOString(),
    itineraries: fixturePlan.itineraries.map((itinerary) => ({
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

export const fixtureReliability: ReliabilitySummary = {
  lineId: '480', lineLabel: '480', operator: 'אגד', mode: 'bus',
  periodLabel: '28 הימים האחרונים', sampleSize: 1248, coveragePercent: 96.4,
  metrics: [
    { label: 'נסיעות שנצפו', value: 94.1, unit: 'percent', trend: 1.2 },
    { label: 'איחור חציוני', value: 4.2, unit: 'minutes', trend: -0.6 },
    { label: 'מועמדות לרפאים', value: 17, unit: 'count', trend: -3 },
    { label: 'דיווחי עומס מלא', value: 23, unit: 'count', trend: 4 },
  ],
  byHour: [
    { hour: 7, observedPercent: 96, medianDelayMinutes: 3.1 },
    { hour: 8, observedPercent: 91, medianDelayMinutes: 6.8 },
    { hour: 9, observedPercent: 93, medianDelayMinutes: 5.4 },
    { hour: 16, observedPercent: 95, medianDelayMinutes: 4.6 },
    { hour: 17, observedPercent: 89, medianDelayMinutes: 8.2 },
    { hour: 18, observedPercent: 90, medianDelayMinutes: 7.7 },
  ],
};

export const fixtureIssuePatterns: IssuePatternSummary = {
  generatedAt: new Date().toISOString(),
  periodLabel: '28 הימים האחרונים',
  routeId: 'route-480',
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
    },
  ],
  areas: [],
};
