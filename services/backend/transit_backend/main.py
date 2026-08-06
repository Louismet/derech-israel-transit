from datetime import UTC, datetime

from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .fixtures import capabilities, navigation_plan, nearby_points, reliability
from .models import (
    HealthResponse,
    NavigationPlanRequest,
    ReportReceipt,
    ReportSubmission,
    SourceCapability,
)
from .reporting import evaluate_report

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
    return HealthResponse(
        status="ok",
        environment=settings.environment,
        fixtureMode=True,
        siriConfigured=settings.siri_configured,
        generatedAt=datetime.now(UTC),
    )


@app.get("/v1/nearby")
def nearby(
    latitude: float = Query(ge=-90, le=90),
    longitude: float = Query(ge=-180, le=180),
    radius_meters: int = Query(default=1000, ge=100, le=5000),
) -> list[dict]:
    del latitude, longitude, radius_meters
    return nearby_points()


@app.get("/v1/arrivals/{point_id}")
def arrivals(point_id: str) -> list[dict]:
    for point in nearby_points():
        if point["id"] == point_id:
            return point["arrivals"]
    return []


@app.post("/v1/navigation/plan")
def plan_route(request: NavigationPlanRequest) -> dict:
    del request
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

