from datetime import UTC, datetime

from fastapi.testclient import TestClient

from transit_backend.main import app

client = TestClient(app)


def test_health_discloses_fixture_mode() -> None:
    response = client.get("/v1/health")
    assert response.status_code == 200
    assert response.json()["fixtureMode"] is True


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
