from datetime import UTC, datetime

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .feed_sync import CURRENT_ARCHIVE, read_gtfs_metadata
from .fixtures import capabilities, navigation_plan, nearby_points, reliability
from .live_overlay import apply_siri_overlay
from .models import (
    GtfsFeedStatus,
    HealthResponse,
    NavigationPlanRequest,
    ReportReceipt,
    ReportSubmission,
    SiriFeedStatus,
    SourceCapability,
)
from .otp import OtpClient, OtpPlanError
from .reporting import evaluate_report
from .schedule_index import INDEX_FILE, ScheduleIndex, ScheduleIndexError
from .siri import SiriClient, SiriGateway, SiriLiveResult
from .siri_store import SiriAuditStore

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
    allow_headers=["Authorization", "Content-Type", "X-Device-Attestation"],
)


@app.get("/v1/health", response_model=HealthResponse)
def health() -> HealthResponse:
    schedule_index_available = (settings.gtfs_data_dir / INDEX_FILE).exists()
    return HealthResponse(
        status="ok",
        environment=settings.environment,
        fixtureMode=not (settings.otp_enabled and settings.schedule_index_enabled),
        gtfsConfigured=(settings.gtfs_data_dir / CURRENT_ARCHIVE).exists(),
        siriConfigured=settings.siri_configured,
        siriEnabled=settings.siri_enabled,
        siriRawAuditEncrypted=bool(settings.siri_raw_encryption_key),
        otpConfigured=settings.otp_enabled,
        scheduleIndexConfigured=settings.schedule_index_enabled and schedule_index_available,
        generatedAt=datetime.now(UTC),
    )


@app.get("/v1/meta/feeds/gtfs", response_model=GtfsFeedStatus)
def gtfs_feed_status() -> GtfsFeedStatus:
    metadata = read_gtfs_metadata(settings.gtfs_data_dir)
    if not metadata:
        return GtfsFeedStatus(available=False)
    summary = metadata["summary"]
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
    )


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
            return await _overlay_live_points(index, points)
        except ScheduleIndexError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
    return nearby_points()


@app.get("/v1/arrivals/{point_id}")
async def arrivals(point_id: str) -> list[dict]:
    if settings.schedule_index_enabled:
        try:
            index = ScheduleIndex(settings.gtfs_data_dir / INDEX_FILE)
            scheduled = index.arrivals(point_id)
            point = {"id": point_id, "arrivals": scheduled}
            return (await _overlay_live_points(index, [point]))[0]["arrivals"]
        except ScheduleIndexError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
    for point in nearby_points():
        if point["id"] == point_id:
            return point["arrivals"]
    return []


@app.post("/v1/navigation/plan")
async def plan_route(request: NavigationPlanRequest) -> dict:
    if settings.otp_enabled:
        try:
            return await OtpClient(settings.otp_graphql_url).plan(request)
        except OtpPlanError as error:
            raise HTTPException(status_code=error.status_code, detail=str(error)) from error
    return navigation_plan()


@app.get("/v1/reliability/{line_id}")
def line_reliability(line_id: str) -> dict:
    return reliability(line_id)


@app.post("/v1/reports", response_model=ReportReceipt)
def submit_report(report: ReportSubmission) -> ReportReceipt:
    return evaluate_report(report)


@app.get("/v1/meta/capabilities", response_model=list[SourceCapability])
def source_capabilities() -> list[SourceCapability]:
    items = capabilities()
    health = _siri_capability_health()
    for item in items:
        if item["sourceId"] in {"mot-bus", "israel-rail"}:
            item["feedHealth"] = health
            if health == "unconfigured":
                item["note"] = "חיבור SIRI נתמך אך טרם הוגדר בשרת"
    return [SourceCapability.model_validate(item) for item in items]


async def _overlay_live_points(
    index: ScheduleIndex, points: list[dict]
) -> list[dict]:
    if not settings.siri_enabled or not points:
        return points
    refs = index.monitoring_refs(point["id"] for point in points)
    if not refs:
        return points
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


def _siri_capability_health() -> str:
    if not settings.siri_enabled or not settings.siri_configured:
        return "unconfigured"
    if siri_audit_store and (latest := siri_audit_store.latest_health()):
        return latest["status"] or "delayed"
    return "delayed"
