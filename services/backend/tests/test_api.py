import json
from datetime import UTC, date, datetime, timedelta

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

import transit_backend.main as main_module
from transit_backend.accountability import OutcomeStore
from transit_backend.alert_store import AlertStore
from transit_backend.device_integrity import (
    DeviceIntegrityChallengeError,
    DeviceIntegrityNotConfiguredError,
    DeviceIntegrityRateLimitError,
    DeviceIntegrityService,
    DeviceIntegrityStore,
    DeviceIntegrityVerificationError,
    GooglePlayIntegrityVerifier,
    IosAppAttestRegistrationReceipt,
    report_submission_body_hash,
)
from transit_backend.feed_sync import (
    CURRENT_ARCHIVE,
    METADATA_FILE,
    TRIP_ID_ARCHIVE,
    TRIP_ID_METADATA_FILE,
)
from transit_backend.google_places import PlaceSearchError, PlaceSearchRateLimitError
from transit_backend.main import DATA_ENVIRONMENT_HEADER, app
from transit_backend.models import (
    Coordinate,
    PlaceSearchItem,
    PlaceSearchResponse,
    ReportSubmission,
)
from transit_backend.otp import OtpClient, OtpPlanError
from transit_backend.outcomes import JourneyEvidence, OfficialJourneyEvidence, resolve_journey
from transit_backend.prediction_activation import OperationRiskAdvisory
from transit_backend.report_store import (
    PassengerEvidenceSummary,
    ReportIssueEvidence,
    ReportStore,
)
from transit_backend.schedule_index import INDEX_FILE, INDEX_METADATA_FILE, JourneyPointContext
from transit_backend.service_alerts import (
    ServiceAlert,
    ServiceAlertPeriod,
    ServiceAlertSelector,
    ServiceAlertSnapshot,
)
from transit_backend.siri import SiriLiveResult, SiriStopVisit

client = TestClient(app)


def test_health_discloses_fixture_mode() -> None:
    response = client.get("/v1/health")
    assert response.status_code == 200
    assert response.headers[DATA_ENVIRONMENT_HEADER] == "demo"
    assert response.json()["fixtureMode"] is True
    assert response.json()["otpConfigured"] is False
    assert response.json()["scheduleIndexConfigured"] is False
    assert response.json()["siriEnabled"] is False
    assert response.json()["siriRawAuditEncrypted"] is False
    assert response.json()["serviceAlertsEnabled"] is False
    assert response.json()["serviceAlertsConfigured"] is False
    assert response.json()["reportsEnabled"] is False
    assert response.json()["reportsConfigured"] is False
    assert response.json()["deviceIntegrityMode"] == "disabled"
    assert response.json()["deviceIntegrityConfigured"] is False
    assert response.json()["androidIntegrityConfigured"] is False
    assert response.json()["iosIntegrityConfigured"] is False
    assert response.json()["accountabilityEnabled"] is False
    assert response.json()["accountabilityConfigured"] is False
    assert response.json()["predictionActivationEnabled"] is False
    assert response.json()["predictionActivationConfigured"] is False
    assert response.json()["activePredictionRoutes"] == 0
    assert response.json()["alertsEnabled"] is False
    assert response.json()["alertsConfigured"] is False
    assert response.json()["placeSearchEnabled"] is False
    assert response.json()["placeSearchConfigured"] is False

    cors_response = client.get(
        "/v1/health",
        headers={"Origin": "http://localhost:8081"},
    )
    exposed = cors_response.headers["access-control-expose-headers"].lower().split(",")
    assert DATA_ENVIRONMENT_HEADER.lower() in {item.strip() for item in exposed}


def test_official_data_environment_requires_router_and_real_schedule_index(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(main_module.settings, "otp_enabled", True)
    monkeypatch.setattr(main_module.settings, "schedule_index_enabled", True)
    monkeypatch.setattr(main_module.settings, "gtfs_data_dir", tmp_path)

    missing_index = client.get("/v1/health")
    assert missing_index.headers[DATA_ENVIRONMENT_HEADER] == "demo"
    assert missing_index.json()["fixtureMode"] is True
    assert missing_index.json()["scheduleIndexConfigured"] is False

    (tmp_path / INDEX_FILE).touch()
    unverified_index = client.get("/v1/health")
    assert unverified_index.headers[DATA_ENVIRONMENT_HEADER] == "demo"
    assert unverified_index.json()["fixtureMode"] is True
    assert unverified_index.json()["scheduleIndexConfigured"] is False

    (tmp_path / INDEX_METADATA_FILE).write_text(
        json.dumps(
            {
                "sourceSha256": "a" * 64,
                "routes": 1,
                "stops": 1,
                "trips": 1,
            }
        ),
        encoding="utf-8",
    )
    official = client.get("/v1/health")
    assert official.headers[DATA_ENVIRONMENT_HEADER] == "official"
    assert official.json()["fixtureMode"] is False
    assert official.json()["scheduleIndexConfigured"] is True


def test_device_integrity_challenge_is_fail_closed_until_configured() -> None:
    response = client.post(
        "/v1/integrity/challenges",
        json={"action": "report.submit", "bodyHash": "a" * 64},
        headers={"X-Report-Actor": "a" * 64},
    )
    assert response.status_code == 503
    assert response.headers[DATA_ENVIRONMENT_HEADER] == "demo"
    assert response.json()["detail"] == "אימות האפליקציה עדיין אינו מוגדר בשרת"


def test_ios_integrity_challenge_requires_apple_and_rate_limits(monkeypatch) -> None:
    class AndroidOnlyService:
        apple_verifier = None

    monkeypatch.setattr(main_module, "device_integrity_service", AndroidOnlyService())
    unavailable = client.post(
        "/v1/integrity/challenges",
        json={"action": "ios.register", "bodyHash": "a" * 64},
        headers={"X-Report-Actor": "a" * 64},
    )
    assert unavailable.status_code == 503
    assert unavailable.json()["detail"] == "אימות iPhone עדיין אינו מוגדר בשרת"

    class LimitedService:
        apple_verifier = object()

        def issue_challenge(self, **_kwargs):
            raise DeviceIntegrityRateLimitError("limited")

    monkeypatch.setattr(main_module, "device_integrity_service", LimitedService())
    limited = client.post(
        "/v1/integrity/challenges",
        json={"action": "ios.register", "bodyHash": "a" * 64},
        headers={"X-Report-Actor": "a" * 64},
    )
    assert limited.status_code == 429


def test_ios_registration_endpoint_is_hebrew_and_fail_closed(monkeypatch) -> None:
    payload = {
        "challengeId": "c" * 36,
        "keyId": "a" * 44,
        "attestationObject": "b" * 128,
    }
    headers = {"X-Report-Actor": "a" * 64}
    monkeypatch.setattr(main_module, "device_integrity_service", None)
    unavailable = client.post(
        "/v1/integrity/ios/registrations",
        json=payload,
        headers=headers,
    )
    assert unavailable.status_code == 503

    class RegistrationService:
        failure: Exception | None = None

        def register_ios_key(self, **kwargs):
            assert kwargs["actor_token"] == "a" * 64
            assert kwargs["key_id"] == "a" * 44
            if self.failure:
                raise self.failure
            return IosAppAttestRegistrationReceipt(
                environment="development",
                registered_at=datetime(2026, 8, 7, 9, tzinfo=UTC),
            )

    service = RegistrationService()
    monkeypatch.setattr(main_module, "device_integrity_service", service)
    accepted = client.post(
        "/v1/integrity/ios/registrations",
        json=payload,
        headers=headers,
    )
    assert accepted.status_code == 200
    assert accepted.json() == {
        "registered": True,
        "environment": "development",
        "registeredAt": "2026-08-07T09:00:00Z",
    }

    expected_errors = (
        (DeviceIntegrityChallengeError("used"), 409, "בקשת האימות פגה או כבר שומשה"),
        (DeviceIntegrityVerificationError("bad"), 403, "לא ניתן לאמת את גרסת ה-iPhone"),
        (DeviceIntegrityNotConfiguredError("off"), 503, "אימות iPhone אינו זמין כרגע"),
    )
    for error, status, detail in expected_errors:
        service.failure = error
        response = client.post(
            "/v1/integrity/ios/registrations",
            json=payload,
            headers=headers,
        )
        assert response.status_code == status
        assert response.json()["detail"] == detail


def test_place_search_is_hebrew_device_limited_and_fail_closed(monkeypatch) -> None:
    class FakeGateway:
        def search(self, query, *, actor_token):
            assert query == "עזריאלי"
            assert actor_token == "a" * 64
            return PlaceSearchResponse(
                query=query,
                results=[
                    PlaceSearchItem(
                        id="google:place-1",
                        label="מרכז עזריאלי",
                        address="דרך מנחם בגין 132, תל אביב-יפו",
                        coordinate=Coordinate(latitude=32.0741, longitude=34.7924),
                        primaryType="shopping_mall",
                    )
                ],
                attribution="Google Maps",
                generatedAt=datetime(2026, 8, 7, 9, tzinfo=UTC),
            )

    monkeypatch.setattr(main_module, "place_search_gateway", FakeGateway())
    response = client.get(
        "/v1/places/search",
        params={"q": "עזריאלי"},
        headers={"X-Report-Actor": "a" * 64},
    )
    assert response.status_code == 200
    assert response.json()["results"][0]["label"] == "מרכז עזריאלי"
    assert response.json()["attribution"] == "Google Maps"
    class LimitedGateway:
        def search(self, query, *, actor_token):
            del query, actor_token
            raise PlaceSearchRateLimitError("limited")

    monkeypatch.setattr(main_module, "place_search_gateway", LimitedGateway())
    assert client.get(
        "/v1/places/search",
        params={"q": "עזריאלי"},
        headers={"X-Report-Actor": "a" * 64},
    ).status_code == 429

    class FailedGateway:
        def search(self, query, *, actor_token):
            del query, actor_token
            raise PlaceSearchError("failed")

    monkeypatch.setattr(main_module, "place_search_gateway", FailedGateway())
    assert client.get(
        "/v1/places/search",
        params={"q": "עזריאלי"},
        headers={"X-Report-Actor": "a" * 64},
    ).status_code == 502

    monkeypatch.setattr(main_module, "place_search_gateway", None)
    assert client.get(
        "/v1/places/search",
        params={"q": "עזריאלי"},
        headers={"X-Report-Actor": "a" * 64},
    ).status_code == 503


def test_contributor_reputation_exposes_only_the_calling_device_history(
    tmp_path, monkeypatch
) -> None:
    store = ReportStore(tmp_path / "reports.sqlite3", actor_hash_key="server-secret-" * 4)
    monkeypatch.setattr(main_module, "report_store", store)
    response = client.get(
        "/v1/contributors/me/reputation",
        headers={"X-Report-Actor": "a" * 64},
    )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "activeContributions": 0,
        "verifiedEvents": 0,
        "correctEvents": 0,
        "incorrectEvents": 0,
        "verifiedAccuracyPercent": None,
        "status": "learning",
        "statusLabel": "היסטוריה בבנייה",
        "historyEligible": False,
        "historyMinimumEvents": 20,
        "canStrengthenReports": False,
        "measurementNote": (
            "רק התאמה לראיה רשמית מאוחרת נספרת. ההיסטוריה לא מחזקת דיווח "
            "לפני חיבור אימות מכשיר אמיתי."
        ),
    }


