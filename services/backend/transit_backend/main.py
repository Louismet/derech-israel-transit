import logging
import statistics
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import FastAPI, Header, HTTPException, Path, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from .accountability import OperatorReliabilityAggregate, OutcomeStore
from .alert_store import AlertLimitError, AlertStore, AlertStoreError
from .apple_app_attest import AppleAppAttestVerifier
from .config import get_settings
from .device_integrity import (
    DeviceIntegrityChallengeError,
    DeviceIntegrityNotConfiguredError,
    DeviceIntegrityRateLimitError,
    DeviceIntegrityRequiredError,
    DeviceIntegrityService,
    DeviceIntegrityStore,
    DeviceIntegrityVerificationError,
    GooglePlayIntegrityVerifier,
    report_confirmation_body_hash,
    report_submission_body_hash,
)
from .feed_sync import CURRENT_ARCHIVE, read_gtfs_metadata, read_trip_id_metadata
from .fixtures import (
    capabilities,
    navigation_plan,
    nearby_points,
    reliability,
)
from .fixtures import journey_point_detail as fixture_journey_point_detail
from .fixtures import (
    route_detail as fixture_route_detail,
)
from .fixtures import (
    route_search as fixture_route_search,
)
from .fixtures import stop_search as fixture_stop_search
from .google_places import (
    GooglePlacesGateway,
    PlaceSearchError,
    PlaceSearchRateLimitError,
)
from .gtfs_history import (
    GTFS_HISTORY_INDEX_FILE,
    GtfsHistoryError,
    GtfsHistoryStore,
    completed_service_day_window,
)
from .issue_patterns import (
    aggregate_area_patterns,
    aggregate_issue_patterns,
    attach_participation_measurements,
)
from .live_overlay import apply_siri_overlay, strip_siri_match_fields
from .models import (
    ActivePassengerReportResponse,
    ContributorReputationResponse,
    DeviceIntegrityAction,
    DeviceIntegrityChallengeRequest,
    DeviceIntegrityChallengeResponse,
    DeviceIntegrityProof,
    GtfsFeedStatus,
    HealthResponse,
    IosAppAttestRegistration,
    IosAppAttestRegistrationResponse,
    JourneyAlertReceipt,
    JourneyAlertSubmission,
    JourneyPointBatchRequest,
    NavigationPlanRequest,
    PlaceSearchResponse,
    ReportConfirmationReceipt,
    ReportConfirmationSubmission,
    ReportReceipt,
    ReportSubmission,
    RouteSearchResponse,
    ServiceAlertBulletin,
    ServiceAlertFeedStatus,
    ServiceAlertsResponse,
    SiriFeedStatus,
    SourceCapability,
    StopDeparturesResponse,
    StopSearchResponse,
)
from .otp import OtpClient, OtpPlanError
from .outcomes import (
    JourneyResolution,
    ReliabilityAggregate,
    aggregate_reliability,
    aggregate_reliability_by_weekday,
)
from .prediction_activation import ActivationPolicy, PredictionActivationStore
from .release_contracts import DATA_ENVIRONMENT_HEADER
from .report_store import (
    ActivePassengerReport,
    DuplicateConfirmationError,
    DuplicateReportError,
    ExpiredReportError,
    MINIMUM_REPUTATION_EVENTS,
    OwnReportConfirmationError,
    ReportNotFoundError,
    ReportRateLimitError,
    ReportStore,
)
from .reporting import POLICY, evaluate_report, event_time_is_current, proximity_bucket
from .schedule_index import (
    INDEX_FILE,
    JourneyPointContext,
    ScheduleIndex,
    ScheduleIndexError,
    distance_meters,
    read_schedule_index_metadata,
)
from .service_alert_store import ServiceAlertStore, ServiceAlertStoreError, matching_alerts
from .service_alerts import ServiceAlert
from .siri import SiriClient, SiriGateway, SiriLiveResult
from .siri_store import SiriAuditStore

LOGGER = logging.getLogger("derech.api")
_RELIABILITY_PERIOD_DAYS = 28
_RELIABILITY_MINIMUM_SCHEDULED = 30
_RELIABILITY_MINIMUM_COVERAGE = 0.30
_RELIABILITY_MINIMUM_DELAY_SAMPLES = 30
_DELAY_DISTRIBUTION_BUCKETS = (
    ("early", "הקדימה ביותר מדקה"),
    ("near_schedule", "מדקה לפני עד 2 דקות אחרי"),
    ("delay_2_5", "2–5 דקות אחרי"),
    ("delay_5_10", "5–10 דקות אחרי"),
    ("delay_10_20", "10–20 דקות אחרי"),
    ("delay_over_20", "יותר מ־20 דקות אחרי"),
)
_DELAY_DISTRIBUTION_DEFINITION = (
    "חלוקה תיאורית של דרך, לא תקן רשמי. מבוססת רק על תצפיות רשמיות "
    "שבהן הרכב זוהה בתחנה."
)


@dataclass(frozen=True)
class _RouteReliabilityPeriod:
    hours: tuple[ReliabilityAggregate, ...]
    scheduled: int
    resolved: int
    operated: int
    ghost_candidates: int
    unknown: int
    conflicting: int
    delay_samples: tuple[int, ...]

    @property
    def coverage_percent(self) -> float:
        return round(self.resolved / self.scheduled * 100, 2) if self.scheduled else 0

    @property
    def observed_operation_percent(self) -> float | None:
        return round(self.operated / self.resolved * 100, 2) if self.resolved else None

    @property
    def median_delay_minutes(self) -> float | None:
        return (
            round(statistics.median(self.delay_samples) / 60, 1)
            if self.delay_samples
            else None
        )

    @property
    def eligible(self) -> bool:
        return (
            self.scheduled >= _RELIABILITY_MINIMUM_SCHEDULED
            and self.resolved / self.scheduled >= _RELIABILITY_MINIMUM_COVERAGE
        )

settings = get_settings()
siri_audit_store = (
    SiriAuditStore(
        settings.siri_audit_path,
        raw_encryption_key=settings.siri_raw_encryption_key,
        raw_retention_days=settings.raw_retention_days,
    )
    if settings.siri_enabled
    else None
)
siri_gateway = (
    SiriGateway(
        SiriClient(
            settings.mot_siri_url or "",
            settings.mot_siri_access_key or "",
            timeout_seconds=settings.siri_timeout_seconds,
        ),
        sink=siri_audit_store,
        cache_seconds=settings.siri_cache_seconds,
        maximum_source_age_seconds=settings.siri_max_source_age_seconds,
    )
    if settings.siri_enabled and settings.siri_configured
    else None
)
service_alert_store = (
    ServiceAlertStore(
        settings.service_alerts_store_path,
        retention_days=settings.service_alerts_retention_days,
    )
    if settings.service_alerts_enabled
    else None
)
report_store = (
    ReportStore(
        settings.report_store_path,
        actor_hash_key=settings.report_actor_hash_key or "",
        maximum_attempts=settings.report_maximum_attempts,
        reputation_retention_days=settings.report_reputation_retention_days,
    )
    if settings.reports_configured
    else None
)
play_integrity_verifier = (
    GooglePlayIntegrityVerifier(
        package_name=settings.google_play_package_name,
        service_account_file=settings.google_application_credentials or "",
        timeout_seconds=settings.google_play_integrity_timeout_seconds,
        maximum_token_age_seconds=(
            settings.google_play_integrity_maximum_token_age_seconds
        ),
        require_licensed=settings.google_play_require_licensed,
    )
    if settings.google_play_integrity_configured
    else None
)
apple_app_attest_verifier = (
    AppleAppAttestVerifier(
        app_id=settings.apple_app_attest_app_id or "",
        environment=settings.apple_app_attest_environment,
        root_certificate_path=settings.apple_app_attest_root_certificate_path,
        receipt_root_certificate_path=(
            settings.apple_app_attest_receipt_root_certificate_path
        ),
    )
    if settings.apple_app_attest_configured
    else None
)
device_integrity_service = (
    DeviceIntegrityService(
        mode=settings.device_integrity_mode,
        store=DeviceIntegrityStore(
            settings.device_integrity_store_path,
            actor_hash_key=settings.report_actor_hash_key or "",
            challenge_ttl_seconds=settings.device_integrity_challenge_ttl_seconds,
            maximum_challenges=settings.report_maximum_attempts,
        ),
        play_verifier=play_integrity_verifier,
        apple_verifier=apple_app_attest_verifier,
    )
    if settings.reports_configured and settings.device_integrity_configured
    else None
)
outcome_store = OutcomeStore(settings.outcome_store_path) if settings.accountability_enabled else None
alert_store = (
    AlertStore(
        settings.alert_store_path,
        actor_hash_key=settings.alert_actor_hash_key or "",
        push_token_encryption_key=settings.push_token_encryption_key or "",
        maximum_active_alerts=settings.alert_maximum_active_per_device,
        record_retention_days=settings.alert_record_retention_days,
    )
    if settings.alerts_configured
    else None
)
place_search_gateway = (
    GooglePlacesGateway(
        settings.google_maps_server_api_key or "",
        settings.google_place_search_cache_path,
        timeout_seconds=settings.google_place_search_timeout_seconds,
        cache_days=settings.google_place_search_cache_days,
        maximum_searches_per_minute=settings.google_place_search_maximum_per_minute,
    )
    if settings.google_place_search_configured
    else None
)
prediction_activation_store = (
    PredictionActivationStore(
        settings.prediction_audit_path,
        policy=ActivationPolicy(
            maximum_forecast_age_hours=settings.prediction_maximum_forecast_age_hours
        ),
    )
    if settings.prediction_activation_configured
    else None
)
app = FastAPI(
    title="Derech API",
    version="0.1.0",
    description="Evidence-aware navigation, reports, reliability, and prediction gateway.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-Device-Attestation",
        "X-Report-Actor",
    ],
    expose_headers=[DATA_ENVIRONMENT_HEADER],
)


