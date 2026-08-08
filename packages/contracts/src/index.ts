export type TransitMode = 'walk' | 'bus' | 'rail' | 'light_rail';

export type ItineraryPreference =
  | 'recommended'
  | 'fastest'
  | 'fewest_transfers'
  | 'least_walking'
  | 'accessible';

export type EvidenceStatus =
  | 'live'
  | 'confirmed'
  | 'scheduled_only'
  | 'higher_risk'
  | 'likely_not_arriving'
  | 'data_unavailable'
  | 'learning';

export type FeedHealth = 'healthy' | 'delayed' | 'outage' | 'unsupported' | 'unconfigured';

export interface SourceCapability {
  sourceId: string;
  label: string;
  mode: Exclude<TransitMode, 'walk'>;
  feedHealth: FeedHealth;
  serviceAlertsHealth?: FeedHealth;
  schedules: boolean;
  positions: boolean;
  tripUpdates: boolean;
  cancellations: boolean;
  platforms: boolean;
  accessibility: boolean;
  note?: string;
}

export interface OperationRiskAdvisory {
  status: 'higher_risk';
  riskLevel: 'elevated';
  message: string;
  sourceLabel: string;
  modelVersion: string;
  sourceCutoffAt: string;
  exactEvidenceCount: number;
  routeEvidenceCount: number;
}

export interface PassengerEvidenceNotice {
  type: ReportType;
  reportCount: number;
  supporterCount: number;
  disagreementCount: number;
  agreementStatus: 'awaiting' | 'supported' | 'disputed';
  occurredAt: string;
  expiresAt: string;
}

export type OfficialServiceAlertKind =
  | 'trip_cancelled'
  | 'stop_change'
  | 'route_change'
  | 'delay'
  | 'service_change'
  | 'notice';

export interface OfficialServiceAlertNotice {
  id: string;
  kind: OfficialServiceAlertKind;
  cause: string;
  effect: string;
  title: string;
  description: string;
  startsAt: string;
  endsAt: string;
  sourceLabel: string;
  exactTripCancellation: boolean;
  url?: string;
}

export interface ServiceAlertAffectedRoute {
  routeId: string;
  lineLabel: string;
  operatorName: string;
  mode: Exclude<TransitMode, 'walk'>;
}

export interface ServiceAlertBulletin extends OfficialServiceAlertNotice {
  scope: 'network' | 'operator' | 'route' | 'stop' | 'trip';
  modes: Exclude<TransitMode, 'walk'>[];
  affectedRoutes: ServiceAlertAffectedRoute[];
  affectedRouteCount: number;
  affectedStopCount: number;
  exactTripCancellationCount: number;
}

export interface ServiceAlertsResponse {
  status: 'current' | 'unconfigured' | 'unavailable';
  environment: 'official' | 'demo';
  feedHealth: FeedHealth;
  sourceLabel: string;
  feedTimestamp?: string;
  generatedAt: string;
  totalActive: number;
  truncated: boolean;
  alerts: ServiceAlertBulletin[];
}

export type ReportType =
  | 'arrived'
  | 'did_not_arrive'
  | 'passed_without_stopping'
  | 'completely_full'
  | 'wrong_prediction'
  | 'wrong_stop_or_platform'
  | 'route_changed'
  | 'accessibility_problem';

export interface Coordinate {
  latitude: number;
  longitude: number;
}

export interface PlaceSummary {
  id: string;
  name: string;
  secondaryName?: string;
  coordinate: Coordinate;
  kind: 'place' | 'stop' | 'station';
}

export interface PlaceSearchItem {
  id: string;
  label: string;
  address: string;
  coordinate: Coordinate;
  primaryType?: string;
}

export interface PlaceSearchResponse {
  query: string;
  results: PlaceSearchItem[];
  attribution: 'Google Maps' | 'נתוני הדגמה';
  generatedAt: string;
}

export interface RouteSearchItem {
  routeId: string;
  lineLabel: string;
  longName?: string;
  operatorId: string;
  operatorName: string;
  mode: Exclude<TransitMode, 'walk'>;
  destinations: string[];
  color?: string;
}

