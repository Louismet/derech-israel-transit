from datetime import UTC, datetime

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .feed_sync import CURRENT_ARCHIVE, read_gtfs_metadata
from .fixtures import capabilities, navigation_plan, nearby_points, reliability
from .models import (
    GtfsFeedStatus,
    HealthResponse,
    NavigationPlanRequest,
    ReportReceipt,
    ReportSubmission,
    SourceCapability,
)
from .otp import OtpClient, OtpPlanError
from .reporting import evaluate_report
from .schedule_index import INDEX_FILE, ScheduleIndex, ScheduleIndexError

settings = get_settings()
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


@app.get("/v1/nearby")
def nearby(
    latitude: float = Query(ge=-90, le=90),
    longitude: float = Query(ge=-180, le=180),
    radius_meters: int = Query(default=1000, ge=100, le=5000),
) -> list[dict]:
    if settings.schedule_index_enabled:
        try:
            return ScheduleIndex(settings.gtfs_data_dir / INDEX_FILE).nearby(
                latitude, longitude, radius_meters
            )
        except ScheduleIndexError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
    return nearby_points()


@app.get("/v1/arrivals/{point_id}")
def arrivals(point_id: str) -> list[dict]:
    if settings.schedule_index_enabled:
        try:
            return ScheduleIndex(settings.gtfs_data_dir / INDEX_FILE).arrivals(point_id)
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
    return [SourceCapability.model_validate(item) for item in capabilities()]