def test_siri_feed_status_is_explicitly_unconfigured() -> None:
    assert client.get("/v1/meta/feeds/siri").json() == {
        "enabled": False,
        "configured": False,
        "health": "unconfigured",
        "checkedAt": None,
        "errorCode": None,
        "rawAuditEncrypted": False,
        "rawRetentionDays": 30,
        "cacheSeconds": 20.0,
        "maxSourceAgeSeconds": 90.0,
        "minimumRequestIntervalSeconds": 1.0,
    }


def test_siri_feed_status_exposes_health_without_secrets(monkeypatch) -> None:
    class FakeAuditStore:
        def latest_health(self):
            return {
                "checkedAt": "2026-08-07T09:00:00+00:00",
                "status": "outage",
                "errorCode": "SiriTransportError",
            }

    monkeypatch.setattr(main_module.settings, "siri_enabled", True)
    monkeypatch.setattr(main_module.settings, "mot_siri_url", "https://secret.example.test")
    monkeypatch.setattr(main_module.settings, "mot_siri_access_key", "private-key")
    monkeypatch.setattr(main_module.settings, "siri_raw_encryption_key", "configured")
    monkeypatch.setattr(main_module, "siri_audit_store", FakeAuditStore())

    status = client.get("/v1/meta/feeds/siri").json()
    assert status["health"] == "outage"
    assert status["checkedAt"] == "2026-08-07T09:00:00Z"
    assert status["errorCode"] == "SiriTransportError"
    assert status["rawAuditEncrypted"] is True
    assert "private-key" not in json.dumps(status)
    assert "secret.example" not in json.dumps(status)


def test_service_alert_status_is_explicit_and_never_exposes_endpoint(monkeypatch) -> None:
    assert client.get("/v1/meta/feeds/service-alerts").json() == {
        "enabled": False,
        "configured": False,
        "health": "unconfigured",
        "checkedAt": None,
        "feedTimestamp": None,
        "payloadHash": None,
        "errorCode": None,
        "currentAlerts": 0,
        "minimumRequestIntervalSeconds": 300,
        "maxSourceAgeSeconds": 600,
        "retentionDays": 180,
    }

    now = datetime.now(UTC)
    snapshot = ServiceAlertSnapshot(
        feed_timestamp=now,
        received_at=now,
        payload_hash="a" * 64,
        alerts=(),
        raw_payload=b"official",
    )

    class FakeStore:
        def latest_health(self):
            return {
                "checkedAt": now.isoformat(),
                "status": "healthy",
                "errorCode": None,
                "payloadHash": "a" * 64,
            }

        def latest_snapshot(self):
            return snapshot

    monkeypatch.setattr(main_module.settings, "service_alerts_enabled", True)
    monkeypatch.setattr(
        main_module.settings,
        "mot_service_alerts_url",
        "https://private-alerts.example.test/secret",
    )
    monkeypatch.setattr(main_module, "service_alert_store", FakeStore())

    status = client.get("/v1/meta/feeds/service-alerts").json()
    assert status["configured"] is True
    assert status["health"] == "healthy"
    assert status["feedTimestamp"] == now.isoformat().replace("+00:00", "Z")
    assert status["payloadHash"] == "a" * 64
    assert "private-alerts" not in json.dumps(status)


def test_service_alert_status_redacts_local_store_failures(monkeypatch) -> None:
    class BrokenStore:
        def latest_health(self):
            raise main_module.ServiceAlertStoreError("private local path")

        def latest_snapshot(self):
            raise AssertionError("must stop after the first store failure")

    monkeypatch.setattr(main_module.settings, "service_alerts_enabled", True)
    monkeypatch.setattr(
        main_module.settings,
        "mot_service_alerts_url",
        "https://alerts.example.test/feed.pb",
    )
    monkeypatch.setattr(main_module, "service_alert_store", BrokenStore())

    status = client.get("/v1/meta/feeds/service-alerts")
    assert status.status_code == 200
    assert status.json()["health"] == "outage"
    assert status.json()["errorCode"] == "ServiceAlertStoreError"
    assert "private local path" not in json.dumps(status.json())


def test_public_service_alerts_fail_closed_when_feed_is_not_configured() -> None:
    response = client.get("/v1/service-alerts")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store, max-age=0"
    assert response.json() == {
        "status": "unconfigured",
        "environment": "official",
        "feedHealth": "unconfigured",
        "sourceLabel": "הודעות שירות רשמיות · משרד התחבורה",
        "generatedAt": response.json()["generatedAt"],
        "totalActive": 0,
        "truncated": False,
        "alerts": [],
    }
    assert client.get("/v1/service-alerts", params={"limit": 101}).status_code == 422


def test_public_service_alerts_are_current_bounded_and_privacy_minimal(
    tmp_path,
    monkeypatch,
) -> None:
    now = datetime.now(UTC)
    active_period = ServiceAlertPeriod(
        start_at=now - timedelta(minutes=5),
        end_at=now + timedelta(hours=1),
    )
    exact = ServiceAlert(
        alert_id="rail-cancel",
        cause="TECHNICAL_PROBLEM",
        effect="NO_SERVICE",
        header_he="נסיעת רכבת בוטלה",
        description_he="הודעת ביטול רשמית לנסיעת רכבת מסוימת.",
        url_he="https://rail.co.il/update",
        periods=(active_period,),
        selectors=(
            ServiceAlertSelector(
                trip_id="private-trip-reference",
                trip_route_id="route-rail",
                trip_relationship="CANCELED",
            ),
        ),
    )
    national = ServiceAlert(
        alert_id="national-notice",
        cause="OTHER_CAUSE",
        effect="MODIFIED_SERVICE",
        header_he="שינוי ארצי זמני",
        description_he="יש לבדוק את פרטי הקו לפני היציאה.",
        url_he=None,
        periods=(active_period,),
        selectors=(ServiceAlertSelector(agency_id="1"),),
    )
    stop_delay = ServiceAlert(
        alert_id="stop-delay",
        cause="OTHER_CAUSE",
        effect="SIGNIFICANT_DELAYS",
        header_he="עיכוב בתחנה",
        description_he="התחנה פעילה אך צפוי בה עיכוב משמעותי.",
        url_he=None,
        periods=(active_period,),
        selectors=(ServiceAlertSelector(stop_id="stop-100"),),
    )
    expired = ServiceAlert(
        alert_id="expired",
        cause="OTHER_CAUSE",
        effect="SIGNIFICANT_DELAYS",
        header_he="הודעה ישנה",
        description_he="הודעה זו כבר אינה פעילה.",
        url_he=None,
        periods=(
            ServiceAlertPeriod(
                start_at=now - timedelta(hours=2),
                end_at=now - timedelta(hours=1),
            ),
        ),
        selectors=(ServiceAlertSelector(route_id="route-bus"),),
    )
    snapshot = ServiceAlertSnapshot(
        feed_timestamp=now,
        received_at=now,
        payload_hash="d" * 64,
        alerts=(national, expired, stop_delay, exact),
        raw_payload=b"official-current-package",
    )

    class FakeStore:
        def latest_health(self):
            return {
                "checkedAt": now.isoformat(),
                "status": "healthy",
                "errorCode": None,
                "payloadHash": snapshot.payload_hash,
            }

        def latest_snapshot(self):
            return snapshot

    class FakeIndex:
        def __init__(self, path):
            assert path == tmp_path / INDEX_FILE

        def route_detail(self, route_id):
            assert route_id == "route-rail"
            return {
                "routeId": route_id,
                "lineLabel": "רכבת",
                "operatorId": "rail",
                "operatorName": "רכבת ישראל",
                "mode": "rail",
                "destinations": ["נהריה"],
            }

    (tmp_path / INDEX_FILE).touch()
    monkeypatch.setattr(main_module.settings, "service_alerts_enabled", True)
    monkeypatch.setattr(
        main_module.settings,
        "mot_service_alerts_url",
        "https://alerts.example.test/feed.pb",
    )
    monkeypatch.setattr(main_module.settings, "schedule_index_enabled", True)
    monkeypatch.setattr(main_module.settings, "gtfs_data_dir", tmp_path)
    monkeypatch.setattr(main_module, "service_alert_store", FakeStore())
    monkeypatch.setattr(main_module, "ScheduleIndex", FakeIndex)

    response = client.get("/v1/service-alerts", params={"limit": 1})

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store, max-age=0"
    payload = response.json()
    assert payload["status"] == "current"
    assert payload["feedHealth"] == "healthy"
    assert payload["totalActive"] == 3
    assert payload["truncated"] is True
    assert len(payload["alerts"]) == 1
    alert = payload["alerts"][0]
    assert alert["id"] == "rail-cancel"
    assert alert["kind"] == "trip_cancelled"
    assert alert["scope"] == "trip"
    assert alert["modes"] == ["rail"]
    assert alert["affectedRoutes"] == [
        {
            "routeId": "route-rail",
            "lineLabel": "רכבת",
            "operatorName": "רכבת ישראל",
            "mode": "rail",
        }
    ]
    assert alert["exactTripCancellationCount"] == 1
    serialized = json.dumps(payload)
    assert "private-trip-reference" not in serialized
    assert "raw_payload" not in serialized
    assert "latitude" not in serialized

    complete = client.get("/v1/service-alerts").json()
    assert [alert["kind"] for alert in complete["alerts"]] == [
        "trip_cancelled",
        "delay",
        "service_change",
    ]
    assert complete["alerts"][1]["scope"] == "stop"
    assert complete["alerts"][1]["affectedStopCount"] == 1
    assert "url" not in complete["alerts"][1]
    assert complete["alerts"][2]["scope"] == "network"
    assert complete["alerts"][2]["modes"] == ["bus", "light_rail", "rail"]