export interface RouteSearchResponse {
  query: string;
  results: RouteSearchItem[];
  attribution: 'לוח הזמנים הרשמי של משרד התחבורה' | 'נתוני הדגמה מקומיים';
  generatedAt: string;
}

export interface Arrival {
  id: string;
  journeyPointId: string;
  tripRef?: string;
  routeId?: string;
  mode: Exclude<TransitMode, 'walk'>;
  line: string;
  destination: string;
  scheduledAt: string;
  expectedAt: string;
  minutes: number;
  status: EvidenceStatus;
  feedHealth: FeedHealth;
  sourceLabel: string;
  observedAt?: string;
  platform?: string;
  crowding?: 'unknown' | 'seats' | 'standing' | 'full';
  confidence?: number;
  riskAdvisory?: OperationRiskAdvisory;
  communityEvidence?: PassengerEvidenceNotice[];
  officialServiceAlerts?: OfficialServiceAlertNotice[];
}

export interface NearbyPoint extends PlaceSummary {
  distanceMeters: number;
  modes: Exclude<TransitMode, 'walk'>[];
  arrivals: Arrival[];
}

export interface TransitStopSummary extends PlaceSummary {
  modes: Exclude<TransitMode, 'walk'>[];
}

export interface StopSearchResponse {
  query: string;
  results: TransitStopSummary[];
  attribution: 'לוח הזמנים הרשמי של משרד התחבורה' | 'נתוני הדגמה מקומיים';
  generatedAt: string;
}

export interface StopDeparturesResponse {
  point: TransitStopSummary;
  arrivals: Arrival[];
  generatedAt: string;
}

export interface JourneyPointDetail {
  point: PlaceSummary;
  arrival: Arrival;
}

export interface JourneyPointBatchResponse {
  journeys: JourneyPointDetail[];
  missingJourneyPointIds: string[];
  generatedAt: string;
}

export interface NavigationLeg {
  id: string;
  journeyPointId?: string;
  mode: TransitMode;
  line?: string;
  color?: string;
  from: string;
  to: string;
  direction?: string;
  departureAt: string;
  arrivalAt: string;
  durationMinutes: number;
  walkingMeters?: number;
  platform?: string;
  status: EvidenceStatus;
  instruction: string;
  geometry?: Coordinate[];
  steps?: NavigationStep[];
  stops?: NavigationStop[];
}

export interface NavigationStep {
  instruction: string;
  distanceMeters: number;
  coordinate?: Coordinate;
}

export interface NavigationStop {
  id?: string;
  name: string;
  platform?: string;
}

export interface TransferMargin {
  fromLegId: string;
  toLegId: string;
  availableMinutes: number;
  walkingMinutes: number;
  safetyBufferMinutes: number;
  slackMinutes: number;
  risk: 'low' | 'medium' | 'high';
}

export interface Itinerary {
  id: string;
  label: ItineraryPreference;
  highlights?: ItineraryPreference[];
  departureAt: string;
  arrivalAt: string;
  durationMinutes: number;
  walkingMinutes: number;
  transfers: number;
  reliabilityScore?: number;
  accessibilityScore?: number;
  transferRisk: 'low' | 'medium' | 'high' | 'unknown';
  transferMargins?: TransferMargin[];
  minimumTransferSlackMinutes?: number;
  reason: string;
  legs: NavigationLeg[];
}

export interface NavigationPlanRequest {
  origin: Coordinate;
  destination: Coordinate;
  departureAt?: string;
  arriveBy?: boolean;
  accessible?: boolean;
  maxWalkingMeters?: number;
  preference?: ItineraryPreference;
}

export interface NavigationPlanResponse {
  generatedAt: string;
  sourceHealth: FeedHealth;
  itineraries: Itinerary[];
}

export interface ReliabilityMetric {
  label: string;
  value: number | null;
  unit: 'percent' | 'minutes' | 'count';
  trend?: number;
  trendDirection?: 'higher_is_better' | 'lower_is_better';
}

export type DelayDistributionBucketId =
  | 'early'
  | 'near_schedule'
  | 'delay_2_5'
  | 'delay_5_10'
  | 'delay_10_20'
  | 'delay_over_20';

