from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class TransitMode(StrEnum):
    WALK = "walk"
    BUS = "bus"
    RAIL = "rail"
    LIGHT_RAIL = "light_rail"


class EvidenceStatus(StrEnum):
    LIVE = "live"
    CONFIRMED = "confirmed"
    SCHEDULED_ONLY = "scheduled_only"
    HIGHER_RISK = "higher_risk"
    LIKELY_NOT_ARRIVING = "likely_not_arriving"
    DATA_UNAVAILABLE = "data_unavailable"
    LEARNING = "learning"


class FeedHealth(StrEnum):
    HEALTHY = "healthy"
    DELAYED = "delayed"
    OUTAGE = "outage"
    UNSUPPORTED = "unsupported"
    UNCONFIGURED = "unconfigured"


class ItineraryPreference(StrEnum):
    RECOMMENDED = "recommended"
    FASTEST = "fastest"
    FEWEST_TRANSFERS = "fewest_transfers"
    LEAST_WALKING = "least_walking"
    ACCESSIBLE = "accessible"


class ReportType(StrEnum):
    ARRIVED = "arrived"
    DID_NOT_ARRIVE = "did_not_arrive"
    PASSED_WITHOUT_STOPPING = "passed_without_stopping"
    COMPLETELY_FULL = "completely_full"
    WRONG_PREDICTION = "wrong_prediction"
    WRONG_STOP_OR_PLATFORM = "wrong_stop_or_platform"
    ROUTE_CHANGED = "route_changed"
    ACCESSIBILITY_PROBLEM = "accessibility_problem"


class ReportAgreementStatus(StrEnum):
    AWAITING = "awaiting"
    SUPPORTED = "supported"
    DISPUTED = "disputed"


class DeviceIntegrityAction(StrEnum):
    IOS_REGISTER = "ios.register"
    REPORT_SUBMIT = "report.submit"
    REPORT_CONFIRM = "report.confirm"


class AndroidDeviceIntegrityProof(BaseModel):
    platform: Literal["android"]
    challengeId: str = Field(min_length=32, max_length=64)
    token: str = Field(min_length=64, max_length=20_000)


class IosDeviceIntegrityProof(BaseModel):
    platform: Literal["ios"]
    challengeId: str = Field(min_length=32, max_length=64)
    keyId: str = Field(min_length=40, max_length=128, pattern=r"^[A-Za-z0-9+/=_-]+$")
    assertion: str = Field(min_length=64, max_length=20_000)


DeviceIntegrityProof = Annotated[
    AndroidDeviceIntegrityProof | IosDeviceIntegrityProof,
    Field(discriminator="platform"),
]


class DeviceIntegrityChallengeRequest(BaseModel):
    action: DeviceIntegrityAction
    bodyHash: str = Field(pattern=r"^[a-f0-9]{64}$")


class DeviceIntegrityChallengeResponse(BaseModel):
    id: str
    challenge: str
    expiresAt: datetime


class IosAppAttestRegistration(BaseModel):
    challengeId: str = Field(min_length=32, max_length=64)
    keyId: str = Field(min_length=40, max_length=128, pattern=r"^[A-Za-z0-9+/=_-]+$")
    attestationObject: str = Field(min_length=128, max_length=140_000)


class IosAppAttestRegistrationResponse(BaseModel):
    registered: bool
    environment: Literal["development", "production"]
    registeredAt: datetime


