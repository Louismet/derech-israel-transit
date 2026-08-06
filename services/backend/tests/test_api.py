import json
from datetime import UTC, datetime

from fastapi.testclient import TestClient

import transit_backend.main as main_module
from transit_backend.feed_sync import CURRENT_ARCHIVE, METADATA_FILE
from transit_backend.main import app
from transit_backend.otp import OtpClient, OtpPlanError

client = TestClient(app)


def test_health_discloses_fixture_mode() -> None:
    response = client.get("/v1/health")
    assert response.status_code == 200
    assert response.json()["fixtureMode"] is True
    assert response.json()["otpConfigured"] is False
    assert response.json()["scheduleIndexConfigured"] is False


def test_gtfs_feed_status_discloses_version_without_local_path(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(main_module.settings, "gtfs_data_dir", tmp_path)
    assert client.get("/v1/meta/feeds/gtfs").json() == {
        "available": False,
        "fetchedAt": None,
        "sha256": None,
        "sizeBytes": None,
        "sourceLastModified": None,
        "agencies": None,
        "routes": None,
        "stops": None,
        "trips": None,
        "stopTimes": None,
        "routeTypes": {},
    }

    (tmp_path / CURRENT_ARCHIVE).write_bytes(b"validated elsewhere")
    (tmp_path / METADATA_FILE).write_text(
        json.dumps(
            {
                "fetched_at": "2026-08-06T20:08:59+00:00",
                "sha256": "abc123",
                "size_bytes": 145,
                "source_last_modified": "Wed, 05 Aug 2026 17:03:50 GMT",
                "summary": {
                    "agencies": 36,
                    "routes": 7184,
                    "stops": 35253,
                    "trips": 304682,
                    "stop_times": 11222322,
                    "route_types": {"0": 9, "2": 987, "3": 6166},
                },
            }
        ),
        encoding="utf-8",
    )

    status = client.get("/v1/meta/feeds/gtfs").json()
    assert status["available"] is True
    assert status["routes"] == 7184
    assert status["routeTypes"]["2"] == 987
    assert "path" not in status


def test_navigation_contains_multiple_modes_and_evidence() -> None:
    response = client.post(
        "/v1/navigation/plan",
        json={
            "origin": {"latitude": 32.07, "longitude": 34.78},
            "destination": {"latitude": 32.05, "longitude": 34.75},
        },
    )
    assert response.status_code == 200
    legs = response.json()["itineraries"][0]["legs"]
    assert {leg["mode"] for leg in legs} == {"walk", "light_rail", "bus"}
    assert all("status" in leg for leg in legs)


def test_live_router_failure_is_explicit_and_never_replaced_with_fixture(
    monkeypatch,
) -> None:
    async def no_route(self, request):
        del self, request
        raise OtpPlanError("לא נמצא מסלול", status_code=422)

    monkeypatch.setattr(main_module.settings, "otp_enabled", True)
    monkeypatch.setattr(OtpClient, "plan", no_route)
    response = client.post(
        "/v1/navigation/plan",
        json={
            "origin": {"latitude": 32.07, "longitude": 34.78},
            "destination": {"latitude": 31.78, "longitude": 35.22},
        },
    )
    assert response.status_code == 422
    assert response.json() == {"detail": "לא נמצא מסלול"}


def test_enabled_schedule_index_failure_is_explicit(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(main_module.settings, "schedule_index_enabled", True)
    monkeypatch.setattr(main_module.settings, "gtfs_data_dir", tmp_path)
    response = client.get(
        "/v1/nearby", params={"latitude": 32.08, "longitude": 34.79}
    )
    assert response.status_code == 503
    assert "schedule index" in response.json()["detail"]
    arrivals = client.get("/v1/arrivals/gtfs-stop-1")
    assert arrivals.status_code == 503


def test_unsupported_light_rail_is_not_live() -> None:
    response = client.get(
        "/v1/nearby", params={"latitude": 32.08, "longitude": 34.79}
    )
    arrivals = [arrival for point in response.json() for arrival in point["arrivals"]]
    light_rail = next(arrival for arrival in arrivals if arrival["mode"] == "light_rail")
    assert light_rail["status"] == "data_unavailable"
    assert light_rail["feedHealth"] == "unsupported"


def test_arrivals_and_capabilities_are_exposed() -> None:
    arrivals = client.get("/v1/arrivals/stop-arlozorov-terminal")
    assert arrivals.status_code == 200
    assert arrivals.json()[0]["status"] == "live"
    assert client.get("/v1/arrivals/missing").json() == []

    capabilities = client.get("/v1/meta/capabilities")
    assert capabilities.status_code == 200
    jerusalem = next(item for item in capabilities.json() if item["sourceId"] == "jerusalem-lrt")
    assert jerusalem["feedHealth"] == "unsupported"


def test_reliability_and_report_receipt_are_available() -> None:
    reliability = client.get("/v1/reliability/480")
    assert reliability.status_code == 200
    assert reliability.json()["coveragePercent"] > 90

    response = client.post(
        "/v1/reports",
        json={
            "journeyPointId": "jp-480-01",
            "type": "arrived",
            "occurredAt": datetime.now(UTC).isoformat(),
            "horizontalAccuracyMeters": 20,
            "proximityMeters": 25,
        },
    )
    assert response.status_code == 200
    assert response.json()["accepted"] is True