export interface DelayDistribution {
  sampleSize: number;
  measurementStatus: 'learning' | 'eligible';
  definition: string;
  buckets: Array<{
    id: DelayDistributionBucketId;
    label: string;
    count: number;
    percent: number;
  }>;
}

export type IsraelWeekday = 0 | 1 | 2 | 3 | 4 | 5 | 6;

export interface WeekdayReliability {
  weekday: IsraelWeekday;
  observedPercent: number | null;
  medianDelayMinutes: number | null;
  coveragePercent: number;
  sampleSize: number;
  measurementStatus: 'learning' | 'eligible';
}

export type TransitDirectionId = 0 | 1;

export interface ReliabilityDirectionOption {
  directionId: TransitDirectionId;
  label: string;
}

export interface ReliabilitySummary {
  lineId: string;
  lineLabel: string;
  operator: string;
  mode: Exclude<TransitMode, 'walk'>;
  periodLabel: string;
  comparisonPeriodLabel?: string;
  availableDirections?: ReliabilityDirectionOption[];
  selectedDirectionId?: TransitDirectionId | null;
  selectedDirectionLabel?: string;
  sampleSize: number;
  coveragePercent: number;
  measurementStatus?: 'learning' | 'eligible';
  unknownCount?: number;
  conflictingCount?: number;
  metrics: ReliabilityMetric[];
  delayDistribution?: DelayDistribution;
  byHour: Array<{
    hour: number;
    observedPercent: number | null;
    medianDelayMinutes: number | null;
    coveragePercent?: number;
    sampleSize?: number;
  }>;
  byWeekday?: WeekdayReliability[];
}

export interface OperatorReliabilityItem {
  operatorId: string;
  operatorName: string;
  mode: Exclude<TransitMode, 'walk'>;
  sampleSize: number;
  coveragePercent: number;
  measurementStatus: 'learning' | 'eligible';
  unknownCount: number;
  conflictingCount: number;
  metrics: ReliabilityMetric[];
}

export interface OperatorReliabilitySummary {
  generatedAt: string;
  periodLabel: string;
  comparisonPeriodLabel?: string;
  available: boolean;
  mode: Exclude<TransitMode, 'walk'> | null;
  measurementNote: string;
  operators: OperatorReliabilityItem[];
}

export interface IssuePattern {
  id: string;
  reportType: Exclude<ReportType, 'arrived' | 'did_not_arrive'>;
  routeId: string;
  routeLabel: string;
  operatorId: string;
  operatorName: string;
  mode: Exclude<TransitMode, 'walk'>;
  stopId: string;
  stopName: string;
  latitude: number;
  longitude: number;
  reportCount: number;
  affectedJourneys: number;
  corroboratedIncidents: number;
  independentConfirmations: number;
  peakHour: number | null;
  measurementStatus: 'learning' | 'eligible';
  directionId: TransitDirectionId | null;
  directionLabel: string | null;
  scheduledStopCalls: number | null;
  scheduledStopCallsSource: 'current_gtfs_reconstruction' | 'versioned_gtfs_archive' | null;
  scheduleHistoryCoveredDays: number;
  scheduleHistoryTotalDays: number;
  scheduleHistoryCoveragePercent: number | null;
  scheduleHistoryVersionCount: number;
  participatingStopCalls: number;
  participationCoveragePercent: number | null;
  corroboratedIncidentPercentOfParticipatingCalls: number | null;
  rateMeasurementStatus: 'unavailable' | 'learning' | 'eligible';
}

export interface AreaIssuePattern {
  id: string;
  reportType: Exclude<ReportType, 'arrived' | 'did_not_arrive'>;
  latitude: number;
  longitude: number;
  stopCount: number;
  routeCount: number;
  reportCount: number;
  affectedJourneys: number;
  corroboratedIncidents: number;
  measurementStatus: 'learning' | 'eligible';
  stopNames: string[];
  routeLabels: string[];
  operatorNames: string[];
}