class Coordinate(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class NavigationPlanRequest(BaseModel):
    origin: Coordinate
    destination: Coordinate
    departureAt: datetime | None = None
    arriveBy: bool = False
    accessible: bool = False
    maxWalkingMeters: int = Field(default=1200, ge=100, le=5000)
    preference: ItineraryPreference = ItineraryPreference.RECOMMENDED


class JourneyPointBatchRequest(BaseModel):
    journeyPointIds: list[str] = Field(min_length=1, max_length=32)

    @field_validator("journeyPointIds")
    @classmethod
    def valid_unique_journey_points(cls, values: list[str]) -> list[str]:
        if any(not 3 <= len(value) <= 128 for value in values):
            raise ValueError("Journey point IDs must contain 3 to 128 characters")
        return list(dict.fromkeys(values))


class PlaceSearchItem(BaseModel):
    id: str
    label: str
    address: str
    coordinate: Coordinate
    primaryType: str | None = None


class PlaceSearchResponse(BaseModel):
    query: str
    results: list[PlaceSearchItem]
    attribution: str
    generatedAt: datetime


class RouteSearchItem(BaseModel):
    routeId: str
    lineLabel: str
    longName: str | None = None
    operatorId: str
    operatorName: str
    mode: Literal["bus", "rail", "light_rail"]
    destinations: list[str]
    color: str | None = Field(default=None, pattern=r"^#[0-9A-F]{6}$")


class RouteSearchResponse(BaseModel):
    query: str
    results: list[RouteSearchItem]
    attribution: str
    generatedAt: datetime


class TransitStopSummary(BaseModel):
    id: str
    name: str
    secondaryName: str | None = None
    coordinate: Coordinate
    kind: Literal["stop", "station"]
    modes: list[Literal["bus", "rail", "light_rail"]]


class StopSearchResponse(BaseModel):
    query: str
    results: list[TransitStopSummary]
    attribution: str
    generatedAt: datetime


class StopDeparturesResponse(BaseModel):
    point: TransitStopSummary
    arrivals: list[dict]
    generatedAt: datetime


class ReportSubmission(BaseModel):
    journeyPointId: str = Field(min_length=3, max_length=128)
    type: ReportType
    occurredAt: datetime
    location: Coordinate
    horizontalAccuracyMeters: float = Field(gt=0, le=5000)
    expectedAt: datetime | None = None
    integrityProof: DeviceIntegrityProof | None = None

    @model_validator(mode="after")
    def occurred_near_now(self) -> "ReportSubmission":
        if self.occurredAt.utcoffset() is None:
            raise ValueError("Report time must include a timezone")
        if self.expectedAt is not None and self.expectedAt.utcoffset() is None:
            raise ValueError("Expected time must include a timezone")
        now = datetime.now(self.occurredAt.tzinfo)
        if abs((now - self.occurredAt).total_seconds()) > 30 * 60:
            raise ValueError("Report time must be within thirty minutes of submission")
        return self


class ReportReceipt(BaseModel):
    id: str
    accepted: bool
    strength: str
    message: str
    expiresAt: datetime | None = None
    proximityBucket: str | None = None
    independentConfirmations: int = 0


class ReportConfirmationSubmission(BaseModel):
    agrees: bool
    occurredAt: datetime
    location: Coordinate
    horizontalAccuracyMeters: float = Field(gt=0, le=5000)
    integrityProof: DeviceIntegrityProof | None = None

    @model_validator(mode="after")
    def occurred_near_now(self) -> "ReportConfirmationSubmission":
        if self.occurredAt.utcoffset() is None:
            raise ValueError("Confirmation time must include a timezone")
        now = datetime.now(self.occurredAt.tzinfo)
        if abs((now - self.occurredAt).total_seconds()) > 30 * 60:
            raise ValueError("Confirmation time must be within thirty minutes of submission")
        return self


class ReportConfirmationReceipt(BaseModel):
    id: str
    accepted: bool
    message: str
    independentConfirmations: int
    reportStrength: str


class ActivePassengerReportResponse(BaseModel):
    id: str
    journeyPointId: str
    type: ReportType
    occurredAt: datetime
    expiresAt: datetime
    independentConfirmations: int
    agreementStatus: ReportAgreementStatus


class ContributorReputationResponse(BaseModel):
    activeContributions: int
    verifiedEvents: int
    correctEvents: int
    incorrectEvents: int
    verifiedAccuracyPercent: float | None
    status: str
    statusLabel: str
    historyEligible: bool
    historyMinimumEvents: int
    canStrengthenReports: bool = False
    measurementNote: str


class JourneyAlertSubmission(BaseModel):
    journeyPointId: str = Field(min_length=3, max_length=128)
    pushToken: str = Field(min_length=20, max_length=256)
    leadMinutes: int = Field(default=5, ge=1, le=60)

    @model_validator(mode="after")
    def valid_expo_token(self) -> "JourneyAlertSubmission":
        prefixes = ("ExponentPushToken[", "ExpoPushToken[")
        if not self.pushToken.startswith(prefixes) or not self.pushToken.endswith("]"):
            raise ValueError("A valid Expo push token is required")
        return self


class JourneyAlertReceipt(BaseModel):
    id: str
    accepted: bool
    scheduledFor: datetime
    message: str


class SourceCapability(BaseModel):
    sourceId: str
    label: str
    mode: TransitMode
    feedHealth: FeedHealth
    serviceAlertsHealth: FeedHealth | None = None
    schedules: bool
    positions: bool
    tripUpdates: bool
    cancellations: bool
    platforms: bool
    accessibility: bool
    note: str | None = None


class HealthResponse(BaseModel):
    status: str
    environment: str
    fixtureMode: bool
    gtfsConfigured: bool
    siriConfigured: bool
    siriEnabled: bool
    siriRawAuditEncrypted: bool
    serviceAlertsEnabled: bool
    serviceAlertsConfigured: bool
    otpConfigured: bool
    scheduleIndexConfigured: bool
    reportsEnabled: bool
    reportsConfigured: bool
    deviceIntegrityMode: str
    deviceIntegrityConfigured: bool
    androidIntegrityConfigured: bool
    iosIntegrityConfigured: bool
    accountabilityEnabled: bool
    accountabilityConfigured: bool
    predictionActivationEnabled: bool
    predictionActivationConfigured: bool
    activePredictionRoutes: int
    alertsEnabled: bool
    alertsConfigured: bool
    placeSearchEnabled: bool
    placeSearchConfigured: bool
    generatedAt: datetime


class GtfsFeedStatus(BaseModel):
    available: bool
    fetchedAt: datetime | None = None
    sha256: str | None = None
    sizeBytes: int | None = None
    sourceLastModified: str | None = None
    agencies: int | None = None
    routes: int | None = None
    stops: int | None = None
    trips: int | None = None
    stopTimes: int | None = None
    routeTypes: dict[str, int] = Field(default_factory=dict)
    tripIdMapAvailable: bool = False
    tripIdMapFetchedAt: datetime | None = None
    tripIdMapSha256: str | None = None
    tripIdMapRecords: int | None = None
    siriTripMappings: int | None = None
    tripIdMapIndexed: bool = False


class SiriFeedStatus(BaseModel):
    enabled: bool
    configured: bool
    health: FeedHealth
    checkedAt: datetime | None = None
    errorCode: str | None = None
    rawAuditEncrypted: bool
    rawRetentionDays: int
    cacheSeconds: float
    maxSourceAgeSeconds: float
    minimumRequestIntervalSeconds: float = 1


class ServiceAlertFeedStatus(BaseModel):
    enabled: bool
    configured: bool
    health: FeedHealth
    checkedAt: datetime | None = None
    feedTimestamp: datetime | None = None
    payloadHash: str | None = None
    errorCode: str | None = None
    currentAlerts: int = 0
    minimumRequestIntervalSeconds: int
    maxSourceAgeSeconds: int
    retentionDays: int


class ServiceAlertAffectedRoute(BaseModel):
    routeId: str
    lineLabel: str
    operatorName: str
    mode: Literal["bus", "rail", "light_rail"]


class ServiceAlertBulletin(BaseModel):
    id: str
    kind: Literal[
        "trip_cancelled",
        "stop_change",
        "route_change",
        "delay",
        "service_change",
        "notice",
    ]
    cause: str
    effect: str
    title: str
    description: str
    startsAt: datetime
    endsAt: datetime
    sourceLabel: str
    exactTripCancellation: bool
    url: str | None = None
    scope: Literal["network", "operator", "route", "stop", "trip"]
    modes: list[Literal["bus", "rail", "light_rail"]]
    affectedRoutes: list[ServiceAlertAffectedRoute]
    affectedRouteCount: int = Field(ge=0)
    affectedStopCount: int = Field(ge=0)
    exactTripCancellationCount: int = Field(ge=0)


class ServiceAlertsResponse(BaseModel):
    status: Literal["current", "unconfigured", "unavailable"]
    environment: Literal["official", "demo"] = "official"
    feedHealth: FeedHealth
    sourceLabel: str
    feedTimestamp: datetime | None = None
    generatedAt: datetime
    totalActive: int = Field(ge=0)
    truncated: bool
    alerts: list[ServiceAlertBulletin]