def _official_data_mode_available() -> bool:
    return bool(
        settings.otp_enabled
        and settings.schedule_index_enabled
        and _verified_schedule_index_available()
    )


def _verified_schedule_index_available() -> bool:
    if not (settings.gtfs_data_dir / INDEX_FILE).is_file():
        return False
    metadata = read_schedule_index_metadata(settings.gtfs_data_dir)
    source_sha = metadata.get("sourceSha256")
    return bool(
        isinstance(source_sha, str)
        and len(source_sha) == 64
        and all(character in "0123456789abcdef" for character in source_sha.lower())
        and all(
            isinstance(metadata.get(field), int) and metadata[field] > 0
            for field in ("routes", "stops", "trips")
        )
    )


@app.middleware("http")
async def attach_data_environment(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    response = await call_next(request)
    response.headers[DATA_ENVIRONMENT_HEADER] = (
        "official" if _official_data_mode_available() else "demo"
    )
    return response


@app.get("/v1/health", response_model=HealthResponse)
def health() -> HealthResponse:
    schedule_index_available = _verified_schedule_index_available()
    return HealthResponse(
        status="ok",
        environment=settings.environment,
        fixtureMode=not _official_data_mode_available(),
        gtfsConfigured=(settings.gtfs_data_dir / CURRENT_ARCHIVE).exists(),
        siriConfigured=settings.siri_configured,
        siriEnabled=settings.siri_enabled,
        siriRawAuditEncrypted=bool(settings.siri_raw_encryption_key),
        serviceAlertsEnabled=settings.service_alerts_enabled,
        serviceAlertsConfigured=settings.service_alerts_configured,
        otpConfigured=settings.otp_enabled,
        scheduleIndexConfigured=settings.schedule_index_enabled and schedule_index_available,
        reportsEnabled=settings.report_persistence_enabled,
        reportsConfigured=bool(
            settings.reports_configured and schedule_index_available and report_store
        ),
        deviceIntegrityMode=settings.device_integrity_mode,
        deviceIntegrityConfigured=bool(device_integrity_service),
        androidIntegrityConfigured=bool(play_integrity_verifier),
        iosIntegrityConfigured=bool(apple_app_attest_verifier),
        accountabilityEnabled=settings.accountability_enabled,
        accountabilityConfigured=bool(outcome_store and schedule_index_available),
        predictionActivationEnabled=settings.prediction_activation_enabled,
        predictionActivationConfigured=bool(prediction_activation_store),
        activePredictionRoutes=(
            len(prediction_activation_store.active_activations())
            if prediction_activation_store
            else 0
        ),
        alertsEnabled=settings.alerts_enabled,
        alertsConfigured=bool(alert_store and schedule_index_available),
        placeSearchEnabled=settings.google_place_search_enabled,
        placeSearchConfigured=bool(place_search_gateway),
        generatedAt=datetime.now(UTC),
    )


@app.get("/v1/meta/feeds/gtfs", response_model=GtfsFeedStatus)
def gtfs_feed_status() -> GtfsFeedStatus:
    metadata = read_gtfs_metadata(settings.gtfs_data_dir)
    if not metadata:
        return GtfsFeedStatus(available=False)
    summary = metadata["summary"]
    trip_id_metadata = read_trip_id_metadata(settings.gtfs_data_dir)
    index_metadata = read_schedule_index_metadata(settings.gtfs_data_dir)
    trip_id_sha = trip_id_metadata.get("sha256")
    siri_trip_mappings = index_metadata.get("siriTripMappings")
    trip_id_map_indexed = bool(
        isinstance(trip_id_sha, str)
        and trip_id_sha
        and index_metadata.get("tripIdSourceSha256") == trip_id_sha
        and isinstance(siri_trip_mappings, int)
        and not isinstance(siri_trip_mappings, bool)
        and siri_trip_mappings > 0
    )
    return GtfsFeedStatus(
        available=True,
        fetchedAt=metadata["fetched_at"],
        sha256=metadata["sha256"],
        sizeBytes=metadata["size_bytes"],
        sourceLastModified=metadata.get("source_last_modified"),
        agencies=summary["agencies"],
        routes=summary["routes"],
        stops=summary["stops"],
        trips=summary["trips"],
        stopTimes=summary["stop_times"],
        routeTypes=summary["route_types"],
        tripIdMapAvailable=bool(trip_id_metadata),
        tripIdMapFetchedAt=trip_id_metadata.get("fetched_at"),
        tripIdMapSha256=trip_id_sha,
        tripIdMapRecords=trip_id_metadata.get("records"),
        siriTripMappings=siri_trip_mappings,
        tripIdMapIndexed=trip_id_map_indexed,
    )


@app.get("/v1/places/search", response_model=PlaceSearchResponse)
def search_places(
    q: str = Query(min_length=2, max_length=100),
    actor_token: str = Header(alias="X-Report-Actor", min_length=32, max_length=256),
) -> PlaceSearchResponse:
    if place_search_gateway is None:
        raise HTTPException(status_code=503, detail="חיפוש המקומות עדיין אינו מחובר")
    try:
        return place_search_gateway.search(q, actor_token=actor_token)
    except PlaceSearchRateLimitError as error:
        raise HTTPException(status_code=429, detail="בוצעו יותר מדי חיפושי מקום בדקה") from error
    except PlaceSearchError as error:
        raise HTTPException(status_code=502, detail="חיפוש המקומות אינו זמין כרגע") from error


@app.get("/v1/meta/feeds/siri", response_model=SiriFeedStatus)
def siri_feed_status() -> SiriFeedStatus:
    latest = siri_audit_store.latest_health() if siri_audit_store else None
    return SiriFeedStatus(
        enabled=settings.siri_enabled,
        configured=settings.siri_configured,
        health=_siri_capability_health(),
        checkedAt=latest["checkedAt"] if latest else None,
        errorCode=latest["errorCode"] if latest else None,
        rawAuditEncrypted=bool(settings.siri_raw_encryption_key),
        rawRetentionDays=settings.raw_retention_days,
        cacheSeconds=settings.siri_cache_seconds,
        maxSourceAgeSeconds=settings.siri_max_source_age_seconds,
    )


@app.get("/v1/meta/feeds/service-alerts", response_model=ServiceAlertFeedStatus)
def service_alert_feed_status() -> ServiceAlertFeedStatus:
    try:
        latest_health = service_alert_store.latest_health() if service_alert_store else None
        snapshot = service_alert_store.latest_snapshot() if service_alert_store else None
        storage_error = None
    except ServiceAlertStoreError:  # pragma: no cover - defensive local-store isolation
        LOGGER.error("service_alert_status_store_failed")
        latest_health = None
        snapshot = None
        storage_error = "ServiceAlertStoreError"
    return ServiceAlertFeedStatus(
        enabled=settings.service_alerts_enabled,
        configured=settings.service_alerts_configured,
        health="outage" if storage_error else _service_alert_capability_health(),
        checkedAt=latest_health["checkedAt"] if latest_health else None,
        feedTimestamp=snapshot.feed_timestamp if snapshot else None,
        payloadHash=snapshot.payload_hash if snapshot else None,
        errorCode=(
            storage_error
            or (latest_health["errorCode"] if latest_health else None)
        ),
        currentAlerts=len(snapshot.alerts) if snapshot else 0,
        minimumRequestIntervalSeconds=(
            settings.service_alerts_minimum_request_interval_seconds
        ),
        maxSourceAgeSeconds=settings.service_alerts_maximum_source_age_seconds,
        retentionDays=settings.service_alerts_retention_days,
    )


@app.get(
    "/v1/service-alerts",
    response_model=ServiceAlertsResponse,
    response_model_exclude_none=True,
)
def current_service_alerts(
    response: Response,
    limit: int = Query(default=100, ge=1, le=100),
) -> ServiceAlertsResponse:
    """Return only the current healthy official package; stale notices fail closed."""
    response.headers["Cache-Control"] = "no-store, max-age=0"
    response.headers["Pragma"] = "no-cache"
    now = datetime.now(UTC)
    source_label = "הודעות שירות רשמיות · משרד התחבורה"
    health = _service_alert_capability_health()
    if health == "unconfigured":
        return ServiceAlertsResponse(
            status="unconfigured",
            feedHealth="unconfigured",
            sourceLabel=source_label,
            generatedAt=now,
            totalActive=0,
            truncated=False,
            alerts=[],
        )
    if health != "healthy" or service_alert_store is None:
        return ServiceAlertsResponse(
            status="unavailable",
            feedHealth=health,
            sourceLabel=source_label,
            generatedAt=now,
            totalActive=0,
            truncated=False,
            alerts=[],
        )
    try:
        snapshot = service_alert_store.latest_snapshot()
    except ServiceAlertStoreError:
        LOGGER.error("service_alert_public_store_failed")
        return ServiceAlertsResponse(
            status="unavailable",
            feedHealth="outage",
            sourceLabel=source_label,
            generatedAt=now,
            totalActive=0,
            truncated=False,
            alerts=[],
        )
    if snapshot is None:
        return ServiceAlertsResponse(
            status="unavailable",
            feedHealth="outage",
            sourceLabel=source_label,
            generatedAt=now,
            totalActive=0,
            truncated=False,
            alerts=[],
        )

    active = []
    for alert in snapshot.alerts:
        period = next(
            (
                candidate
                for candidate in alert.periods
                if candidate.start_at <= now < candidate.end_at
            ),
            None,
        )
        if period is not None:
            active.append((alert, period))
    active.sort(key=lambda item: _service_alert_sort_key(item[0], item[1].start_at))
    index = (
        ScheduleIndex(settings.gtfs_data_dir / INDEX_FILE)
        if settings.schedule_index_enabled
        else None
    )
    route_cache: dict[str, dict | None] = {}
    bulletins = [
        _service_alert_bulletin(
            alert,
            starts_at=period.start_at,
            ends_at=period.end_at,
            index=index,
            route_cache=route_cache,
        )
        for alert, period in active[:limit]
    ]
    return ServiceAlertsResponse(
        status="current",
        feedHealth="healthy",
        sourceLabel=source_label,
        feedTimestamp=snapshot.feed_timestamp,
        generatedAt=now,
        totalActive=len(active),
        truncated=len(active) > limit,
        alerts=[ServiceAlertBulletin.model_validate(item) for item in bulletins],
    )


@app.get("/v1/nearby")
async def nearby(
    latitude: float = Query(ge=-90, le=90),
    longitude: float = Query(ge=-180, le=180),
    radius_meters: int = Query(default=1000, ge=100, le=5000),
) -> list[dict]:
    if settings.schedule_index_enabled:
        try:
            index = ScheduleIndex(settings.gtfs_data_dir / INDEX_FILE)
            points = index.nearby(latitude, longitude, radius_meters)
            alert_points = _overlay_service_alerts(index, points)
            live_points = await _overlay_live_points(index, alert_points)
            passenger_points = _overlay_passenger_evidence(live_points)
            return _overlay_prediction_advisories(passenger_points)
        except ScheduleIndexError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
    return nearby_points()


@app.get("/v1/routes/search", response_model=RouteSearchResponse)
def search_routes(
    q: str = Query(min_length=1, max_length=80),
    limit: int = Query(default=20, ge=1, le=20),
) -> RouteSearchResponse:
    query = " ".join(q.strip().split())
    if settings.schedule_index_enabled:
        try:
            results = ScheduleIndex(settings.gtfs_data_dir / INDEX_FILE).search_routes(
                query,
                limit=limit,
            )
        except ScheduleIndexError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
    else:
        results = fixture_route_search(query)[:limit]
    return RouteSearchResponse(
        query=query,
        results=results,
        attribution=(
            "לוח הזמנים הרשמי של משרד התחבורה"
            if settings.schedule_index_enabled
            else "נתוני הדגמה מקומיים"
        ),
        generatedAt=datetime.now(UTC),
    )


@app.get("/v1/stops/search", response_model=StopSearchResponse)
def search_stops(
    response: Response,
    q: str = Query(min_length=2, max_length=80),
    limit: int = Query(default=20, ge=1, le=20),
) -> StopSearchResponse:
    query = " ".join(q.strip().split())
    response.headers["Cache-Control"] = "public, max-age=60"
    if settings.schedule_index_enabled:
        try:
            results = ScheduleIndex(settings.gtfs_data_dir / INDEX_FILE).search_stops(
                query,
                limit=limit,
            )
        except ScheduleIndexError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
    else:
        results = fixture_stop_search(query)[:limit]
    return StopSearchResponse(
        query=query,
        results=results,
        attribution=(
            "לוח הזמנים הרשמי של משרד התחבורה"
            if settings.schedule_index_enabled
            else "נתוני הדגמה מקומיים"
        ),
        generatedAt=datetime.now(UTC),
    )


@app.get("/v1/arrivals/{point_id}")
async def arrivals(point_id: str) -> list[dict]:
    if settings.schedule_index_enabled:
        try:
            index = ScheduleIndex(settings.gtfs_data_dir / INDEX_FILE)
            scheduled = index.arrivals(point_id)
            point = {"id": point_id, "arrivals": scheduled}
            alert_points = _overlay_service_alerts(index, [point])
            live_points = await _overlay_live_points(index, alert_points)
            passenger_points = _overlay_passenger_evidence(live_points)
            return _overlay_prediction_advisories(passenger_points)[0]["arrivals"]
        except ScheduleIndexError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
    for point in nearby_points():
        if point["id"] == point_id:
            return point["arrivals"]
    return []


@app.get(
    "/v1/stops/{point_id}",
    response_model=StopDeparturesResponse,
    response_model_exclude_none=True,
)
async def stop_departures(
    response: Response,
    point_id: str = Path(min_length=3, max_length=128),
) -> StopDeparturesResponse:
    """Resolve one official stop and current departures without passenger location."""
    response.headers["Cache-Control"] = "no-store, max-age=0"
    if settings.schedule_index_enabled:
        try:
            index = ScheduleIndex(settings.gtfs_data_dir / INDEX_FILE)
            point = index.stop_detail(point_id)
            if point is None:
                raise HTTPException(status_code=404, detail="התחנה לא נמצאה")
            scheduled = index.arrivals(point_id, limit=12)
            alert_points = _overlay_service_alerts(
                index,
                [{**point, "arrivals": scheduled}],
            )
            live_points = await _overlay_live_points(index, alert_points)
            passenger_points = _overlay_passenger_evidence(live_points)
            resolved = _overlay_prediction_advisories(passenger_points)[0]
        except ScheduleIndexError as error:
            raise HTTPException(
                status_code=503,
                detail="מאגר התחנות אינו זמין כעת",
            ) from error
    else:
        fixture = next(
            (item for item in nearby_points() if item["id"] == point_id),
            None,
        )
        if fixture is None:
            raise HTTPException(status_code=404, detail="התחנה לא נמצאה")
        point = {
            key: fixture[key]
            for key in ("id", "name", "secondaryName", "coordinate", "kind", "modes")
            if key in fixture
        }
        resolved = fixture
    return StopDeparturesResponse(
        point=point,
        arrivals=resolved["arrivals"],
        generatedAt=datetime.now(UTC),
    )


@app.get("/v1/journey-points/{journey_point_id}")
async def journey_point(
    journey_point_id: str = Path(min_length=3, max_length=128),
) -> dict:
    if settings.schedule_index_enabled:
        index_path = settings.gtfs_data_dir / INDEX_FILE
        if not index_path.exists():
            raise HTTPException(
                status_code=503,
                detail="מאגר לוחות הזמנים אינו זמין כעת",
            )
        index = ScheduleIndex(index_path)
        try:
            detail = index.journey_point_detail(journey_point_id)
            if detail is None:
                raise HTTPException(
                    status_code=404,
                    detail="הנסיעה המתוזמנת לא נמצאה",
                )
            point = {**detail["point"], "arrivals": [detail["arrival"]]}
            alert_points = _overlay_service_alerts(index, [point])
            live_points = await _overlay_live_points(index, alert_points)
            passenger_points = _overlay_passenger_evidence(live_points)
            resolved = _overlay_prediction_advisories(passenger_points)[0]
            return {"point": detail["point"], "arrival": resolved["arrivals"][0]}
        except ScheduleIndexError as error:
            raise HTTPException(
                status_code=404,
                detail="הנסיעה המתוזמנת לא נמצאה",
            ) from error
    if detail := _fixture_journey_point(journey_point_id):
        return detail
    raise HTTPException(status_code=404, detail="הנסיעה המתוזמנת לא נמצאה")


@app.post("/v1/journey-points/current")
async def current_journey_points(request: JourneyPointBatchRequest) -> dict:
    if settings.schedule_index_enabled:
        index_path = settings.gtfs_data_dir / INDEX_FILE
        if not index_path.exists():
            raise HTTPException(
                status_code=503,
                detail="מאגר לוחות הזמנים אינו זמין כעת",
            )
        try:
            return await _current_journey_point_batch(
                ScheduleIndex(index_path),
                request.journeyPointIds,
            )
        except ScheduleIndexError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
    journeys = [
        detail
        for journey_point_id in request.journeyPointIds
        if (detail := _fixture_journey_point(journey_point_id)) is not None
    ]
    found = {detail["arrival"]["journeyPointId"] for detail in journeys}
    return {
        "journeys": journeys,
        "missingJourneyPointIds": [
            value for value in request.journeyPointIds if value not in found
        ],
        "generatedAt": datetime.now(UTC).isoformat(),
    }


@app.post("/v1/navigation/plan")
async def plan_route(request: NavigationPlanRequest) -> dict:
    if settings.otp_enabled:
        try:
            schedule_index = (
                ScheduleIndex(settings.gtfs_data_dir / INDEX_FILE)
                if settings.schedule_index_enabled
                else None
            )
            return await OtpClient(settings.otp_graphql_url).plan(
                request,
                journey_point_resolver=(
                    schedule_index.boarding_journey_point if schedule_index else None
                ),
            )
        except OtpPlanError as error:
            raise HTTPException(status_code=error.status_code, detail=str(error)) from error
        except ScheduleIndexError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
    return navigation_plan()


@app.get("/v1/reliability/{line_id}")
def line_reliability(
    line_id: str = Path(min_length=1, max_length=128),
    direction_id: int | None = Query(
        default=None,
        alias="directionId",
        ge=0,
        le=1,
    ),
) -> dict:
    if outcome_store is not None:
        end = datetime.now(UTC)
        current_start = end - timedelta(days=_RELIABILITY_PERIOD_DAYS)
        previous_start = current_start - timedelta(days=_RELIABILITY_PERIOD_DAYS)
        all_current_records = outcome_store.latest(current_start, end, route_id=line_id)
        if not all_current_records:
            return _unmeasured_route_reliability(line_id, direction_id=direction_id)
        all_previous_records = outcome_store.latest(
            previous_start,
            current_start,
            route_id=line_id,
        )
        directions = _reliability_directions(
            line_id,
            all_current_records + all_previous_records,
        )
        if direction_id is not None and not any(
            item["directionId"] == direction_id for item in directions
        ):
            raise HTTPException(
                status_code=404,
                detail="הכיוון לא נמצא בלוח הזמנים או במדגם של הקו",
            )
        current_records = _records_for_direction(all_current_records, direction_id)
        previous_records = _records_for_direction(all_previous_records, direction_id)
        if not current_records:
            route = _route_from_resolution(all_current_records[0])
            return _with_direction_context(
                _learning_reliability(route),
                directions,
                direction_id,
            )
        current = _route_reliability_period(current_records)
        weekdays = aggregate_reliability_by_weekday(
            current_records,
            minimum_scheduled=_RELIABILITY_MINIMUM_SCHEDULED,
            minimum_coverage=_RELIABILITY_MINIMUM_COVERAGE,
        )
        previous = _route_reliability_period(previous_records) if previous_records else None
        comparison_eligible = bool(previous and current.eligible and previous.eligible)
        operation_metric = {
            "label": "נסיעות שפעלו מתוך המדגם שנפתר",
            "value": current.observed_operation_percent,
            "unit": "percent",
        }
        delay_metric = {
            "label": "איחור חציוני שנצפה",
            "value": current.median_delay_minutes,
            "unit": "minutes",
        }
        if (
            comparison_eligible
            and previous
            and current.observed_operation_percent is not None
            and previous.observed_operation_percent is not None
        ):
            operation_metric.update(
                trend=_rounded_difference(
                    current.observed_operation_percent,
                    previous.observed_operation_percent,
                    digits=2,
                ),
                trendDirection="higher_is_better",
            )
        if (
            comparison_eligible
            and previous
            and len(current.delay_samples) >= _RELIABILITY_MINIMUM_DELAY_SAMPLES
            and len(previous.delay_samples) >= _RELIABILITY_MINIMUM_DELAY_SAMPLES
            and current.median_delay_minutes is not None
            and previous.median_delay_minutes is not None
        ):
            delay_metric.update(
                trend=_rounded_difference(
                    current.median_delay_minutes,
                    previous.median_delay_minutes,
                    digits=1,
                ),
                trendDirection="lower_is_better",
            )
        response = {
            "lineId": line_id,
            "lineLabel": current_records[0].route_label,
            "operator": current_records[0].operator_name,
            "mode": current_records[0].mode,
            "periodLabel": "28 הימים האחרונים",
            **(
                {"comparisonPeriodLabel": "לעומת 28 הימים שקדמו להם"}
                if comparison_eligible
                else {}
            ),
            "sampleSize": current.scheduled,
            "coveragePercent": current.coverage_percent,
            "measurementStatus": "eligible" if current.eligible else "learning",
            "unknownCount": current.unknown,
            "conflictingCount": current.conflicting,
            "metrics": [
                operation_metric,
                delay_metric,
                {
                    "label": "מועמדות לאי-הפעלה",
                    "value": current.ghost_candidates,
                    "unit": "count",
                },
                {
                    "label": "נסיעות ללא מספיק ראיות",
                    "value": current.scheduled - current.resolved,
                    "unit": "count",
                },
            ],
            "delayDistribution": _delay_distribution(current),
            "byHour": [
                {
                    "hour": item.hour,
                    "observedPercent": item.observed_operation_percent,
                    "medianDelayMinutes": round(item.median_actual_delay_seconds / 60, 1)
                    if item.median_actual_delay_seconds is not None
                    else None,
                    "coveragePercent": item.evidence_coverage_percent,
                    "sampleSize": item.scheduled_count,
                }
                for item in current.hours
            ],
            "byWeekday": [
                {
                    "weekday": item.weekday,
                    "observedPercent": item.observed_operation_percent,
                    "medianDelayMinutes": round(item.median_actual_delay_seconds / 60, 1)
                    if item.median_actual_delay_seconds is not None
                    else None,
                    "coveragePercent": item.evidence_coverage_percent,
                    "sampleSize": item.scheduled_count,
                    "measurementStatus": item.measurement_status,
                }
                for item in weekdays
            ],
        }
        return _with_direction_context(response, directions, direction_id)
    if settings.schedule_index_enabled:
        return _unmeasured_route_reliability(line_id, direction_id=direction_id)
    route = fixture_route_detail(line_id)
    return (
        _learning_reliability_with_fixture_directions(route, direction_id)
        if route
        else reliability(line_id, direction_id=direction_id)
    )


def _records_for_direction(
    records: tuple[JourneyResolution, ...],
    direction_id: int | None,
) -> tuple[JourneyResolution, ...]:
    if direction_id is None:
        return records
    return tuple(record for record in records if record.direction_id == direction_id)


def _route_from_resolution(record: JourneyResolution) -> dict:
    return {
        "routeId": record.route_id,
        "lineLabel": record.route_label,
        "operatorName": record.operator_name,
        "mode": record.mode,
    }


def _reliability_directions(
    route_id: str,
    records: tuple[JourneyResolution, ...],
) -> list[dict]:
    labels: dict[int, str] = {}
    if settings.schedule_index_enabled:
        try:
            index = ScheduleIndex(settings.gtfs_data_dir / INDEX_FILE)
            labels.update(
                (item["directionId"], item["label"])
                for item in index.route_directions(route_id)
            )
        except (AttributeError, ScheduleIndexError) as error:
            LOGGER.warning("Could not load official route directions: %s", error)
    for record in records:
        if record.direction_id in (0, 1):
            labels.setdefault(record.direction_id, f"כיוון {record.direction_id + 1}")
    return [
        {"directionId": direction_id, "label": labels[direction_id]}
        for direction_id in sorted(labels)
    ]


def _fixture_directions(route: dict) -> list[dict]:
    return [
        {"directionId": direction_id, "label": label}
        for direction_id, label in enumerate(route.get("destinations", [])[:2])
    ]


def _with_direction_context(
    payload: dict,
    directions: list[dict],
    direction_id: int | None,
) -> dict:
    selected = next(
        (item for item in directions if item["directionId"] == direction_id),
        None,
    )
    return {
        **payload,
        "availableDirections": directions,
        "selectedDirectionId": direction_id,
        **({"selectedDirectionLabel": selected["label"]} if selected else {}),
    }


def _learning_reliability_with_fixture_directions(
    route: dict,
    direction_id: int | None,
) -> dict:
    directions = _fixture_directions(route)
    if direction_id is not None and not any(
        item["directionId"] == direction_id for item in directions
    ):
        raise HTTPException(status_code=404, detail="הכיוון לא נמצא בקו הזה")
    return _with_direction_context(
        _learning_reliability(route),
        directions,
        direction_id,
    )


def _route_reliability_period(
    records: tuple[JourneyResolution, ...],
) -> _RouteReliabilityPeriod:
    hours = aggregate_reliability(records)
    return _RouteReliabilityPeriod(
        hours=hours,
        scheduled=sum(item.scheduled_count for item in hours),
        resolved=sum(item.resolved_count for item in hours),
        operated=sum(item.operated_count for item in hours),
        ghost_candidates=sum(item.likely_not_operated_count for item in hours),
        unknown=sum(item.unknown_count for item in hours),
        conflicting=sum(item.conflicting_count for item in hours),
        delay_samples=tuple(
            record.actual_delay_seconds
            for record in records
            if record.actual_delay_seconds is not None
        ),
    )


def _delay_distribution(period: _RouteReliabilityPeriod) -> dict:
    counts = {bucket_id: 0 for bucket_id, _ in _DELAY_DISTRIBUTION_BUCKETS}
    for delay_seconds in period.delay_samples:
        if delay_seconds < -60:
            bucket_id = "early"
        elif delay_seconds <= 120:
            bucket_id = "near_schedule"
        elif delay_seconds <= 300:
            bucket_id = "delay_2_5"
        elif delay_seconds <= 600:
            bucket_id = "delay_5_10"
        elif delay_seconds <= 1200:
            bucket_id = "delay_10_20"
        else:
            bucket_id = "delay_over_20"
        counts[bucket_id] += 1
    sample_size = len(period.delay_samples)
    return {
        "sampleSize": sample_size,
        "measurementStatus": (
            "eligible"
            if period.eligible and sample_size >= _RELIABILITY_MINIMUM_DELAY_SAMPLES
            else "learning"
        ),
        "definition": _DELAY_DISTRIBUTION_DEFINITION,
        "buckets": [
            {
                "id": bucket_id,
                "label": label,
                "count": counts[bucket_id],
                "percent": (
                    round(counts[bucket_id] / sample_size * 100, 1)
                    if sample_size
                    else 0
                ),
            }
            for bucket_id, label in _DELAY_DISTRIBUTION_BUCKETS
        ],
    }


def _rounded_difference(current: float, previous: float, *, digits: int) -> float:
    difference = round(current - previous, digits)
    return 0.0 if difference == 0 else difference


@app.get("/v1/accountability/operators")
def operator_reliability(
    mode: str | None = Query(
        default=None,
        pattern="^(bus|rail|light_rail)$",
    ),
    limit: int = Query(default=50, ge=1, le=100),
) -> dict:
    end = datetime.now(UTC)
    current_start = end - timedelta(days=_RELIABILITY_PERIOD_DAYS)
    previous_start = current_start - timedelta(days=_RELIABILITY_PERIOD_DAYS)
    if outcome_store is None:
        return _operator_reliability_response(
            end,
            (),
            (),
            available=False,
            mode=mode,
            limit=limit,
        )
    current = outcome_store.operator_reliability(current_start, end)
    previous = outcome_store.operator_reliability(previous_start, current_start)
    return _operator_reliability_response(
        end,
        current,
        previous,
        available=True,
        mode=mode,
        limit=limit,
    )


def _operator_reliability_response(
    generated_at: datetime,
    current: tuple[OperatorReliabilityAggregate, ...],
    previous: tuple[OperatorReliabilityAggregate, ...],
    *,
    available: bool,
    mode: str | None,
    limit: int,
) -> dict:
    previous_by_operator = {
        (item.operator_id, item.mode): item
        for item in previous
    }
    filtered = [item for item in current if mode is None or item.mode == mode]
    operators = [
        _operator_reliability_item(
            item,
            previous_by_operator.get((item.operator_id, item.mode)),
        )
        for item in filtered[:limit]
    ]
    has_comparison = any(
        any("trend" in metric for metric in item["metrics"])
        for item in operators
    )
    return {
        "generatedAt": generated_at,
        "periodLabel": "28 הימים האחרונים",
        **(
            {"comparisonPeriodLabel": "לעומת 28 הימים שקדמו להם"}
            if has_comparison
            else {}
        ),
        "available": available,
        "mode": mode,
        "measurementNote": (
            "אין ציון משוקלל או דירוג. כל מפעיל מוצג עם גודל המדגם, כיסוי הראיות "
            "והנסיעות שלא ניתן היה להכריע."
        ),
        "operators": operators,
    }


def _operator_reliability_item(
    current: OperatorReliabilityAggregate,
    previous: OperatorReliabilityAggregate | None,
) -> dict:
    current_eligible = _operator_period_eligible(current)
    previous_eligible = bool(previous and _operator_period_eligible(previous))
    operation_percent = _operator_operation_percent(current)
    average_delay_minutes = _operator_average_delay_minutes(current)
    operation_metric = {
        "label": "נסיעות שפעלו מתוך המדגם שנפתר",
        "value": operation_percent,
        "unit": "percent",
    }
    delay_metric = {
        "label": "איחור ממוצע שנצפה",
        "value": average_delay_minutes,
        "unit": "minutes",
    }
    if previous and current_eligible and previous_eligible:
        previous_operation_percent = _operator_operation_percent(previous)
        if operation_percent is not None and previous_operation_percent is not None:
            operation_metric.update(
                trend=_rounded_difference(
                    operation_percent,
                    previous_operation_percent,
                    digits=2,
                ),
                trendDirection="higher_is_better",
            )
        previous_delay_minutes = _operator_average_delay_minutes(previous)
        if (
            current.delay_sample_count >= _RELIABILITY_MINIMUM_DELAY_SAMPLES
            and previous.delay_sample_count >= _RELIABILITY_MINIMUM_DELAY_SAMPLES
            and average_delay_minutes is not None
            and previous_delay_minutes is not None
        ):
            delay_metric.update(
                trend=_rounded_difference(
                    average_delay_minutes,
                    previous_delay_minutes,
                    digits=1,
                ),
                trendDirection="lower_is_better",
            )
    return {
        "operatorId": current.operator_id,
        "operatorName": current.operator_name,
        "mode": current.mode,
        "sampleSize": current.scheduled_count,
        "coveragePercent": (
            round(current.resolved_count / current.scheduled_count * 100, 2)
            if current.scheduled_count
            else 0
        ),
        "measurementStatus": "eligible" if current_eligible else "learning",
        "unknownCount": current.unknown_count,
        "conflictingCount": current.conflicting_count,
        "metrics": [
            operation_metric,
            delay_metric,
            {
                "label": "מועמדות לאי-הפעלה",
                "value": current.likely_not_operated_count,
                "unit": "count",
            },
        ],
    }


def _operator_period_eligible(item: OperatorReliabilityAggregate) -> bool:
    return (
        item.scheduled_count >= _RELIABILITY_MINIMUM_SCHEDULED
        and item.scheduled_count > 0
        and item.resolved_count / item.scheduled_count >= _RELIABILITY_MINIMUM_COVERAGE
    )


def _operator_operation_percent(item: OperatorReliabilityAggregate) -> float | None:
    return (
        round(item.operated_count / item.resolved_count * 100, 2)
        if item.resolved_count
        else None
    )


def _operator_average_delay_minutes(item: OperatorReliabilityAggregate) -> float | None:
    return (
        round(item.average_actual_delay_seconds / 60, 1)
        if item.average_actual_delay_seconds is not None
        else None
    )


def _unmeasured_route_reliability(
    route_id: str,
    *,
    direction_id: int | None = None,
) -> dict:
    if not settings.schedule_index_enabled:
        raise HTTPException(status_code=404, detail="אין עדיין מדגם אמינות לקו הזה")
    try:
        index = ScheduleIndex(settings.gtfs_data_dir / INDEX_FILE)
        route = index.route_detail(route_id)
        direction_loader = getattr(index, "route_directions", None)
        directions = (
            direction_loader(route_id)
            if route is not None and callable(direction_loader)
            else _fixture_directions(route or {})
        )
    except ScheduleIndexError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    if route is None:
        raise HTTPException(status_code=404, detail="הקו לא נמצא בלוח הזמנים הרשמי")
    if direction_id is not None and not any(
        item["directionId"] == direction_id for item in directions
    ):
        raise HTTPException(status_code=404, detail="הכיוון לא נמצא בלוח הזמנים הרשמי")
    return _with_direction_context(
        _learning_reliability(route),
        directions,
        direction_id,
    )


def _learning_reliability(route: dict) -> dict:
    return {
        "lineId": route["routeId"],
        "lineLabel": route["lineLabel"],
        "operator": route["operatorName"],
        "mode": route["mode"],
        "periodLabel": "עדיין אין מדגם אמינות לקו הזה",
        "sampleSize": 0,
        "coveragePercent": 0,
        "measurementStatus": "learning",
        "unknownCount": 0,
        "conflictingCount": 0,
        "metrics": [
            {"label": "נסיעות שפעלו מתוך המדגם שנפתר", "value": None, "unit": "percent"},
            {"label": "איחור חציוני שנצפה", "value": None, "unit": "minutes"},
            {"label": "מועמדות לאי-הפעלה", "value": None, "unit": "count"},
            {"label": "נסיעות ללא מספיק ראיות", "value": None, "unit": "count"},
        ],
        "delayDistribution": {
            "sampleSize": 0,
            "measurementStatus": "learning",
            "definition": _DELAY_DISTRIBUTION_DEFINITION,
            "buckets": [
                {"id": bucket_id, "label": label, "count": 0, "percent": 0}
                for bucket_id, label in _DELAY_DISTRIBUTION_BUCKETS
            ],
        },
        "byHour": [],
        "byWeekday": _empty_weekday_reliability(),
    }


def _empty_weekday_reliability() -> list[dict]:
    return [
        {
            "weekday": weekday,
            "observedPercent": None,
            "medianDelayMinutes": None,
            "coveragePercent": 0,
            "sampleSize": 0,
            "measurementStatus": "learning",
        }
        for weekday in range(7)
    ]


@app.get("/v1/accountability/issues")
def accountability_issues(
    route_id: str | None = Query(default=None, alias="routeId", max_length=128),
    direction_id: int | None = Query(
        default=None,
        alias="directionId",
        ge=0,
        le=1,
    ),
    days: int = Query(default=28, ge=7, le=90),
    limit: int = Query(default=30, ge=1, le=100),
) -> dict:
    store = report_store
    generated_at = datetime.now(UTC)
    start, end = completed_service_day_window(days, now=generated_at)
    evidence = (
        store.issue_evidence(
            start,
            end,
            route_id=route_id,
            direction_id=direction_id,
        )
        if store
        else ()
    )
    patterns = aggregate_issue_patterns(evidence)[:limit]
    scopes = tuple(
        dict.fromkeys(
            (item.route_id, item.stop_id, item.direction_id)
            for item in patterns
            if item.direction_id in (0, 1)
        )
    )
    participating_counts = (
        store.participating_stop_call_counts(start, end, scopes)
        if store and scopes
        else {}
    )
    scheduled_counts = None
    scheduled_source = None
    history_covered_days = 0
    history_total_days = days
    history_coverage_percent = 0.0
    history_version_count = 0
    if scopes:
        try:
            history = GtfsHistoryStore(
                settings.gtfs_data_dir / GTFS_HISTORY_INDEX_FILE
            ).stop_call_counts(start, end, scopes)
            history_covered_days = history.covered_days
            history_total_days = history.total_days
            history_coverage_percent = history.coverage_percent
            history_version_count = history.version_count
            if history.complete:
                scheduled_counts = history.counts
                scheduled_source = "versioned_gtfs_archive"
        except GtfsHistoryError:
            LOGGER.warning("issue_pattern_gtfs_history_unavailable")
    if scheduled_counts is None and scopes and settings.schedule_index_enabled:
        try:
            scheduled_counts = ScheduleIndex(
                settings.gtfs_data_dir / INDEX_FILE
            ).scheduled_stop_call_counts(start, end, scopes)
            scheduled_source = "current_gtfs_reconstruction"
        except ScheduleIndexError:
            LOGGER.warning("issue_pattern_stop_call_denominator_unavailable")
    patterns = attach_participation_measurements(
        patterns,
        scheduled_counts,
        participating_counts,
        scheduled_source=scheduled_source,
        history_covered_days=history_covered_days,
        history_total_days=history_total_days,
        history_coverage_percent=history_coverage_percent,
        history_version_count=history_version_count,
    )
    return {
        "generatedAt": generated_at,
        "periodLabel": f"{days} הימים המלאים האחרונים",
        "routeId": route_id,
        "directionId": direction_id,
        "available": store is not None,
        "measurementNote": (
            "דפוס מאומת דורש אירועים נפרדים עם לפחות שני אישורים עצמאיים לכל אירוע. "
            "אחוז אירוע מתפרסם רק מתוך קריאות תחנה שבהן נוסעים השתתפו, ולעולם אינו מוצג כשיעור כשל של השירות."
        ),
        "patterns": [
            {
                "id": item.id,
                "reportType": item.report_type,
                "routeId": item.route_id,
                "routeLabel": item.route_label,
                "operatorId": item.operator_id,
                "operatorName": item.operator_name,
                "mode": item.mode,
                "stopId": item.stop_id,
                "stopName": item.stop_name,
                "latitude": item.latitude,
                "longitude": item.longitude,
                "reportCount": item.report_count,
                "affectedJourneys": item.affected_journeys,
                "corroboratedIncidents": item.corroborated_incidents,
                "independentConfirmations": item.independent_confirmations,
                "peakHour": item.peak_hour,
                "measurementStatus": item.measurement_status,
                "directionId": item.direction_id,
                "directionLabel": item.direction_label,
                "scheduledStopCalls": item.scheduled_stop_calls,
                "scheduledStopCallsSource": item.scheduled_stop_calls_source,
                "scheduleHistoryCoveredDays": item.schedule_history_covered_days,
                "scheduleHistoryTotalDays": item.schedule_history_total_days,
                "scheduleHistoryCoveragePercent": (
                    item.schedule_history_coverage_percent
                ),
                "scheduleHistoryVersionCount": item.schedule_history_version_count,
                "participatingStopCalls": item.participating_stop_calls,
                "participationCoveragePercent": item.participation_coverage_percent,
                "corroboratedIncidentPercentOfParticipatingCalls": (
                    item.corroborated_incident_percent_of_participating_calls
                ),
                "rateMeasurementStatus": item.rate_measurement_status,
            }
            for item in patterns
        ],
        "areas": [
            {
                "id": item.id,
                "reportType": item.report_type,
                "latitude": item.latitude,
                "longitude": item.longitude,
                "stopCount": item.stop_count,
                "routeCount": item.route_count,
                "reportCount": item.report_count,
                "affectedJourneys": item.affected_journeys,
                "corroboratedIncidents": item.corroborated_incidents,
                "measurementStatus": item.measurement_status,
                "stopNames": item.stop_names,
                "routeLabels": item.route_labels,
                "operatorNames": item.operator_names,
            }
            for item in aggregate_area_patterns(evidence)[:limit]
        ],
    }


@app.post("/v1/alerts/journeys", response_model=JourneyAlertReceipt)
def create_journey_alert(
    alert: JourneyAlertSubmission,
    actor_token: str = Header(alias="X-Report-Actor", min_length=32, max_length=256),
) -> JourneyAlertReceipt:
    if alert_store is None:
        raise HTTPException(status_code=503, detail="התראות לנסיעות עדיין אינן מוגדרות בשרת")
    context = _report_context(alert.journeyPointId)
    try:
        return alert_store.subscribe(
            alert,
            context,
            actor_token=actor_token,
            received_at=datetime.now(UTC),
        )
    except AlertLimitError as error:
        raise HTTPException(status_code=429, detail="נשמרו יותר מדי התראות פעילות") from error
    except AlertStoreError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.post("/v1/reports", response_model=ReportReceipt)
def submit_report(
    report: ReportSubmission,
    actor_token: str = Header(alias="X-Report-Actor", min_length=32, max_length=256),
) -> ReportReceipt:
    store = _require_report_store()
    context = _report_context(report.journeyPointId)
    proximity = distance_meters(
        report.location.latitude,
        report.location.longitude,
        context.latitude,
        context.longitude,
    )
    received_at = datetime.now(UTC)
    decision = evaluate_report(
        report,
        expected_at=context.scheduled_at,
        proximity_meters=proximity,
        now=received_at,
    )
    device_attested = (
        _verify_device_integrity(
            actor_token=actor_token,
            action=DeviceIntegrityAction.REPORT_SUBMIT,
            body_hash=report_submission_body_hash(report),
            proof=report.integrityProof,
            now=received_at,
        )
        if decision.accepted
        else False
    )
    try:
        return store.submit(
            report,
            decision,
            actor_token=actor_token,
            received_at=received_at,
            device_attested=device_attested,
            context=context,
        )
    except DuplicateReportError as error:
        raise HTTPException(status_code=409, detail="כבר התקבל דיווח מהמכשיר הזה לנסיעה") from error
    except ReportRateLimitError as error:
        raise HTTPException(status_code=429, detail="נשלחו יותר מדי דיווחים בזמן קצר") from error


@app.post(
    "/v1/integrity/challenges",
    response_model=DeviceIntegrityChallengeResponse,
)
def create_device_integrity_challenge(
    request: DeviceIntegrityChallengeRequest,
    actor_token: str = Header(alias="X-Report-Actor", min_length=32, max_length=256),
) -> DeviceIntegrityChallengeResponse:
    if device_integrity_service is None:
        raise HTTPException(status_code=503, detail="אימות האפליקציה עדיין אינו מוגדר בשרת")
    if (
        request.action == DeviceIntegrityAction.IOS_REGISTER
        and device_integrity_service.apple_verifier is None
    ):
        raise HTTPException(status_code=503, detail="אימות iPhone עדיין אינו מוגדר בשרת")
    try:
        challenge = device_integrity_service.issue_challenge(
            actor_token=actor_token,
            action=request.action,
            body_hash=request.bodyHash,
            now=datetime.now(UTC),
        )
    except DeviceIntegrityRateLimitError as error:
        raise HTTPException(status_code=429, detail="נשלחו יותר מדי בקשות אימות בזמן קצר") from error
    return DeviceIntegrityChallengeResponse(
        id=challenge.id,
        challenge=challenge.challenge,
        expiresAt=challenge.expires_at,
    )


@app.post(
    "/v1/integrity/ios/registrations",
    response_model=IosAppAttestRegistrationResponse,
)
def register_ios_app_attest_key(
    registration: IosAppAttestRegistration,
    actor_token: str = Header(alias="X-Report-Actor", min_length=32, max_length=256),
) -> IosAppAttestRegistrationResponse:
    if device_integrity_service is None:
        raise HTTPException(status_code=503, detail="אימות iPhone עדיין אינו מוגדר בשרת")
    try:
        receipt = device_integrity_service.register_ios_key(
            actor_token=actor_token,
            challenge_id=registration.challengeId,
            key_id=registration.keyId,
            attestation_object=registration.attestationObject,
            now=datetime.now(UTC),
        )
    except DeviceIntegrityChallengeError as error:
        raise HTTPException(status_code=409, detail="בקשת האימות פגה או כבר שומשה") from error
    except DeviceIntegrityVerificationError as error:
        raise HTTPException(status_code=403, detail="לא ניתן לאמת את גרסת ה-iPhone") from error
    except DeviceIntegrityNotConfiguredError as error:
        raise HTTPException(status_code=503, detail="אימות iPhone אינו זמין כרגע") from error
    return IosAppAttestRegistrationResponse(
        registered=True,
        environment=receipt.environment,
        registeredAt=receipt.registered_at,
    )


@app.get("/v1/reports/active", response_model=list[ActivePassengerReportResponse])
def active_passenger_reports(
    response: Response,
    journey_point_id: str = Query(alias="journeyPointId", min_length=3, max_length=128),
    actor_token: str = Header(alias="X-Report-Actor", min_length=32, max_length=256),
) -> list[ActivePassengerReportResponse]:
    response.headers["Cache-Control"] = "no-store"
    reports = _require_report_store().active_reports_for_actor(
        journey_point_id,
        actor_token=actor_token,
        now=datetime.now(UTC),
    )
    return [_active_report_response(report) for report in reports]


@app.post(
    "/v1/reports/active/current",
    response_model=list[ActivePassengerReportResponse],
)
def current_active_passenger_reports(
    request: JourneyPointBatchRequest,
    response: Response,
    actor_token: str = Header(alias="X-Report-Actor", min_length=32, max_length=256),
) -> list[ActivePassengerReportResponse]:
    response.headers["Cache-Control"] = "no-store"
    reports = _require_report_store().active_report_candidates_for_actor(
        request.journeyPointIds,
        actor_token=actor_token,
        now=datetime.now(UTC),
    )
    return [_active_report_response(report) for report in reports]


@app.get("/v1/contributors/me/reputation", response_model=ContributorReputationResponse)
def contributor_reputation(
    response: Response,
    actor_token: str = Header(alias="X-Report-Actor", min_length=32, max_length=256),
) -> ContributorReputationResponse:
    response.headers["Cache-Control"] = "no-store"
    reputation = _require_report_store().contributor_reputation(actor_token)
    return ContributorReputationResponse(
        activeContributions=reputation.active_contributions,
        verifiedEvents=reputation.verified_events,
        correctEvents=reputation.correct_events,
        incorrectEvents=reputation.incorrect_events,
        verifiedAccuracyPercent=reputation.verified_accuracy_percent,
        status=reputation.status,
        statusLabel=reputation.status_label,
        historyEligible=reputation.history_eligible,
        historyMinimumEvents=MINIMUM_REPUTATION_EVENTS,
        canStrengthenReports=False,
        measurementNote=(
            "רק התאמה לראיה רשמית מאוחרת נספרת. ההיסטוריה לא מחזקת דיווח "
            "לפני חיבור אימות מכשיר אמיתי."
        ),
    )


@app.post(
    "/v1/reports/{report_id}/confirmations",
    response_model=ReportConfirmationReceipt,
)
def confirm_report(
    report_id: str,
    confirmation: ReportConfirmationSubmission,
    actor_token: str = Header(alias="X-Report-Actor", min_length=32, max_length=256),
) -> ReportConfirmationReceipt:
    store = _require_report_store()
    try:
        target = store.target_for_confirmation(report_id)
        context = _report_context(target["journeyPointId"])
        proximity = distance_meters(
            confirmation.location.latitude,
            confirmation.location.longitude,
            context.latitude,
            context.longitude,
        )
        if confirmation.horizontalAccuracyMeters > POLICY.maximum_accuracy_meters:
            raise HTTPException(status_code=422, detail="דיוק המיקום אינו מספיק לאישור")
        if proximity > POLICY.maximum_proximity_meters:
            raise HTTPException(status_code=422, detail="אפשר לאשר רק כשנמצאים ליד התחנה")
        received_at = datetime.now(UTC)
        if not event_time_is_current(confirmation.occurredAt, now=received_at):
            raise HTTPException(
                status_code=422,
                detail="שעת האישור אינה תואמת לזמן הקבלה בשרת",
            )
        device_attested = _verify_device_integrity(
            actor_token=actor_token,
            action=DeviceIntegrityAction.REPORT_CONFIRM,
            body_hash=report_confirmation_body_hash(report_id, confirmation),
            proof=confirmation.integrityProof,
            now=received_at,
        )
        return store.confirm(
            report_id,
            confirmation,
            actor_token=actor_token,
            proximity_bucket=proximity_bucket(proximity),
            received_at=received_at,
            device_attested=device_attested,
        )
    except ReportNotFoundError as error:
        raise HTTPException(status_code=404, detail="הדיווח לא נמצא") from error
    except OwnReportConfirmationError as error:
        raise HTTPException(status_code=409, detail="אי אפשר לאשר דיווח מאותו מכשיר") from error
    except DuplicateConfirmationError as error:
        raise HTTPException(status_code=409, detail="המכשיר כבר אישר את הדיווח") from error
    except ExpiredReportError as error:
        raise HTTPException(status_code=410, detail="תוקף הדיווח הסתיים") from error
    except ReportRateLimitError as error:
        raise HTTPException(status_code=429, detail="נשלחו יותר מדי דיווחים בזמן קצר") from error


def _verify_device_integrity(
    *,
    actor_token: str,
    action: DeviceIntegrityAction,
    body_hash: str,
    proof: DeviceIntegrityProof | None,
    now: datetime,
) -> bool:
    if settings.device_integrity_mode == "disabled":
        return False
    if device_integrity_service is None:
        if proof is not None or settings.device_integrity_mode == "enforced":
            raise HTTPException(status_code=503, detail="אימות האפליקציה אינו זמין כרגע")
        return False
    try:
        return device_integrity_service.verify_action(
            actor_token=actor_token,
            action=action,
            body_hash=body_hash,
            proof=proof,
            now=now,
        )
    except DeviceIntegrityRequiredError as error:
        raise HTTPException(status_code=403, detail="נדרש אימות של גרסת האפליקציה") from error
    except DeviceIntegrityChallengeError as error:
        raise HTTPException(status_code=409, detail="בקשת האימות פגה או כבר שומשה") from error
    except DeviceIntegrityVerificationError as error:
        raise HTTPException(status_code=403, detail="לא ניתן לאמת את גרסת האפליקציה") from error
    except DeviceIntegrityNotConfiguredError as error:
        raise HTTPException(status_code=503, detail="אימות האפליקציה אינו זמין כרגע") from error


@app.get("/v1/meta/capabilities", response_model=list[SourceCapability])
def source_capabilities() -> list[SourceCapability]:
    items = capabilities()
    health = _siri_capability_health()
    service_alert_health = _service_alert_capability_health()
    for item in items:
        item["serviceAlertsHealth"] = service_alert_health
        if settings.service_alerts_configured:
            item["cancellations"] = True
        if item["sourceId"] in {"mot-bus", "israel-rail"}:
            item["feedHealth"] = health
            if health == "unconfigured":
                item["note"] = "חיבור SIRI נתמך אך טרם הוגדר בשרת"
    return [SourceCapability.model_validate(item) for item in items]


async def _overlay_live_points(
    index: ScheduleIndex, points: list[dict]
) -> list[dict]:
    if not points:
        return points
    if not settings.siri_enabled:
        return strip_siri_match_fields(points)
    refs = index.monitoring_refs(point["id"] for point in points)
    if not refs:
        return strip_siri_match_fields(points)
    if siri_gateway is None:
        live = SiriLiveResult(
            health="unconfigured",
            visits=(),
            response_timestamp=None,
            payload_hash=None,
            cached=False,
            error_code="SiriNotConfigured",
        )
    else:
        live = await siri_gateway.get(refs.values())
    return apply_siri_overlay(points, refs, live)


def _overlay_service_alerts(index: ScheduleIndex, points: list[dict]) -> list[dict]:
    if (
        not points
        or service_alert_store is None
        or _service_alert_capability_health() != "healthy"
    ):
        return points
    try:
        snapshot = service_alert_store.latest_snapshot()
    except ServiceAlertStoreError:  # pragma: no cover - defensive local-store isolation
        LOGGER.error("service_alert_overlay_store_failed")
        return points
    if snapshot is None:
        return points
    instant = datetime.now(UTC)
    for point in points:
        for arrival in point.get("arrivals", []):
            journey_point_id = arrival.get("journeyPointId")
            if not isinstance(journey_point_id, str):
                continue
            context = index.journey_point_context(journey_point_id)
            if context is None:
                continue
            siri_trip_id = arrival.get("siriJourneyRef")
            alerts = matching_alerts(
                snapshot,
                agency_id=context.operator_id,
                route_id=context.route_id,
                stop_ids=(context.stop_id,),
                siri_trip_id=(siri_trip_id if isinstance(siri_trip_id, str) else None),
                at=instant,
            )
            notices = sorted(
                (
                    _service_alert_notice(
                        alert,
                        route_id=context.route_id,
                        stop_id=context.stop_id,
                        siri_trip_id=(
                            siri_trip_id if isinstance(siri_trip_id, str) else None
                        ),
                        at=instant,
                    )
                    for alert in alerts
                ),
                key=lambda notice: (
                    {
                        "trip_cancelled": 0,
                        "stop_change": 1,
                        "route_change": 2,
                        "delay": 3,
                        "service_change": 4,
                        "notice": 5,
                    }[notice["kind"]],
                    notice["id"],
                ),
            )[:5]
            if notices:
                arrival["officialServiceAlerts"] = notices
    return points


def _service_alert_notice(
    alert: ServiceAlert,
    *,
    route_id: str | None,
    stop_id: str,
    siri_trip_id: str | None,
    at: datetime,
) -> dict[str, object]:
    active_period = next(
        period for period in alert.periods if period.start_at <= at < period.end_at
    )
    exact_cancellation = bool(
        siri_trip_id
        and any(
            selector.trip_id == siri_trip_id
            and selector.trip_relationship == "CANCELED"
            for selector in alert.selectors
        )
    )
    stop_change = alert.effect == "STOP_MOVED" and any(
        selector.stop_id == stop_id
        and (selector.route_id is None or selector.route_id == route_id)
        for selector in alert.selectors
    )
    kind = _service_alert_kind(
        alert,
        exact_cancellation=exact_cancellation,
        stop_change=stop_change,
    )
    notice: dict[str, object] = {
        "id": alert.alert_id,
        "kind": kind,
        "cause": alert.cause,
        "effect": alert.effect,
        "title": alert.header_he,
        "description": alert.description_he,
        "startsAt": active_period.start_at.isoformat(),
        "endsAt": active_period.end_at.isoformat(),
        "sourceLabel": "הודעת שירות רשמית · משרד התחבורה",
        "exactTripCancellation": exact_cancellation,
    }
    if alert.url_he:
        notice["url"] = alert.url_he
    return notice


def _service_alert_kind(
    alert: ServiceAlert,
    *,
    exact_cancellation: bool,
    stop_change: bool,
) -> str:
    if exact_cancellation:
        return "trip_cancelled"
    if stop_change:
        return "stop_change"
    if alert.effect in {"DETOUR", "STOP_MOVED"}:
        return "route_change"
    if alert.effect == "SIGNIFICANT_DELAYS":
        return "delay"
    if alert.effect in {
        "NO_SERVICE",
        "REDUCED_SERVICE",
        "ADDITIONAL_SERVICE",
        "MODIFIED_SERVICE",
    }:
        return "service_change"
    return "notice"


def _service_alert_sort_key(alert: ServiceAlert, starts_at: datetime) -> tuple:
    exact_cancellation = any(
        selector.trip_id and selector.trip_relationship == "CANCELED"
        for selector in alert.selectors
    )
    stop_change = alert.effect == "STOP_MOVED" and any(
        selector.stop_id for selector in alert.selectors
    )
    kind = _service_alert_kind(
        alert,
        exact_cancellation=exact_cancellation,
        stop_change=stop_change,
    )
    return (
        {
            "trip_cancelled": 0,
            "stop_change": 1,
            "route_change": 2,
            "delay": 3,
            "service_change": 4,
            "notice": 5,
        }[kind],
        starts_at,
        alert.alert_id,
    )


def _service_alert_bulletin(
    alert: ServiceAlert,
    *,
    starts_at: datetime,
    ends_at: datetime,
    index: ScheduleIndex | None,
    route_cache: dict[str, dict | None],
) -> dict[str, object]:
    route_ids = sorted(
        {
            route_id
            for selector in alert.selectors
            for route_id in (selector.route_id, selector.trip_route_id)
            if route_id
        }
    )
    stop_ids = {selector.stop_id for selector in alert.selectors if selector.stop_id}
    cancelled_trip_ids = {
        selector.trip_id
        for selector in alert.selectors
        if selector.trip_id and selector.trip_relationship == "CANCELED"
    }
    exact_cancellation = bool(cancelled_trip_ids)
    affected_routes: list[dict[str, object]] = []
    modes: set[str] = set()
    for route_id in route_ids[:12]:
        if route_id not in route_cache:
            if index is None:
                route_cache[route_id] = None
            else:
                try:
                    route_cache[route_id] = index.route_detail(route_id)
                except ScheduleIndexError:
                    LOGGER.error("service_alert_route_catalog_unavailable")
                    route_cache[route_id] = None
        route = route_cache[route_id]
        if route is None:
            continue
        mode = route.get("mode")
        if mode not in {"bus", "rail", "light_rail"}:
            continue
        modes.add(mode)
        affected_routes.append(
            {
                "routeId": route_id,
                "lineLabel": route.get("lineLabel") or route_id,
                "operatorName": route.get("operatorName") or "מפעיל לא ידוע",
                "mode": mode,
            }
        )
    if any(selector.agency_id == "1" for selector in alert.selectors):
        modes.update(("bus", "rail", "light_rail"))

    if cancelled_trip_ids:
        scope = "trip"
    elif stop_ids:
        scope = "stop"
    elif route_ids:
        scope = "route"
    elif any(
        selector.agency_id and selector.agency_id != "1"
        for selector in alert.selectors
    ):
        scope = "operator"
    else:
        scope = "network"
    kind = _service_alert_kind(
        alert,
        exact_cancellation=exact_cancellation,
        stop_change=alert.effect == "STOP_MOVED" and bool(stop_ids),
    )
    bulletin: dict[str, object] = {
        "id": alert.alert_id,
        "kind": kind,
        "cause": alert.cause,
        "effect": alert.effect,
        "title": alert.header_he,
        "description": alert.description_he,
        "startsAt": starts_at,
        "endsAt": ends_at,
        "sourceLabel": "הודעות שירות רשמיות · משרד התחבורה",
        "exactTripCancellation": exact_cancellation,
        "scope": scope,
        "modes": sorted(modes),
        "affectedRoutes": affected_routes,
        "affectedRouteCount": len(route_ids),
        "affectedStopCount": len(stop_ids),
        "exactTripCancellationCount": len(cancelled_trip_ids),
    }
    if alert.url_he:
        bulletin["url"] = alert.url_he
    return bulletin


def _overlay_prediction_advisories(points: list[dict]) -> list[dict]:
    if prediction_activation_store is None:
        return points
    instant = datetime.now(UTC)
    for point in points:
        for arrival in point.get("arrivals", []):
            try:
                advisory = prediction_activation_store.advisory_for_journey_point(
                    arrival["journeyPointId"],
                    now=instant,
                    channel="nearby",
                    current_status=arrival.get("status", "scheduled_only"),
                )
            except Exception:
                LOGGER.exception("prediction_advisory_failed")
                advisory = None
            if advisory is not None:
                arrival["riskAdvisory"] = advisory.as_api()
    return points


def _overlay_passenger_evidence(points: list[dict]) -> list[dict]:
    if report_store is None or not points:
        return points
    arrivals = [
        arrival
        for point in points
        for arrival in point.get("arrivals", [])
        if isinstance(arrival.get("journeyPointId"), str)
    ]
    if not arrivals:
        return points
    try:
        evidence_by_point = report_store.active_evidence_for_journey_points(
            (arrival["journeyPointId"] for arrival in arrivals),
            now=datetime.now(UTC),
        )
    except Exception:
        LOGGER.exception("passenger_evidence_overlay_failed")
        return points
    for arrival in arrivals:
        summaries = evidence_by_point.get(arrival["journeyPointId"], ())
        active_types = {summary.report_type for summary in summaries}
        conflicting_types: set[str] = set()
        if "arrived" in active_types and "did_not_arrive" in active_types:
            conflicting_types.update(("arrived", "did_not_arrive"))
        if "arrived" in active_types and "passed_without_stopping" in active_types:
            conflicting_types.update(("arrived", "passed_without_stopping"))
        notices = [
            {
                "type": summary.report_type,
                "reportCount": summary.report_count,
                "supporterCount": summary.supporter_count,
                "disagreementCount": summary.disagreement_count,
                "agreementStatus": (
                    "disputed"
                    if summary.report_type in conflicting_types
                    else summary.agreement_status
                ),
                "occurredAt": summary.occurred_at.isoformat(),
                "expiresAt": summary.expires_at.isoformat(),
            }
            for summary in summaries
        ]
        if notices:
            arrival["communityEvidence"] = notices
        confirmed_arrival = next(
            (
                notice
                for notice in notices
                if notice["type"] == "arrived"
                and notice["agreementStatus"] == "supported"
            ),
            None,
        )
        if confirmed_arrival and arrival.get("status") in {
            "scheduled_only",
            "data_unavailable",
            "learning",
        }:
            arrival["status"] = "confirmed"
    return points


async def _current_journey_point_batch(
    index: ScheduleIndex,
    journey_point_ids: list[str],
) -> dict:
    scheduled_points: list[dict] = []
    missing: list[str] = []
    for journey_point_id in journey_point_ids:
        detail = index.journey_point_detail(journey_point_id)
        if detail is None:
            missing.append(journey_point_id)
            continue
        scheduled_points.append({
            **detail["point"],
            "arrivals": [detail["arrival"]],
        })
    alert_points = _overlay_service_alerts(index, scheduled_points)
    live_points = await _overlay_live_points(index, alert_points)
    passenger_points = _overlay_passenger_evidence(live_points)
    resolved_points = _overlay_prediction_advisories(passenger_points)
    return {
        "journeys": [
            {
                "point": {
                    key: value
                    for key, value in point.items()
                    if key != "arrivals"
                },
                "arrival": point["arrivals"][0],
            }
            for point in resolved_points
        ],
        "missingJourneyPointIds": missing,
        "generatedAt": datetime.now(UTC).isoformat(),
    }


def _fixture_journey_point(journey_point_id: str) -> dict | None:
    if detail := fixture_journey_point_detail(journey_point_id):
        return detail
    for point in nearby_points():
        for arrival in point["arrivals"]:
            if arrival["journeyPointId"] == journey_point_id:
                return {
                    "point": {
                        key: point[key]
                        for key in ("id", "name", "secondaryName", "coordinate", "kind")
                        if key in point
                    },
                    "arrival": arrival,
                }
    return None


def _siri_capability_health() -> str:
    if not settings.siri_enabled or not settings.siri_configured:
        return "unconfigured"
    if siri_audit_store and (latest := siri_audit_store.latest_health()):
        return latest["status"] or "delayed"
    return "delayed"


def _service_alert_capability_health() -> str:
    if not settings.service_alerts_enabled or not settings.service_alerts_configured:
        return "unconfigured"
    if service_alert_store is None:
        return "delayed"
    try:
        latest = service_alert_store.latest_health()
        if latest and latest["status"] == "outage":
            return "outage"
        snapshot = service_alert_store.latest_snapshot()
    except ServiceAlertStoreError:  # pragma: no cover - defensive local-store isolation
        LOGGER.error("service_alert_health_store_failed")
        return "outage"
    if snapshot is None:
        return "delayed"
    age_seconds = (datetime.now(UTC) - snapshot.feed_timestamp).total_seconds()
    if age_seconds < -60 or age_seconds > settings.service_alerts_maximum_source_age_seconds:
        return "delayed"
    return latest["status"] if latest and latest["status"] == "healthy" else "delayed"


def _require_report_store() -> ReportStore:
    if report_store is None:
        raise HTTPException(status_code=503, detail="שמירת דיווחי נוסעים טרם הוגדרה בשרת")
    return report_store


def _active_report_response(
    report: ActivePassengerReport,
) -> ActivePassengerReportResponse:
    return ActivePassengerReportResponse(
        id=report.report_id,
        journeyPointId=report.journey_point_id,
        type=report.report_type,
        occurredAt=report.occurred_at,
        expiresAt=report.expires_at,
        independentConfirmations=report.independent_confirmations,
        agreementStatus=report.agreement_status,
    )


def _report_context(journey_point_id: str) -> JourneyPointContext:
    index_path = settings.gtfs_data_dir / INDEX_FILE
    if not index_path.exists():
        raise HTTPException(status_code=503, detail="מאגר לוחות הזמנים אינו זמין כעת")
    try:
        context = ScheduleIndex(index_path).journey_point_context(journey_point_id)
    except ScheduleIndexError as error:
        raise HTTPException(status_code=404, detail="הנסיעה המתוזמנת לא נמצאה") from error
    if context is None:
        raise HTTPException(status_code=404, detail="הנסיעה המתוזמנת לא נמצאה")
    return context