export interface IssuePatternSummary {
  generatedAt: string;
  periodLabel: string;
  routeId: string | null;
  directionId: TransitDirectionId | null;
  available: boolean;
  measurementNote: string;
  patterns: IssuePattern[];
  areas: AreaIssuePattern[];
}

export type DeviceIntegrityAction = 'ios.register' | 'report.submit' | 'report.confirm';

export interface DeviceIntegrityChallengeRequest {
  action: DeviceIntegrityAction;
  bodyHash: string;
}

export interface DeviceIntegrityChallengeResponse {
  id: string;
  challenge: string;
  expiresAt: string;
}

export interface AndroidDeviceIntegrityProof {
  platform: 'android';
  challengeId: string;
  token: string;
}

export interface IosDeviceIntegrityProof {
  platform: 'ios';
  challengeId: string;
  keyId: string;
  assertion: string;
}

export type DeviceIntegrityProof = AndroidDeviceIntegrityProof | IosDeviceIntegrityProof;

export interface IosAppAttestRegistration {
  challengeId: string;
  keyId: string;
  attestationObject: string;
}

export interface IosAppAttestRegistrationResponse {
  registered: boolean;
  environment: 'development' | 'production';
  registeredAt: string;
}

export interface ReportSubmission {
  journeyPointId: string;
  type: ReportType;
  occurredAt: string;
  location: Coordinate;
  horizontalAccuracyMeters: number;
  expectedAt?: string;
  integrityProof?: DeviceIntegrityProof;
}

export interface ReportReceipt {
  id: string;
  accepted: boolean;
  strength: 'rejected' | 'weak' | 'eligible' | 'strong';
  message: string;
  expiresAt?: string;
  proximityBucket?: '0-50' | '51-100' | '101-250';
  independentConfirmations?: number;
}

export interface ReportConfirmationSubmission {
  agrees: boolean;
  occurredAt: string;
  location: Coordinate;
  horizontalAccuracyMeters: number;
  integrityProof?: DeviceIntegrityProof;
}

export interface ReportConfirmationReceipt {
  id: string;
  accepted: boolean;
  message: string;
  independentConfirmations: number;
  reportStrength: 'weak' | 'eligible' | 'strong';
}

export interface ActivePassengerReport {
  id: string;
  journeyPointId: string;
  type: ReportType;
  occurredAt: string;
  expiresAt: string;
  independentConfirmations: number;
  agreementStatus: 'awaiting' | 'supported' | 'disputed';
}

export interface ContributorReputation {
  activeContributions: number;
  verifiedEvents: number;
  correctEvents: number;
  incorrectEvents: number;
  verifiedAccuracyPercent: number | null;
  status: 'learning' | 'reliable' | 'mixed';
  statusLabel: string;
  historyEligible: boolean;
  historyMinimumEvents: number;
  canStrengthenReports: boolean;
  measurementNote: string;
}

export interface JourneyAlertSubmission {
  journeyPointId: string;
  pushToken: string;
  leadMinutes: number;
}

export interface JourneyAlertReceipt {
  id: string;
  accepted: boolean;
  scheduledFor: string;
  message: string;
}

export interface FavoriteStop {
  id: string;
  name: string;
  secondaryName?: string;
  modes: Exclude<TransitMode, 'walk'>[];
  savedAt: string;
}

export interface FavoriteLine {
  id: string;
  label: string;
  operator: string;
  mode: Exclude<TransitMode, 'walk'>;
  savedAt: string;
}

export interface SavedPlace {
  id: string;
  label: string;
  address?: string;
  coordinate: Coordinate;
  savedAt: string;
}

export interface SavedJourneyEndpoint {
  label: string;
  coordinate: Coordinate;
}

export interface SavedJourney {
  id: string;
  notificationReference?: string;
  title: string;
  origin: SavedJourneyEndpoint;
  destination: SavedJourneyEndpoint;
  departureTime: string;
  arriveBy?: boolean;
  weekdays: number[];
  accessible: boolean;
  preference?: ItineraryPreference;
  remindersEnabled: boolean;
  reminderNotificationIds?: string[];
  savedAt: string;
  updatedAt: string;
}