def test_public_service_alerts_never_returns_stale_package(monkeypatch) -> None:
    old = datetime.now(UTC) - timedelta(hours=2)
    stale = ServiceAlertSnapshot(
        feed_timestamp=old,
        received_at=old,
        payload_hash="e" * 64,
        alerts=(),
        raw_payload=b"stale",
    )

    class FakeStore:
        def latest_health(self):
            return {
                "checkedAt": old.isoformat(),
                "status": "healthy",
                "errorCode": None,
                "payloadHash": stale.payload_hash,
            }

        def latest_snapshot(self):
            return stale

    monkeypatch.setattr(main_module.settings, "service_alerts_enabled", True)
    monkeypatch.setattr(
        main_module.settings,
        "mot_service_alerts_url",
        "https://alerts.example.test/feed.pb",
    )
    monkeypatch.setattr(main_module, "service_alert_store", FakeStore())

    response = client.get("/v1/service-alerts")

    assert response.status_code == 200
    assert response.json()["status"] == "unavailable"
    assert response.json()["feedHealth"] == "delayed"
    assert response.json()["alerts"] == []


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
        "tripIdMapAvailable": False,
        "tripIdMapFetchedAt": None,
        "tripIdMapSha256": None,
        "tripIdMapRecords": None,
        "siriTripMappings": None,
        "tripIdMapIndexed": False,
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
    trip_id_sha = "b" * 64
    (tmp_path / TRIP_ID_ARCHIVE).write_bytes(b"validated elsewhere")
    (tmp_path / TRIP_ID_METADATA_FILE).write_text(
        json.dumps(
            {
                "fetched_at": "2026-08-06T20:09:59+00:00",
                "sha256": trip_id_sha,
                "size_bytes": 120,
                "records": 1212050,
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / INDEX_FILE).write_bytes(b"validated elsewhere")
    (tmp_path / INDEX_METADATA_FILE).write_text(
        json.dumps(
            {
                "siriTripMappings": 1212050,
                "tripIdSourceSha256": trip_id_sha,
            }
        ),
        encoding="utf-8",
    )

    status = client.get("/v1/meta/feeds/gtfs").json()
    assert status["available"] is True
    assert status["routes"] == 7184
    assert status["routeTypes"]["2"] == 987
    assert status["tripIdMapRecords"] == 1212050
    assert status["siriTripMappings"] == 1212050
    assert status["tripIdMapIndexed"] is True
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
    assert legs[1]["journeyPointId"] == "jp-red-11"


def test_exact_fixture_journey_point_is_available_after_nearby_departure() -> None:
    nearby_ids = {
        arrival["journeyPointId"]
        for point in client.get(
            "/v1/nearby", params={"latitude": 32.08, "longitude": 34.79}
        ).json()
        for arrival in point["arrivals"]
    }
    response = client.get("/v1/journey-points/jp-red-11")

    assert "jp-red-11" not in nearby_ids
    assert response.status_code == 200
    assert response.json()["point"]["name"] == "יהודית"
    assert set(response.json()["point"]) == {
        "id", "name", "secondaryName", "coordinate", "kind"
    }
    assert response.json()["arrival"]["journeyPointId"] == "jp-red-11"
    assert response.json()["arrival"]["destination"] == "בת ים"
    assert client.get("/v1/journey-points/jp-missing").status_code == 404


def test_current_journey_point_batch_is_bounded_deduplicated_and_privacy_minimal() -> None:
    response = client.post(
        "/v1/journey-points/current",
        json={
            "journeyPointIds": [
                "jp-red-11",
                "jp-480-01",
                "jp-missing",
                "jp-red-11",
            ]
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert [
        detail["arrival"]["journeyPointId"] for detail in payload["journeys"]
    ] == ["jp-red-11", "jp-480-01"]
    assert payload["missingJourneyPointIds"] == ["jp-missing"]
    assert payload["journeys"][0]["arrival"]["communityEvidence"][0][
        "type"
    ] == "accessibility_problem"
    serialized = json.dumps(payload)
    assert "actor" not in serialized
    assert "horizontalAccuracy" not in serialized
    assert "proximityBucket" not in serialized
    assert client.post(
        "/v1/journey-points/current", json={"journeyPointIds": []}
    ).status_code == 422
    assert client.post(
        "/v1/journey-points/current",
        json={"journeyPointIds": [f"jp-{index}" for index in range(33)]},
    ).status_code == 422
    assert client.post(
        "/v1/journey-points/current",
        json={"journeyPointIds": ["x" * 129]},
    ).status_code == 422


def test_current_indexed_journey_points_receive_current_evidence_in_one_batch(
    tmp_path, monkeypatch
) -> None:
    scheduled = datetime.now(UTC) + timedelta(minutes=5)

    class FakeIndex:
        def __init__(self, path):
            assert path == tmp_path / INDEX_FILE

        def journey_point_detail(self, journey_point_id):
            if journey_point_id == "jp-missing":
                return None
            return {
                "point": {
                    "id": f"gtfs-stop-{journey_point_id}",
                    "name": "תחנת בדיקה",
                    "coordinate": {"latitude": 32.08, "longitude": 34.78},
                    "kind": "stop",
                },
                "arrival": {
                    "id": journey_point_id,
                    "journeyPointId": journey_point_id,
                    "tripRef": "trip-18",
                    "routeId": "route-18",
                    "mode": "bus",
                    "line": "18",
                    "destination": "מרכז העיר",
                    "scheduledAt": scheduled.isoformat(),
                    "expectedAt": scheduled.isoformat(),
                    "minutes": 5,
                    "status": "scheduled_only",
                    "feedHealth": "healthy",
                    "sourceLabel": "לוח זמנים רשמי — אין אות חי",
                },
            }

    (tmp_path / INDEX_FILE).touch()
    monkeypatch.setattr(main_module, "ScheduleIndex", FakeIndex)
    monkeypatch.setattr(main_module.settings, "schedule_index_enabled", True)
    monkeypatch.setattr(main_module.settings, "gtfs_data_dir", tmp_path)
    monkeypatch.setattr(main_module.settings, "siri_enabled", False)
    monkeypatch.setattr(main_module, "report_store", None)
    monkeypatch.setattr(main_module, "prediction_activation_store", None)

    response = client.post(
        "/v1/journey-points/current",
        json={"journeyPointIds": ["jp-a", "jp-missing", "jp-b"]},
    )

    assert response.status_code == 200
    payload = response.json()
    assert [
        detail["arrival"]["journeyPointId"] for detail in payload["journeys"]
    ] == ["jp-a", "jp-b"]
    assert payload["missingJourneyPointIds"] == ["jp-missing"]
    assert all(
        detail["arrival"]["status"] == "scheduled_only"
        for detail in payload["journeys"]
    )


def test_indexed_stop_page_is_location_free_and_bounded(tmp_path, monkeypatch) -> None:
    scheduled = datetime.now(UTC) + timedelta(minutes=5)

    class FakeIndex:
        def __init__(self, path):
            assert path == tmp_path / INDEX_FILE

        def stop_detail(self, point_id):
            assert point_id == "gtfs-stop-100"
            return {
                "id": point_id,
                "name": "תחנת בדיקה",
                "secondaryName": "ירושלים · רציף 2",
                "coordinate": {"latitude": 31.78, "longitude": 35.22},
                "kind": "stop",
                "modes": ["bus", "light_rail"],
            }

        def arrivals(self, point_id, *, limit):
            assert point_id == "gtfs-stop-100"
            assert limit == 12
            return [{
                "id": "jp-18",
                "journeyPointId": "jp-18",
                "tripRef": "trip-18",
                "routeId": "route-18",
                "mode": "bus",
                "line": "18",
                "destination": "מרכז העיר",
                "scheduledAt": scheduled.isoformat(),
                "expectedAt": scheduled.isoformat(),
                "minutes": 5,
                "status": "scheduled_only",
                "feedHealth": "healthy",
                "sourceLabel": "לוח זמנים רשמי — אין אות חי",
                "siriJourneyRef": "7001",
                "siriMatchPolicy": "exact",
            }]

    (tmp_path / INDEX_FILE).touch()
    monkeypatch.setattr(main_module, "ScheduleIndex", FakeIndex)
    monkeypatch.setattr(main_module.settings, "schedule_index_enabled", True)
    monkeypatch.setattr(main_module.settings, "gtfs_data_dir", tmp_path)
    monkeypatch.setattr(main_module.settings, "siri_enabled", False)
    monkeypatch.setattr(main_module, "service_alert_store", None)
    monkeypatch.setattr(main_module, "report_store", None)
    monkeypatch.setattr(main_module, "prediction_activation_store", None)

    response = client.get("/v1/stops/gtfs-stop-100")

    assert response.status_code == 200
    payload = response.json()
    assert payload["point"]["name"] == "תחנת בדיקה"
    assert payload["point"]["modes"] == ["bus", "light_rail"]
    assert payload["arrivals"][0]["journeyPointId"] == "jp-18"
    assert payload["arrivals"][0]["status"] == "scheduled_only"
    assert "siriJourneyRef" not in payload["arrivals"][0]
    assert "siriMatchPolicy" not in payload["arrivals"][0]
    assert "distanceMeters" not in payload["point"]


def test_exact_journey_discloses_official_alert_without_changing_evidence_status(
    tmp_path,
    monkeypatch,
) -> None:
    now = datetime.now(UTC)
    exact = ServiceAlert(
        alert_id="official-cancel",
        cause="CONSTRUCTION",
        effect="NO_SERVICE",
        header_he="הנסיעה בוטלה",
        description_he="הודעת ביטול רשמית לנסיעה זו.",
        url_he="https://bus.gov.il/",
        periods=(
            ServiceAlertPeriod(
                start_at=now - timedelta(minutes=5),
                end_at=now + timedelta(hours=1),
            ),
        ),
        selectors=(
            ServiceAlertSelector(
                trip_id="official-trip-7001",
                trip_route_id="route-18",
                trip_relationship="CANCELED",
            ),
        ),
    )
    general = ServiceAlert(
        alert_id="route-notice",
        cause="DEMONSTRATION",
        effect="NO_SERVICE",
        header_he="שינוי שירות בקו",
        description_he="הודעה כללית לקו; זו אינה הוכחת ביטול לנסיעה המסוימת.",
        url_he=None,
        periods=exact.periods,
        selectors=(ServiceAlertSelector(route_id="route-18"),),
    )
    snapshot = ServiceAlertSnapshot(
        feed_timestamp=now,
        received_at=now,
        payload_hash="b" * 64,
        alerts=(exact, general),
        raw_payload=b"official",
    )

    class FakeStore:
        def latest_health(self):
            return {
                "checkedAt": now.isoformat(),
                "status": "healthy",
                "errorCode": None,
                "payloadHash": snapshot.payload_hash,
            }

        def latest_snapshot(self):
            return snapshot

    class FakeIndex:
        def __init__(self, path):
            assert path == tmp_path / INDEX_FILE

        def journey_point_detail(self, journey_point_id):
            return {
                "point": {
                    "id": "gtfs-stop-stop-100",
                    "name": "תחנת בדיקה",
                    "coordinate": {"latitude": 32.08, "longitude": 34.78},
                    "kind": "stop",
                },
                "arrival": {
                    "id": journey_point_id,
                    "journeyPointId": journey_point_id,
                    "tripRef": "static-trip-18",
                    "routeId": "route-18",
                    "mode": "bus",
                    "line": "18",
                    "destination": "מרכז העיר",
                    "scheduledAt": (now + timedelta(minutes=5)).isoformat(),
                    "expectedAt": (now + timedelta(minutes=5)).isoformat(),
                    "minutes": 5,
                    "status": "scheduled_only",
                    "feedHealth": "healthy",
                    "sourceLabel": "לוח זמנים רשמי — אין אות חי",
                    "siriJourneyRef": "official-trip-7001",
                    "siriMatchPolicy": "exact",
                },
            }

        def journey_point_context(self, journey_point_id):
            return JourneyPointContext(
                journey_point_id=journey_point_id,
                trip_id="static-trip-18",
                service_date=now.date(),
                stop_sequence=1,
                stop_id="stop-100",
                stop_code="100",
                latitude=32.08,
                longitude=34.78,
                scheduled_at=now + timedelta(minutes=5),
                route_id="route-18",
                operator_id="agency-3",
                mode="bus",
                direction_id=0,
                route_type=3,
                trip_start_seconds=30_000,
            )

    (tmp_path / INDEX_FILE).touch()
    monkeypatch.setattr(main_module, "ScheduleIndex", FakeIndex)
    monkeypatch.setattr(main_module.settings, "schedule_index_enabled", True)
    monkeypatch.setattr(main_module.settings, "gtfs_data_dir", tmp_path)
    monkeypatch.setattr(main_module.settings, "siri_enabled", False)
    monkeypatch.setattr(main_module.settings, "service_alerts_enabled", True)
    monkeypatch.setattr(
        main_module.settings,
        "mot_service_alerts_url",
        "https://alerts.example.test/feed.pb",
    )
    monkeypatch.setattr(main_module, "service_alert_store", FakeStore())
    monkeypatch.setattr(main_module, "report_store", None)
    monkeypatch.setattr(main_module, "prediction_activation_store", None)

    response = client.get("/v1/journey-points/jp:2026-08-07:static-trip-18:1")

    assert response.status_code == 200
    arrival = response.json()["arrival"]
    assert arrival["status"] == "scheduled_only"
    assert [notice["kind"] for notice in arrival["officialServiceAlerts"]] == [
        "trip_cancelled",
        "service_change",
    ]
    assert arrival["officialServiceAlerts"][0]["exactTripCancellation"] is True
    assert arrival["officialServiceAlerts"][1]["exactTripCancellation"] is False
    assert "siriJourneyRef" not in arrival
    assert "siriMatchPolicy" not in arrival


def test_exact_indexed_journey_point_exposes_only_public_schedule_context(
    tmp_path, monkeypatch
) -> None:
    scheduled = datetime.now(UTC) - timedelta(minutes=2)

    class FakeIndex:
        def __init__(self, path):
            assert path == tmp_path / INDEX_FILE

        def journey_point_detail(self, journey_point_id):
            if journey_point_id == "jp-missing":
                return None
            return {
                "point": {
                    "id": "gtfs-stop-100",
                    "name": "תחנת בדיקה",
                    "coordinate": {"latitude": 32.08, "longitude": 34.78},
                    "kind": "stop",
                },
                "arrival": {
                    "id": journey_point_id,
                    "journeyPointId": journey_point_id,
                    "tripRef": "trip-18",
                    "routeId": "route-18",
                    "mode": "bus",
                    "line": "18",
                    "destination": "מרכז העיר",
                    "scheduledAt": scheduled.isoformat(),
                    "expectedAt": scheduled.isoformat(),
                    "minutes": 0,
                    "status": "scheduled_only",
                    "feedHealth": "healthy",
                    "sourceLabel": "לוח זמנים רשמי — אין אות חי",
                },
            }

    (tmp_path / INDEX_FILE).touch()
    monkeypatch.setattr(main_module, "ScheduleIndex", FakeIndex)
    monkeypatch.setattr(main_module.settings, "schedule_index_enabled", True)
    monkeypatch.setattr(main_module.settings, "gtfs_data_dir", tmp_path)
    monkeypatch.setattr(main_module.settings, "siri_enabled", False)

    response = client.get("/v1/journey-points/jp:2026-08-07:trip-18:1")

    assert response.status_code == 200
    payload = response.json()
    assert payload["arrival"]["minutes"] == 0
    assert set(payload["point"]) == {"id", "name", "coordinate", "kind"}
    assert "distanceMeters" not in payload["point"]
    assert "passenger" not in json.dumps(payload)
    assert client.get("/v1/journey-points/jp-missing").status_code == 404


def test_live_router_failure_is_explicit_and_never_replaced_with_fixture(
    monkeypatch,
) -> None:
    async def no_route(self, request, **kwargs):
        del self, request, kwargs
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


def test_live_router_receives_schedule_index_journey_point_resolver(
    tmp_path, monkeypatch
) -> None:
    captured: dict = {}

    async def routed(self, request, **kwargs):
        del self, request
        captured.update(kwargs)
        return main_module.navigation_plan()

    monkeypatch.setattr(main_module.settings, "otp_enabled", True)
    monkeypatch.setattr(main_module.settings, "schedule_index_enabled", True)
    monkeypatch.setattr(main_module.settings, "gtfs_data_dir", tmp_path)
    monkeypatch.setattr(OtpClient, "plan", routed)
    response = client.post(
        "/v1/navigation/plan",
        json={
            "origin": {"latitude": 32.07, "longitude": 34.78},
            "destination": {"latitude": 31.78, "longitude": 35.22},
        },
    )

    assert response.status_code == 200
    assert callable(captured["journey_point_resolver"])


def test_live_router_fails_closed_when_journey_point_index_is_missing(
    tmp_path, monkeypatch
) -> None:
    async def routed(self, request, **kwargs):
        del self, request
        kwargs["journey_point_resolver"](
            "trip",
            "stop",
            date(2026, 8, 7),
            datetime.fromisoformat("2026-08-07T08:00:00+03:00"),
        )

    monkeypatch.setattr(main_module.settings, "otp_enabled", True)
    monkeypatch.setattr(main_module.settings, "schedule_index_enabled", True)
    monkeypatch.setattr(main_module.settings, "gtfs_data_dir", tmp_path)
    monkeypatch.setattr(OtpClient, "plan", routed)
    response = client.post(
        "/v1/navigation/plan",
        json={
            "origin": {"latitude": 32.07, "longitude": 34.78},
            "destination": {"latitude": 31.78, "longitude": 35.22},
        },
    )

    assert response.status_code == 503
    assert "schedule index" in response.json()["detail"]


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
    stop_search = client.get("/v1/stops/search", params={"q": "תחנה"})
    assert stop_search.status_code == 503
    stop = client.get("/v1/stops/gtfs-stop-1")
    assert stop.status_code == 503
    assert stop.json()["detail"] == "מאגר התחנות אינו זמין כעת"
    exact = client.get("/v1/journey-points/jp:2026-08-07:trip-18:1")
    assert exact.status_code == 503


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

    stop = client.get("/v1/stops/stop-arlozorov-terminal")
    assert stop.status_code == 200
    assert stop.headers["cache-control"] == "no-store, max-age=0"
    assert stop.json()["point"] == {
        "id": "stop-arlozorov-terminal",
        "name": "מסוף ארלוזורוב",
        "secondaryName": "תל אביב–יפו",
        "coordinate": {"latitude": 32.0838, "longitude": 34.7967},
        "kind": "stop",
        "modes": ["bus"],
    }
    assert stop.json()["arrivals"][0]["status"] == "live"
    assert "distanceMeters" not in stop.json()["point"]
    assert client.get("/v1/stops/missing").status_code == 404
    assert client.get(f"/v1/stops/{'a' * 129}").status_code == 422

    capabilities = client.get("/v1/meta/capabilities")
    assert capabilities.status_code == 200
    jerusalem = next(item for item in capabilities.json() if item["sourceId"] == "jerusalem-lrt")
    assert jerusalem["feedHealth"] == "unsupported"
    tel_aviv = next(item for item in capabilities.json() if item["sourceId"] == "tel-aviv-lrt")
    assert tel_aviv["feedHealth"] == "unsupported"
    assert tel_aviv["schedules"] is True
    assert tel_aviv["tripUpdates"] is False
    bus = next(item for item in capabilities.json() if item["sourceId"] == "mot-bus")
    assert bus["feedHealth"] == "unconfigured"
    assert bus["serviceAlertsHealth"] == "unconfigured"
    assert "טרם הוגדר" in bus["note"]


def test_fixture_route_catalogue_is_searchable_and_bounded() -> None:
    response = client.get("/v1/routes/search", params={"q": "480 אגד"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["query"] == "480 אגד"
    assert payload["attribution"] == "נתוני הדגמה מקומיים"
    assert payload["results"][0] == {
        "routeId": "route-480",
        "lineLabel": "480",
        "longName": "תל אביב–יפו — ירושלים",
        "operatorId": "egged",
        "operatorName": "אגד",
        "mode": "bus",
        "destinations": ["ירושלים — התחנה המרכזית", "תל אביב — מסוף ארלוזורוב"],
        "color": "#2878C8",
    }
    assert client.get("/v1/routes/search", params={"q": " "}).json()["results"] == []
    assert client.get("/v1/routes/search", params={"q": "a" * 81}).status_code == 422
    assert client.get("/v1/routes/search", params={"q": "480", "limit": 21}).status_code == 422
    assert client.get(f"/v1/reliability/{'a' * 129}").status_code == 422
    assert client.get(f"/v1/journey-points/{'a' * 129}").status_code == 422


def test_fixture_stop_catalogue_is_location_free_searchable_and_bounded() -> None:
    response = client.get("/v1/stops/search", params={"q": "סבידור"})

    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=60"
    payload = response.json()
    assert payload["query"] == "סבידור"
    assert payload["attribution"] == "נתוני הדגמה מקומיים"
    assert payload["results"] == [{
        "id": "station-savidor-center",
        "name": "תל אביב סבידור מרכז",
        "secondaryName": "רכבת ישראל",
        "coordinate": {"latitude": 32.0834, "longitude": 34.7982},
        "kind": "station",
        "modes": ["rail"],
    }]
    assert "distanceMeters" not in payload["results"][0]
    assert "arrivals" not in payload["results"][0]
    assert client.get("/v1/stops/search", params={"q": "ס"}).status_code == 422
    assert client.get("/v1/stops/search", params={"q": "א" * 81}).status_code == 422
    assert client.get(
        "/v1/stops/search", params={"q": "סבידור", "limit": 21}
    ).status_code == 422


def test_indexed_route_search_and_empty_reliability_are_official_not_fixture(
    tmp_path, monkeypatch
) -> None:
    route = {
        "routeId": "route-18",
        "lineLabel": "18",
        "longName": "מרכז העיר — התחנה המרכזית",
        "operatorId": "operator-1",
        "operatorName": "מפעיל בדיקה",
        "mode": "bus",
        "destinations": ["מרכז העיר", "התחנה המרכזית"],
        "color": "#2878C8",
    }
    stop = {
        "id": "gtfs-stop-100",
        "name": "תחנת מרכז",
        "secondaryName": "ירושלים · רציף 2",
        "coordinate": {"latitude": 31.78, "longitude": 35.22},
        "kind": "stop",
        "modes": ["bus", "light_rail"],
    }

    class FakeIndex:
        def __init__(self, path):
            assert path == tmp_path / INDEX_FILE

        def search_routes(self, query, *, limit):
            assert query == "18"
            assert limit == 5
            return [route]

        def search_stops(self, query, *, limit):
            assert query == "תחנת מרכז"
            assert limit == 5
            return [stop]

        def route_detail(self, route_id):
            return route if route_id == "route-18" else None

        def route_directions(self, route_id):
            return (
                [
                    {"directionId": 0, "label": "מרכז העיר"},
                    {"directionId": 1, "label": "התחנה המרכזית"},
                ]
                if route_id == "route-18"
                else []
            )

    monkeypatch.setattr(main_module, "ScheduleIndex", FakeIndex)
    monkeypatch.setattr(main_module.settings, "schedule_index_enabled", True)
    monkeypatch.setattr(main_module.settings, "gtfs_data_dir", tmp_path)
    monkeypatch.setattr(main_module, "outcome_store", None)

    search = client.get("/v1/routes/search", params={"q": "18", "limit": 5})
    stop_search = client.get(
        "/v1/stops/search",
        params={"q": "תחנת מרכז", "limit": 5},
    )
    reliability = client.get("/v1/reliability/route-18")

    assert search.status_code == 200
    assert search.json()["attribution"] == "לוח הזמנים הרשמי של משרד התחבורה"
    assert search.json()["results"] == [route]
    assert stop_search.status_code == 200
    assert stop_search.json()["attribution"] == "לוח הזמנים הרשמי של משרד התחבורה"
    assert stop_search.json()["results"] == [stop]
    assert reliability.status_code == 200
    assert reliability.json() == {
        "lineId": "route-18",
        "lineLabel": "18",
        "operator": "מפעיל בדיקה",
        "mode": "bus",
        "periodLabel": "עדיין אין מדגם אמינות לקו הזה",
        "sampleSize": 0,
        "coveragePercent": 0,
        "measurementStatus": "learning",
        "unknownCount": 0,
        "conflictingCount": 0,
        "availableDirections": [
            {"directionId": 0, "label": "מרכז העיר"},
            {"directionId": 1, "label": "התחנה המרכזית"},
        ],
        "selectedDirectionId": None,
        "metrics": [
            {"label": "נסיעות שפעלו מתוך המדגם שנפתר", "value": None, "unit": "percent"},
            {"label": "איחור חציוני שנצפה", "value": None, "unit": "minutes"},
            {"label": "מועמדות לאי-הפעלה", "value": None, "unit": "count"},
            {"label": "נסיעות ללא מספיק ראיות", "value": None, "unit": "count"},
        ],
        "delayDistribution": {
            "sampleSize": 0,
            "measurementStatus": "learning",
            "definition": (
                "חלוקה תיאורית של דרך, לא תקן רשמי. מבוססת רק על תצפיות רשמיות "
                "שבהן הרכב זוהה בתחנה."
            ),
            "buckets": [
                {
                    "id": "early",
                    "label": "הקדימה ביותר מדקה",
                    "count": 0,
                    "percent": 0,
                },
                {
                    "id": "near_schedule",
                    "label": "מדקה לפני עד 2 דקות אחרי",
                    "count": 0,
                    "percent": 0,
                },
                {
                    "id": "delay_2_5",
                    "label": "2–5 דקות אחרי",
                    "count": 0,
                    "percent": 0,
                },
                {
                    "id": "delay_5_10",
                    "label": "5–10 דקות אחרי",
                    "count": 0,
                    "percent": 0,
                },
                {
                    "id": "delay_10_20",
                    "label": "10–20 דקות אחרי",
                    "count": 0,
                    "percent": 0,
                },
                {
                    "id": "delay_over_20",
                    "label": "יותר מ־20 דקות אחרי",
                    "count": 0,
                    "percent": 0,
                },
            ],
        },
        "byHour": [],
        "byWeekday": [
            {
                "weekday": weekday,
                "observedPercent": None,
                "medianDelayMinutes": None,
                "coveragePercent": 0,
                "sampleSize": 0,
                "measurementStatus": "learning",
            }
            for weekday in range(7)
        ],
    }
    assert client.get("/v1/reliability/missing").status_code == 404


def test_prediction_advisory_overlay_is_supplemental_and_never_relabels_live(
    monkeypatch,
) -> None:
    seen_statuses = []

    class Predictions:
        def advisory_for_journey_point(
            self,
            journey_point_id,
            *,
            now,
            channel,
            current_status,
        ):
            del now
            assert journey_point_id.startswith("jp:2026-08-07:")
            assert channel == "nearby"
            seen_statuses.append(current_status)
            if current_status == "live":
                return None
            return OperationRiskAdvisory(
                status="higher_risk",
                risk_level="elevated",
                message="זו אינה הודעת ביטול.",
                source_label="מודל היסטורי מבוקר",
                model_version="1.0.0",
                source_cutoff_at=datetime(2026, 8, 7, 8, tzinfo=UTC),
                exact_evidence_count=20,
                route_evidence_count=300,
            )

    points = [
        {
            "id": "stop-1",
            "arrivals": [
                {
                    "journeyPointId": "jp:2026-08-07:trip-live:1",
                    "status": "live",
                },
                {
                    "journeyPointId": "jp:2026-08-07:trip-scheduled:1",
                    "status": "scheduled_only",
                },
            ],
        }
    ]
    monkeypatch.setattr(main_module, "prediction_activation_store", Predictions())

    result = main_module._overlay_prediction_advisories(points)

    assert seen_statuses == ["live", "scheduled_only"]
    assert result[0]["arrivals"][0]["status"] == "live"
    assert "riskAdvisory" not in result[0]["arrivals"][0]
    assert result[0]["arrivals"][1]["status"] == "scheduled_only"
    assert result[0]["arrivals"][1]["riskAdvisory"]["status"] == "higher_risk"


def test_current_passenger_evidence_is_separate_bounded_and_conservative(
    monkeypatch,
) -> None:
    now = datetime.now(UTC)

    def summary(point_id, report_type, supporters, status="supported", disagreements=0):
        return PassengerEvidenceSummary(
            journey_point_id=point_id,
            report_type=report_type,
            report_count=1,
            supporter_count=supporters,
            disagreement_count=disagreements,
            occurred_at=now,
            expires_at=now + timedelta(minutes=20),
            agreement_status=status,
        )

    class EvidenceStore:
        def active_evidence_for_journey_points(self, point_ids, *, now):
            del now
            assert tuple(point_ids) == (
                "jp-confirmed",
                "jp-live",
                "jp-conflict",
                "jp-full",
            )
            return {
                "jp-confirmed": (summary("jp-confirmed", "arrived", 3),),
                "jp-live": (summary("jp-live", "arrived", 3),),
                "jp-conflict": (
                    summary("jp-conflict", "arrived", 3),
                    summary("jp-conflict", "did_not_arrive", 1, "awaiting"),
                ),
                "jp-full": (summary("jp-full", "completely_full", 3),),
            }

    points = [{
        "id": "stop-1",
        "arrivals": [
            {"journeyPointId": "jp-confirmed", "status": "scheduled_only"},
            {"journeyPointId": "jp-live", "status": "live"},
            {"journeyPointId": "jp-conflict", "status": "scheduled_only"},
            {"journeyPointId": "jp-full", "status": "scheduled_only"},
        ],
    }]
    monkeypatch.setattr(main_module, "report_store", EvidenceStore())

    result = main_module._overlay_passenger_evidence(points)
    arrivals = result[0]["arrivals"]

    assert arrivals[0]["status"] == "confirmed"
    assert arrivals[0]["communityEvidence"][0]["supporterCount"] == 3
    assert arrivals[1]["status"] == "live"
    assert arrivals[2]["status"] == "scheduled_only"
    assert {item["agreementStatus"] for item in arrivals[2]["communityEvidence"]} == {
        "disputed"
    }
    assert arrivals[3]["status"] == "scheduled_only"
    assert arrivals[3]["communityEvidence"][0]["type"] == "completely_full"
    serialized = json.dumps(result)
    assert "actor" not in serialized
    assert "latitude" not in serialized
    assert "longitude" not in serialized
    assert "likely_not_arriving" not in serialized


def test_enabled_but_unconfigured_siri_never_fakes_live_data(monkeypatch) -> None:
    class FakeIndex:
        def __init__(self, path):
            del path

        def nearby(self, latitude, longitude, radius):
            del latitude, longitude, radius
            scheduled = datetime.now(UTC) + timedelta(minutes=5)
            return [
                {
                    "id": "gtfs-stop-near",
                    "arrivals": [
                        {
                            "id": "jp-1",
                            "journeyPointId": "jp-1",
                            "tripRef": "trip-18",
                            "mode": "bus",
                            "line": "18",
                            "destination": "מרכז",
                            "scheduledAt": scheduled.isoformat(),
                            "expectedAt": scheduled.isoformat(),
                            "minutes": 5,
                            "status": "scheduled_only",
                            "feedHealth": "healthy",
                            "sourceLabel": "לוח זמנים רשמי",
                            "crowding": "unknown",
                        }
                    ],
                }
            ]

        def monitoring_refs(self, point_ids):
            assert tuple(point_ids) == ("gtfs-stop-near",)
            return {"gtfs-stop-near": "100"}

    monkeypatch.setattr(main_module, "ScheduleIndex", FakeIndex)
    monkeypatch.setattr(main_module.settings, "schedule_index_enabled", True)
    monkeypatch.setattr(main_module.settings, "siri_enabled", True)
    monkeypatch.setattr(main_module.settings, "mot_siri_url", None)
    monkeypatch.setattr(main_module.settings, "mot_siri_access_key", None)
    monkeypatch.setattr(main_module, "siri_gateway", None)

    response = client.get("/v1/nearby", params={"latitude": 31.78, "longitude": 35.22})
    arrival = response.json()[0]["arrivals"][0]
    assert arrival["status"] == "data_unavailable"
    assert arrival["feedHealth"] == "unconfigured"


def test_fresh_siri_observation_overlays_the_real_schedule(monkeypatch) -> None:
    scheduled = datetime.now(UTC) + timedelta(minutes=5)

    class FakeIndex:
        def __init__(self, path):
            del path

        def arrivals(self, point_id):
            assert point_id == "gtfs-stop-near"
            return [
                {
                    "id": "jp-1",
                    "journeyPointId": "jp-1",
                    "tripRef": "trip-18",
                    "mode": "bus",
                    "line": "18",
                    "destination": "מרכז",
                    "scheduledAt": scheduled.isoformat(),
                    "expectedAt": scheduled.isoformat(),
                    "minutes": 5,
                    "status": "scheduled_only",
                    "feedHealth": "healthy",
                    "sourceLabel": "לוח זמנים רשמי",
                    "crowding": "unknown",
                }
            ]

        def monitoring_refs(self, point_ids):
            assert tuple(point_ids) == ("gtfs-stop-near",)
            return {"gtfs-stop-near": "100"}

    class FakeGateway:
        async def get(self, refs):
            assert tuple(refs) == ("100",)
            now = datetime.now(UTC)
            visit = SiriStopVisit(
                monitoring_ref="100",
                line_ref="18",
                direction_ref="1",
                journey_ref="trip-18",
                vehicle_ref="vehicle-7",
                operator_ref="operator-1",
                destination_name="מרכז",
                recorded_at=now,
                aimed_arrival=scheduled,
                expected_arrival=scheduled + timedelta(minutes=2),
                aimed_departure=None,
                expected_departure=None,
                vehicle_at_stop=False,
                latitude=31.78,
                longitude=35.22,
                bearing=90,
            )
            return SiriLiveResult("healthy", (visit,), now, "a" * 64, False)

    monkeypatch.setattr(main_module, "ScheduleIndex", FakeIndex)
    monkeypatch.setattr(main_module.settings, "schedule_index_enabled", True)
    monkeypatch.setattr(main_module.settings, "siri_enabled", True)
    monkeypatch.setattr(main_module.settings, "mot_siri_url", "https://example.test")
    monkeypatch.setattr(main_module.settings, "mot_siri_access_key", "secret")
    monkeypatch.setattr(main_module, "siri_gateway", FakeGateway())

    response = client.get("/v1/arrivals/gtfs-stop-near")
    arrival = response.json()[0]
    assert arrival["status"] == "live"
    assert arrival["sourceLabel"] == "SIRI — משרד התחבורה"


def test_reliability_is_available_but_unconfigured_reports_are_not_discarded() -> None:
    reliability = client.get("/v1/reliability/480")
    assert reliability.status_code == 200
    assert reliability.json()["coveragePercent"] > 90
    direction = client.get("/v1/reliability/480?directionId=1")
    assert direction.status_code == 200
    assert direction.json()["selectedDirectionLabel"] == "תל אביב — מסוף ארלוזורוב"
    assert direction.json()["sampleSize"] == 616
    assert direction.json()["metrics"][0]["value"] == 91.9

    response = client.post(
        "/v1/reports",
        json={
            "journeyPointId": "jp-480-01",
            "type": "arrived",
            "occurredAt": datetime.now(UTC).isoformat(),
            "location": {"latitude": 32.08, "longitude": 34.78},
            "horizontalAccuracyMeters": 20,
        },
        headers={"X-Report-Actor": "a" * 32},
    )
    assert response.status_code == 503
    assert "טרם הוגדרה" in response.json()["detail"]


def test_real_reliability_keeps_unknowns_and_coverage_receipts(tmp_path, monkeypatch) -> None:
    store = OutcomeStore(tmp_path / "outcomes.sqlite3")
    now = datetime.now(UTC)
    for index in range(30):
        resolution = resolve_journey(
            JourneyEvidence(
                journey_key=f"jp:{now.date().isoformat()}:trip-{index}",
                scheduled_at=now - timedelta(days=1),
                route_id="route-18",
                route_label="18",
                operator_id="operator-1",
                operator_name="מפעיל",
                mode="bus",
                official=OfficialJourneyEvidence(
                    observation_count=int(index < 20),
                    actual_delay_seconds=(120,) if index < 20 else (),
                    observation_refs=(f"visit-{index}",) if index < 20 else (),
                ),
            )
        )
        store.save(resolution, resolved_at=now)
    for index in range(20):
        resolution = resolve_journey(
            JourneyEvidence(
                journey_key=f"previous-{index}",
                scheduled_at=now - timedelta(days=29),
                route_id="route-18",
                route_label="18",
                operator_id="operator-1",
                operator_name="מפעיל",
                mode="bus",
                official=OfficialJourneyEvidence(
                    observation_count=1,
                    actual_delay_seconds=(60,),
                    observation_refs=(f"previous-visit-{index}",),
                ),
            )
        )
        store.save(resolution, resolved_at=now)
    monkeypatch.setattr(main_module, "outcome_store", store)

    response = client.get("/v1/reliability/route-18")
    body = response.json()
    assert response.status_code == 200
    assert body["sampleSize"] == 30
    assert body["coveragePercent"] == 66.67
    assert body["unknownCount"] == 10
    assert body["metrics"][0]["value"] == 100
    assert body["metrics"][1]["value"] == 2
    assert body["measurementStatus"] == "eligible"
    assert body["delayDistribution"]["sampleSize"] == 20
    assert body["delayDistribution"]["measurementStatus"] == "learning"
    assert sum(
        bucket["count"] for bucket in body["delayDistribution"]["buckets"]
    ) == 20
    assert next(
        bucket
        for bucket in body["delayDistribution"]["buckets"]
        if bucket["id"] == "near_schedule"
    ) == {
        "id": "near_schedule",
        "label": "מדקה לפני עד 2 דקות אחרי",
        "count": 20,
        "percent": 100,
    }
    assert "comparisonPeriodLabel" not in body
    assert all("trend" not in metric for metric in body["metrics"])
    operator_body = client.get("/v1/accountability/operators").json()
    assert operator_body["operators"][0]["measurementStatus"] == "eligible"
    assert "comparisonPeriodLabel" not in operator_body
    assert all(
        "trend" not in metric
        for metric in operator_body["operators"][0]["metrics"]
    )
    assert client.get("/v1/reliability/missing").status_code == 404


def test_real_reliability_compares_two_eligible_periods(tmp_path, monkeypatch) -> None:
    store = OutcomeStore(tmp_path / "outcomes.sqlite3")
    now = datetime.now(UTC)
    current = tuple(
        resolve_journey(
            JourneyEvidence(
                journey_key=f"current-{index}",
                scheduled_at=now - timedelta(days=1, hours=index % 2),
                route_id="route-18",
                route_label="18",
                operator_id="operator-1",
                operator_name="מפעיל",
                mode="bus",
                official=OfficialJourneyEvidence(
                    observation_count=1,
                    actual_delay_seconds=(60,),
                    observation_refs=(f"current-visit-{index}",),
                ),
            )
        )
        for index in range(40)
    )
    previous = tuple(
        resolve_journey(
            JourneyEvidence(
                journey_key=f"previous-{index}",
                scheduled_at=now - timedelta(days=29, hours=index % 2),
                route_id="route-18",
                route_label="18",
                operator_id="operator-1",
                operator_name="מפעיל",
                mode="bus",
                official=OfficialJourneyEvidence(
                    observation_count=int(index < 30),
                    explicit_cancellation_count=int(index >= 30),
                    actual_delay_seconds=(180,) if index < 30 else (),
                    observation_refs=(f"previous-visit-{index}",) if index < 30 else (),
                ),
            )
        )
        for index in range(60)
    )
    store.save_many(current + previous, resolved_at=now)
    monkeypatch.setattr(main_module, "outcome_store", store)

    response = client.get("/v1/reliability/route-18")
    body = response.json()

    assert response.status_code == 200
    assert body["measurementStatus"] == "eligible"
    assert body["comparisonPeriodLabel"] == "לעומת 28 הימים שקדמו להם"
    assert body["metrics"][0] == {
        "label": "נסיעות שפעלו מתוך המדגם שנפתר",
        "value": 100,
        "unit": "percent",
        "trend": 50,
        "trendDirection": "higher_is_better",
    }
    assert body["metrics"][1] == {
        "label": "איחור חציוני שנצפה",
        "value": 1,
        "unit": "minutes",
        "trend": -2,
        "trendDirection": "lower_is_better",
    }
    assert body["delayDistribution"]["measurementStatus"] == "eligible"
    assert body["delayDistribution"]["sampleSize"] == 40
    assert next(
        bucket
        for bucket in body["delayDistribution"]["buckets"]
        if bucket["id"] == "near_schedule"
    )["percent"] == 100
    assert [item["weekday"] for item in body["byWeekday"]] == list(range(7))
    assert sum(item["sampleSize"] for item in body["byWeekday"]) == 40
    measured_weekday = next(
        item for item in body["byWeekday"] if item["sampleSize"] > 0
    )
    assert measured_weekday["observedPercent"] == 100
    assert measured_weekday["medianDelayMinutes"] == 1
    assert measured_weekday["coveragePercent"] == 100
    assert measured_weekday["measurementStatus"] == "eligible"

    operator_response = client.get("/v1/accountability/operators?mode=bus")
    operator_body = operator_response.json()
    assert operator_response.status_code == 200
    assert operator_body["available"] is True
    assert operator_body["mode"] == "bus"
    assert operator_body["comparisonPeriodLabel"] == "לעומת 28 הימים שקדמו להם"
    assert operator_body["operators"][0] == {
        "operatorId": "operator-1",
        "operatorName": "מפעיל",
        "mode": "bus",
        "sampleSize": 40,
        "coveragePercent": 100,
        "measurementStatus": "eligible",
        "unknownCount": 0,
        "conflictingCount": 0,
        "metrics": [
            {
                "label": "נסיעות שפעלו מתוך המדגם שנפתר",
                "value": 100,
                "unit": "percent",
                "trend": 50,
                "trendDirection": "higher_is_better",
            },
            {
                "label": "איחור ממוצע שנצפה",
                "value": 1,
                "unit": "minutes",
                "trend": -2,
                "trendDirection": "lower_is_better",
            },
            {"label": "מועמדות לאי-הפעלה", "value": 0, "unit": "count"},
        ],
    }
    assert client.get("/v1/accountability/operators?mode=rail").json()["operators"] == []
    assert client.get("/v1/accountability/operators?mode=walk").status_code == 422


def test_reliability_recomputes_every_metric_for_the_selected_direction(
    tmp_path,
    monkeypatch,
) -> None:
    store = OutcomeStore(tmp_path / "direction-outcomes.sqlite3")
    now = datetime.now(UTC)
    direction_zero = tuple(
        resolve_journey(
            JourneyEvidence(
                journey_key=f"direction-zero-{index}",
                scheduled_at=now - timedelta(days=1, hours=index % 3),
                route_id="route-18",
                route_label="18",
                operator_id="operator-1",
                operator_name="מפעיל",
                mode="bus",
                direction_id=0,
                official=OfficialJourneyEvidence(
                    observation_count=1,
                    actual_delay_seconds=(60,),
                    observation_refs=(f"zero-visit-{index}",),
                ),
            )
        )
        for index in range(30)
    )
    direction_one = tuple(
        resolve_journey(
            JourneyEvidence(
                journey_key=f"direction-one-{index}",
                scheduled_at=now - timedelta(days=1, hours=index % 3),
                route_id="route-18",
                route_label="18",
                operator_id="operator-1",
                operator_name="מפעיל",
                mode="bus",
                direction_id=1,
                official=OfficialJourneyEvidence(
                    observation_count=int(index < 20),
                    explicit_cancellation_count=int(index >= 20),
                    actual_delay_seconds=(600,) if index < 20 else (),
                    observation_refs=(f"one-visit-{index}",) if index < 20 else (),
                ),
            )
        )
        for index in range(30)
    )
    store.save_many(direction_zero + direction_one, resolved_at=now)
    monkeypatch.setattr(main_module, "outcome_store", store)
    monkeypatch.setattr(main_module.settings, "schedule_index_enabled", False)

    combined = client.get("/v1/reliability/route-18")
    outbound = client.get("/v1/reliability/route-18?directionId=0")
    inbound = client.get("/v1/reliability/route-18?directionId=1")

    assert combined.status_code == outbound.status_code == inbound.status_code == 200
    assert combined.json()["sampleSize"] == 60
    assert combined.json()["availableDirections"] == [
        {"directionId": 0, "label": "כיוון 1"},
        {"directionId": 1, "label": "כיוון 2"},
    ]
    assert outbound.json()["selectedDirectionLabel"] == "כיוון 1"
    assert outbound.json()["sampleSize"] == 30
    assert outbound.json()["metrics"][0]["value"] == 100
    assert outbound.json()["metrics"][1]["value"] == 1
    assert outbound.json()["delayDistribution"]["sampleSize"] == 30
    assert sum(item["sampleSize"] for item in outbound.json()["byWeekday"]) == 30
    assert inbound.json()["selectedDirectionLabel"] == "כיוון 2"
    assert inbound.json()["sampleSize"] == 30
    assert inbound.json()["metrics"][0]["value"] == 66.67
    assert inbound.json()["metrics"][1]["value"] == 10
    assert inbound.json()["metrics"][2]["value"] == 0
    assert inbound.json()["delayDistribution"]["sampleSize"] == 20
    assert sum(item["sampleSize"] for item in inbound.json()["byWeekday"]) == 30
    assert client.get("/v1/reliability/route-18?directionId=2").status_code == 422


def test_delay_distribution_buckets_are_exhaustive_and_non_overlapping() -> None:
    boundary_samples = (-61, -60, 120, 121, 300, 301, 600, 601, 1200, 1201) * 3
    period = main_module._RouteReliabilityPeriod(
        hours=(),
        scheduled=30,
        resolved=30,
        operated=30,
        ghost_candidates=0,
        unknown=0,
        conflicting=0,
        delay_samples=boundary_samples,
    )

    distribution = main_module._delay_distribution(period)

    assert distribution["sampleSize"] == 30
    assert distribution["measurementStatus"] == "eligible"
    assert [bucket["id"] for bucket in distribution["buckets"]] == [
        "early",
        "near_schedule",
        "delay_2_5",
        "delay_5_10",
        "delay_10_20",
        "delay_over_20",
    ]
    assert [bucket["count"] for bucket in distribution["buckets"]] == [3, 6, 6, 6, 6, 3]
    assert [bucket["percent"] for bucket in distribution["buckets"]] == [
        10,
        20,
        20,
        20,
        20,
        10,
    ]
    assert sum(bucket["count"] for bucket in distribution["buckets"]) == 30
    assert "לא תקן רשמי" in distribution["definition"]


def test_accountability_issues_exposes_confirmed_patterns_not_raw_claims(monkeypatch) -> None:
    now = datetime.now(UTC)
    requested_directions = []

    class IssueStore:
        def issue_evidence(self, start, end, *, route_id, direction_id):
            assert start < end
            assert route_id == "route-18"
            requested_directions.append(direction_id)
            return tuple(
                ReportIssueEvidence(
                    report_id=f"report-{index}",
                    journey_point_id=f"jp:{now.date().isoformat()}:trip-{index}:1",
                    journey_key=f"jp:{now.date().isoformat()}:trip-{index}",
                    report_type="passed_without_stopping",
                    occurred_at=now,
                    stop_id="stop-1",
                    stop_name="תחנת מרכז",
                    route_id="route-18",
                    route_label="18",
                    operator_id="operator-1",
                    operator_name="מפעיל",
                    mode="bus",
                    latitude=32.08,
                    longitude=34.78,
                    agreeing_confirmations=2,
                    disagreeing_confirmations=0,
                    direction_id=direction_id if direction_id is not None else 0,
                    direction_label=(
                        "מסוף מערב" if direction_id == 1 else "מרכז העיר"
                    ),
                )
                for index in range(3)
            )

        def participating_stop_call_counts(self, start, end, scopes):
            assert start < end
            return {scope: 30 for scope in scopes}

    class IssueScheduleIndex:
        def __init__(self, path):
            assert path.name == "schedule-index.sqlite3"

        def scheduled_stop_call_counts(self, start, end, scopes):
            assert start < end
            return {scope: 100 for scope in scopes}

    class IssueHistoryStore:
        def __init__(self, path):
            assert path.name == "gtfs-history.sqlite3"

        def stop_call_counts(self, start, end, scopes):
            assert start < end

            class Measurement:
                def __init__(self):
                    self.counts = {scope: 100 for scope in scopes}
                    self.covered_days = 28
                    self.total_days = 28
                    self.coverage_percent = 100
                    self.version_count = 2
                    self.complete = True

            return Measurement()

    monkeypatch.setattr(main_module, "report_store", IssueStore())
    monkeypatch.setattr(main_module.settings, "schedule_index_enabled", True)
    monkeypatch.setattr(main_module, "ScheduleIndex", IssueScheduleIndex)
    monkeypatch.setattr(main_module, "GtfsHistoryStore", IssueHistoryStore)

    response = client.get("/v1/accountability/issues?routeId=route-18&days=28")
    body = response.json()

    assert response.status_code == 200
    assert body["routeId"] == "route-18"
    assert body["directionId"] is None
    assert body["available"] is True
    assert body["patterns"][0]["reportType"] == "passed_without_stopping"
    assert body["patterns"][0]["corroboratedIncidents"] == 3
    assert body["patterns"][0]["measurementStatus"] == "eligible"
    assert body["patterns"][0]["directionId"] == 0
    assert body["patterns"][0]["directionLabel"] == "מרכז העיר"
    assert body["patterns"][0]["scheduledStopCalls"] == 100
    assert (
        body["patterns"][0]["scheduledStopCallsSource"]
        == "versioned_gtfs_archive"
    )
    assert body["patterns"][0]["scheduleHistoryCoveredDays"] == 28
    assert body["patterns"][0]["scheduleHistoryTotalDays"] == 28
    assert body["patterns"][0]["scheduleHistoryCoveragePercent"] == 100
    assert body["patterns"][0]["scheduleHistoryVersionCount"] == 2
    assert body["patterns"][0]["participatingStopCalls"] == 30
    assert body["patterns"][0]["participationCoveragePercent"] == 30
    assert body["patterns"][0]["corroboratedIncidentPercentOfParticipatingCalls"] == 10
    assert body["patterns"][0]["rateMeasurementStatus"] == "eligible"
    assert body["areas"][0]["measurementStatus"] == "learning"
    assert body["areas"][0]["stopNames"] == ["תחנת מרכז"]
    assert body["areas"][0]["routeLabels"] == ["18"]
    assert body["areas"][0]["operatorNames"] == ["מפעיל"]
    selected = client.get(
        "/v1/accountability/issues?routeId=route-18&directionId=1&days=28"
    )
    assert selected.status_code == 200
    assert selected.json()["directionId"] == 1
    assert selected.json()["patterns"][0]["directionId"] == 1
    assert selected.json()["patterns"][0]["directionLabel"] == "מסוף מערב"
    assert requested_directions == [None, 1]
    assert client.get(
        "/v1/accountability/issues?routeId=route-18&directionId=2"
    ).status_code == 422


def test_accountability_issues_is_optional_when_reporting_is_not_configured(
    monkeypatch,
) -> None:
    monkeypatch.setattr(main_module, "report_store", None)
    body = client.get("/v1/accountability/issues?routeId=route-18").json()
    assert body["available"] is False
    assert body["patterns"] == []
    assert body["areas"] == []


def test_operator_reliability_is_optional_without_accountability_store(monkeypatch) -> None:
    monkeypatch.setattr(main_module, "outcome_store", None)
    body = client.get("/v1/accountability/operators").json()
    assert body["available"] is False
    assert body["operators"] == []
    assert "comparisonPeriodLabel" not in body


def test_journey_alert_is_server_validated_and_optional(tmp_path, monkeypatch) -> None:
    now = datetime.now(UTC)
    context = JourneyPointContext(
        journey_point_id=f"jp:{now.date().isoformat()}:trip-18:1",
        trip_id="trip-18",
        service_date=now.date(),
        stop_sequence=1,
        stop_id="stop-1",
        stop_code="100",
        latitude=32.08,
        longitude=34.78,
        scheduled_at=now + timedelta(minutes=30),
        stop_name="תחנת מרכז",
        route_id="route-18",
        route_label="18",
        operator_id="operator-1",
        operator_name="מפעיל",
        mode="bus",
        headsign="מרכז",
    )
    store = AlertStore(
        tmp_path / "alerts.sqlite3",
        actor_hash_key="alert-actor-secret-" * 3,
        push_token_encryption_key=Fernet.generate_key().decode(),
    )
    monkeypatch.setattr(main_module, "alert_store", store)
    monkeypatch.setattr(main_module, "_report_context", lambda journey_point_id: context)
    body = {
        "journeyPointId": context.journey_point_id,
        "pushToken": "ExpoPushToken[example-device-token-123456]",
        "leadMinutes": 5,
    }

    response = client.post(
        "/v1/alerts/journeys",
        json=body,
        headers={"X-Report-Actor": "a" * 64},
    )

    assert response.status_code == 200
    assert response.json()["accepted"] is True
    assert client.post(
        "/v1/alerts/journeys",
        json={**body, "pushToken": "invalid-token-value-long-enough"},
        headers={"X-Report-Actor": "a" * 64},
    ).status_code == 422

    monkeypatch.setattr(main_module, "alert_store", None)
    assert client.post(
        "/v1/alerts/journeys",
        json=body,
        headers={"X-Report-Actor": "a" * 64},
    ).status_code == 503


def test_report_is_server_validated_persisted_and_independently_confirmed(
    tmp_path, monkeypatch
) -> None:
    now = datetime.now(UTC)

    class FakeIndex:
        def __init__(self, path):
            del path

        def journey_point_context(self, journey_point_id):
            return JourneyPointContext(
                journey_point_id=journey_point_id,
                trip_id="trip-18",
                service_date=now.date(),
                stop_sequence=1,
                stop_id="near",
                stop_code="100",
                latitude=32.08,
                longitude=34.78,
                scheduled_at=now,
            )

    store = ReportStore(tmp_path / "reports.sqlite3", actor_hash_key="server-secret-" * 4)
    (tmp_path / INDEX_FILE).touch()
    monkeypatch.setattr(main_module, "ScheduleIndex", FakeIndex)
    monkeypatch.setattr(main_module.settings, "gtfs_data_dir", tmp_path)
    monkeypatch.setattr(main_module, "report_store", store)
    body = {
        "journeyPointId": f"jp:{now.date().isoformat()}:trip-18:1",
        "type": "arrived",
        "occurredAt": now.isoformat(),
        "location": {"latitude": 32.0801, "longitude": 34.7801},
        "horizontalAccuracyMeters": 20,
    }

    stale_report = client.post(
        "/v1/reports",
        json={
            **body,
            "occurredAt": (now - timedelta(minutes=3)).isoformat(),
        },
        headers={"X-Report-Actor": "z" * 64},
    )
    assert stale_report.status_code == 200
    assert stale_report.json()["accepted"] is False
    assert "זמן הקבלה בשרת" in stale_report.json()["message"]

    report = client.post(
        "/v1/reports", json=body, headers={"X-Report-Actor": "a" * 64}
    )
    assert report.status_code == 200
    assert report.json()["accepted"] is True
    assert report.json()["proximityBucket"] == "0-50"

    own_active = client.get(
        "/v1/reports/active",
        params={"journeyPointId": body["journeyPointId"]},
        headers={"X-Report-Actor": "a" * 64},
    )
    assert own_active.status_code == 200
    assert own_active.json() == []
    other_active = client.get(
        "/v1/reports/active",
        params={"journeyPointId": body["journeyPointId"]},
        headers={"X-Report-Actor": "b" * 64},
    )
    assert other_active.status_code == 200
    assert other_active.headers["cache-control"] == "no-store"
    assert other_active.json()[0] == {
        "id": report.json()["id"],
        "journeyPointId": body["journeyPointId"],
        "type": "arrived",
        "occurredAt": now.isoformat().replace("+00:00", "Z"),
        "expiresAt": report.json()["expiresAt"],
        "independentConfirmations": 0,
        "agreementStatus": "awaiting",
    }
    active_batch = client.post(
        "/v1/reports/active/current",
        json={
            "journeyPointIds": [
                body["journeyPointId"],
                "jp:2026-08-07:missing:1",
                body["journeyPointId"],
            ]
        },
        headers={"X-Report-Actor": "b" * 64},
    )
    assert active_batch.status_code == 200
    assert active_batch.headers["cache-control"] == "no-store"
    assert active_batch.json() == other_active.json()
    own_batch = client.post(
        "/v1/reports/active/current",
        json={"journeyPointIds": [body["journeyPointId"]]},
        headers={"X-Report-Actor": "a" * 64},
    )
    assert own_batch.json() == []

    stale_confirmation = client.post(
        f"/v1/reports/{report.json()['id']}/confirmations",
        json={
            "agrees": True,
            "occurredAt": (now - timedelta(minutes=3)).isoformat(),
            "location": {"latitude": 32.0801, "longitude": 34.7801},
            "horizontalAccuracyMeters": 20,
        },
        headers={"X-Report-Actor": "b" * 64},
    )
    assert stale_confirmation.status_code == 422
    assert "זמן הקבלה בשרת" in stale_confirmation.json()["detail"]

    duplicate = client.post(
        "/v1/reports",
        json={**body, "type": "completely_full"},
        headers={"X-Report-Actor": "a" * 64},
    )
    assert duplicate.status_code == 409

    confirmation = client.post(
        f"/v1/reports/{report.json()['id']}/confirmations",
        json={
            "agrees": True,
            "occurredAt": now.isoformat(),
            "location": {"latitude": 32.0801, "longitude": 34.7801},
            "horizontalAccuracyMeters": 20,
        },
        headers={"X-Report-Actor": "b" * 64},
    )
    assert confirmation.status_code == 200
    assert confirmation.json()["independentConfirmations"] == 1
    assert client.get(
        "/v1/reports/active",
        params={"journeyPointId": body["journeyPointId"]},
        headers={"X-Report-Actor": "b" * 64},
    ).json() == []
    visible_after_confirmation = client.get(
        "/v1/reports/active",
        params={"journeyPointId": body["journeyPointId"]},
        headers={"X-Report-Actor": "c" * 64},
    ).json()
    assert visible_after_confirmation[0]["independentConfirmations"] == 1
    assert "location" not in visible_after_confirmation[0]
    assert "actor" not in visible_after_confirmation[0]


def test_report_integrity_challenge_is_bound_to_the_exact_api_request(
    tmp_path, monkeypatch
) -> None:
    now = datetime.now(UTC)

    class FakeIndex:
        def __init__(self, path):
            del path

        def journey_point_context(self, journey_point_id):
            return JourneyPointContext(
                journey_point_id=journey_point_id,
                trip_id="trip-18",
                service_date=now.date(),
                stop_sequence=1,
                stop_id="near",
                stop_code="100",
                latitude=32.08,
                longitude=34.78,
                scheduled_at=now,
            )

    report_store = ReportStore(
        tmp_path / "reports.sqlite3",
        actor_hash_key="server-secret-" * 4,
    )
    integrity_store = DeviceIntegrityStore(
        tmp_path / "integrity.sqlite3",
        actor_hash_key="server-secret-" * 4,
    )
    expected = {"request_hash": ""}

    def decoded_token(_token):
        return {
            "tokenPayloadExternal": {
                "requestDetails": {
                    "requestPackageName": "il.derech.transit",
                    "requestHash": expected["request_hash"],
                    "timestampMillis": str(round(datetime.now(UTC).timestamp() * 1000)),
                },
                "appIntegrity": {
                    "appRecognitionVerdict": "PLAY_RECOGNIZED",
                    "packageName": "il.derech.transit",
                },
                "deviceIntegrity": {
                    "deviceRecognitionVerdict": ["MEETS_DEVICE_INTEGRITY"],
                },
                "accountDetails": {"appLicensingVerdict": "LICENSED"},
            }
        }

    integrity_service = DeviceIntegrityService(
        mode="enforced",
        store=integrity_store,
        play_verifier=GooglePlayIntegrityVerifier(
            package_name="il.derech.transit",
            service_account_file=tmp_path / "unused.json",
            decoder=decoded_token,
        ),
    )
    (tmp_path / INDEX_FILE).touch()
    monkeypatch.setattr(main_module, "ScheduleIndex", FakeIndex)
    monkeypatch.setattr(main_module.settings, "gtfs_data_dir", tmp_path)
    monkeypatch.setattr(main_module.settings, "device_integrity_mode", "enforced")
    monkeypatch.setattr(main_module, "report_store", report_store)
    monkeypatch.setattr(main_module, "device_integrity_service", integrity_service)
    actor = "a" * 64
    body = {
        "journeyPointId": f"jp:{now.date().isoformat()}:trip-18:1",
        "type": "arrived",
        "occurredAt": now.isoformat(),
        "location": {"latitude": 32.0801, "longitude": 34.7801},
        "horizontalAccuracyMeters": 20,
    }
    body_hash = report_submission_body_hash(ReportSubmission.model_validate(body))
    challenge = client.post(
        "/v1/integrity/challenges",
        json={"action": "report.submit", "bodyHash": body_hash},
        headers={"X-Report-Actor": actor},
    )
    assert challenge.status_code == 200
    expected["request_hash"] = challenge.json()["challenge"]
    proof = {
        "platform": "android",
        "challengeId": challenge.json()["id"],
        "token": "t" * 64,
    }

    tampered = client.post(
        "/v1/reports",
        json={**body, "type": "completely_full", "integrityProof": proof},
        headers={"X-Report-Actor": actor},
    )
    assert tampered.status_code == 409

    accepted = client.post(
        "/v1/reports",
        json={**body, "integrityProof": proof},
        headers={"X-Report-Actor": actor},
    )
    assert accepted.status_code == 200
    evidence = report_store.evidence_for_journey(
        f"jp:{now.date().isoformat()}:trip-18"
    )
    assert evidence[0].reporter_device_attested is True
