import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

import transit_backend.deployment_smoke as smoke_module
from transit_backend.config import Settings
from transit_backend.deployment_smoke import (
    DEFAULT_PROBES,
    DEFAULT_ROUTE_PROBES,
    DeploymentSmokeError,
    DeploymentSmokeReceipt,
    SmokeProbe,
    main,
    run_production_siri_smoke,
    write_siri_evidence,
)
from transit_backend.release_readiness import evaluate_beta_readiness

NOW = datetime(2026, 8, 7, 9, tzinfo=UTC)
BASE_URL = "https://api.derech.example"
GTFS_SHA = "a" * 64
TRIP_ID_SHA = "b" * 64
SERVICE_ALERT_SHA = "c" * 64
OFFICIAL_ENVIRONMENT_HEADERS = {"X-Derech-Data-Environment": "official"}


def test_production_smoke_requires_fresh_bus_and_rail_and_writes_atomic_receipt(
    tmp_path,
) -> None:
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return _response_for(request)

    receipt = run_production_siri_smoke(
        BASE_URL,
        now=NOW,
        transport=httpx.MockTransport(handler),
    )

    assert receipt.gtfs_sha256 == GTFS_SHA
    assert receipt.trip_id_map_sha256 == TRIP_ID_SHA
    assert receipt.live_mode_counts == {"bus": 1, "rail": 1}
    assert receipt.service_alert_payload_hash == SERVICE_ALERT_SHA
    assert receipt.service_alert_count == 2
    assert receipt.probe_count == len(DEFAULT_PROBES)
    assert receipt.route_probe_at == datetime(2026, 8, 9, 6, 30, tzinfo=UTC)
    assert receipt.route_probe_results == {
        "walk_tel_aviv": "walk",
        "bus_beer_sheva": "bus",
        "rail_tel_aviv_haifa": "rail",
        "jerusalem_lrt": "light_rail",
        "tel_aviv_lrt": "light_rail",
    }
    assert receipt.expires_at == NOW + timedelta(days=7)
    assert receipt.evidence_ref.startswith("smoke/siri/20260807T090000Z-")
    assert BASE_URL not in json.dumps(receipt.as_evidence())
    assert receipt.as_evidence()["details"]["dataEnvironment"] == "official"
    assert receipt.as_service_alert_evidence()["details"]["dataEnvironment"] == "official"
    assert receipt.as_otp_evidence()["details"]["dataEnvironment"] == "official"
    assert len([request for request in requests if request.url.path == "/v1/nearby"]) == 4
    assert len(
        [request for request in requests if request.url.path == "/v1/navigation/plan"]
    ) == len(DEFAULT_ROUTE_PROBES)
    exact_requests = [
        request for request in requests
        if request.url.path.startswith("/v1/journey-points/")
    ]
    assert len(exact_requests) == 1
    assert exact_requests[0].url.path.endswith("jp:bus:1")
    assert all(
        request.headers["user-agent"].startswith("DerechReleaseSmoke/")
        for request in requests
    )

    evidence_path = tmp_path / "release-evidence.local.json"
    evidence_path.write_text(
        json.dumps(
            {
                "schemaVersion": 1,
                "checks": {
                    "privacy_legal_review": {
                        "status": "passed",
                        "verifiedAt": NOW.isoformat(),
                        "evidenceRef": "legal/review-1",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    write_siri_evidence(evidence_path, receipt)
    persisted = json.loads(evidence_path.read_text(encoding="utf-8"))
    assert "privacy_legal_review" in persisted["checks"]
    assert persisted["checks"]["siri_authorized_live"] == receipt.as_evidence()
    assert persisted["checks"]["service_alerts_authorized_feed"] == (
        receipt.as_service_alert_evidence()
    )
    assert persisted["checks"]["otp_national_graph"] == receipt.as_otp_evidence()

    readiness = evaluate_beta_readiness(
        Settings(_env_file=None),
        evidence_path=evidence_path,
        now=NOW,
    )
    siri_gate = next(check for check in readiness.checks if check.code == "siri_authorized_live")
    assert siri_gate.status == "pass"
    service_alert_gate = next(
        check
        for check in readiness.checks
        if check.code == "service_alerts_authorized_feed"
    )
    assert service_alert_gate.status == "pass"
    otp_gate = next(check for check in readiness.checks if check.code == "otp_national_graph")
    assert otp_gate.status == "pass"


@pytest.mark.parametrize("header_value", (None, "demo", "OFFICIAL", " official "))
def test_smoke_requires_exact_official_environment_receipt(header_value) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        response = _response_for(request)
        if request.url.path != "/v1/health":
            return response
        headers = dict(response.headers)
        headers.pop("x-derech-data-environment", None)
        if header_value is not None:
            headers["X-Derech-Data-Environment"] = header_value
        return httpx.Response(200, json=response.json(), headers=headers)

    with pytest.raises(DeploymentSmokeError) as captured:
        run_production_siri_smoke(
            BASE_URL,
            now=NOW,
            transport=httpx.MockTransport(handler),
        )

    assert captured.value.code == "data_environment_unverified"


@pytest.mark.parametrize(
    ("endpoint", "override", "expected_code"),
    (
        ("/v1/health", {"fixtureMode": True}, "production_health_failed"),
        ("/v1/health", {"generatedAt": "2026-08-07T08:00:00+00:00"}, "production_health_failed"),
        ("/v1/meta/feeds/gtfs", {"sha256": "short"}, "gtfs_not_current"),
        ("/v1/meta/feeds/gtfs", {"routes": True}, "gtfs_not_current"),
        ("/v1/meta/feeds/gtfs", {"routeTypes": {"2": 1, "3": 1}}, "gtfs_not_current"),
        ("/v1/meta/feeds/gtfs", {"tripIdMapIndexed": False}, "gtfs_not_current"),
        ("/v1/meta/capabilities", [], "capabilities_failed"),
        ("/v1/meta/feeds/siri", {"health": "outage"}, "siri_health_failed"),
        ("/v1/meta/feeds/siri", {"rawRetentionDays": True}, "siri_health_failed"),
        ("/v1/meta/feeds/siri", {"maxSourceAgeSeconds": True}, "siri_health_failed"),
        ("/v1/meta/feeds/siri", {"checkedAt": "2026-08-07T08:00:00+00:00"}, "siri_health_failed"),
        ("/v1/meta/feeds/service-alerts", {"health": "outage"}, "service_alert_health_failed"),
        ("/v1/meta/feeds/service-alerts", {"payloadHash": "short"}, "service_alert_health_failed"),
        ("/v1/meta/feeds/service-alerts", {"minimumRequestIntervalSeconds": 299}, "service_alert_health_failed"),
        ("/v1/meta/feeds/service-alerts", {"feedTimestamp": "2026-08-07T08:00:00+00:00"}, "service_alert_health_failed"),
        ("/v1/nearby", [], "live_modes_missing"),
    ),
)
def test_smoke_refuses_fixture_stale_incomplete_or_unhealthy_evidence(
    endpoint,
    override,
    expected_code,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        response = _response_for(request)
        if request.url.path != endpoint:
            return response
        if isinstance(override, list):
            return httpx.Response(200, json=override, headers=response.headers)
        payload = response.json()
        payload.update(override)
        return httpx.Response(200, json=payload, headers=response.headers)

    with pytest.raises(DeploymentSmokeError) as captured:
        run_production_siri_smoke(
            BASE_URL,
            now=NOW,
            transport=httpx.MockTransport(handler),
        )
    assert captured.value.code == expected_code
    assert BASE_URL not in str(captured.value)


def test_smoke_rejects_stale_live_observation() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        response = _response_for(request)
        if request.url.path != "/v1/nearby":
            return response
        payload = response.json()
        for point in payload:
            for arrival in point["arrivals"]:
                arrival["observedAt"] = (NOW - timedelta(minutes=10)).isoformat()
        return httpx.Response(200, json=payload, headers=response.headers)

    with pytest.raises(DeploymentSmokeError) as captured:
        run_production_siri_smoke(
            BASE_URL,
            now=NOW,
            transport=httpx.MockTransport(handler),
        )
    assert captured.value.code == "live_modes_missing"


@pytest.mark.parametrize(
    "override",
    (
        {"sourceHealth": "outage"},
        {"itineraries": []},
        {"itineraries": [{"legs": [{"mode": "walk"}]}]},
        {
            "itineraries": [
                {
                    "departureAt": NOW.isoformat(),
                    "arrivalAt": (NOW + timedelta(minutes=20)).isoformat(),
                    "durationMinutes": 20,
                    "legs": [{"mode": "bus"}],
                }
            ]
        },
    ),
)
def test_smoke_rejects_unhealthy_or_unmapped_route_probe(override) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        response = _response_for(request)
        if request.url.path != "/v1/navigation/plan":
            return response
        payload = response.json()
        payload.update(override)
        return httpx.Response(200, json=payload, headers=response.headers)

    with pytest.raises(DeploymentSmokeError) as captured:
        run_production_siri_smoke(
            BASE_URL,
            now=NOW,
            transport=httpx.MockTransport(handler),
        )

    assert captured.value.code == "route_probe_failed"


@pytest.mark.parametrize(
    "payload",
    (
        {"point": {}, "arrival": {}},
        {
            "point": {
                "id": "gtfs-stop-1",
                "name": "תחנה",
                "kind": "stop",
                "coordinate": {"latitude": 32.08, "longitude": 34.78},
                "distanceMeters": 10,
            },
            "arrival": {
                "journeyPointId": "jp:bus:1",
                "mode": "bus",
                "line": "18",
                "destination": "מרכז",
                "scheduledAt": NOW.isoformat(),
            },
        },
    ),
)
def test_smoke_rejects_broken_or_privacy_expansive_exact_target(payload) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/v1/journey-points/"):
            return httpx.Response(200, json=payload, headers=OFFICIAL_ENVIRONMENT_HEADERS)
        return _response_for(request)

    with pytest.raises(DeploymentSmokeError) as captured:
        run_production_siri_smoke(
            BASE_URL,
            now=NOW,
            transport=httpx.MockTransport(handler),
        )

    assert captured.value.code == "journey_point_failed"


@pytest.mark.parametrize(
    "base_url",
    (
        "http://api.example",
        "https://user:password@api.example",
        "https://api.example?token=secret",
        "https://api.example#fragment",
        "not-a-url",
    ),
)
def test_smoke_requires_a_credential_free_https_base_url(base_url) -> None:
    with pytest.raises(ValueError, match="HTTPS"):
        run_production_siri_smoke(base_url, now=NOW)


@pytest.mark.parametrize(("probes", "timeout"), (((), 30), (DEFAULT_PROBES * 6, 30), (DEFAULT_PROBES, 0)))
def test_smoke_validates_bounded_probe_and_timeout_inputs(probes, timeout) -> None:
    with pytest.raises(ValueError):
        run_production_siri_smoke(BASE_URL, probes=probes, timeout_seconds=timeout, now=NOW)


@pytest.mark.parametrize("route_probes", ((), DEFAULT_ROUTE_PROBES * 3))
def test_smoke_validates_bounded_route_probe_inputs(route_probes) -> None:
    with pytest.raises(ValueError):
        run_production_siri_smoke(BASE_URL, route_probes=route_probes, now=NOW)


def test_http_and_json_failures_are_redacted() -> None:
    scenarios = (
        (lambda request: httpx.Response(503, text="secret-token"), "unexpected_http_status"),
        (
            lambda request: httpx.Response(
                200,
                text="secret-token",
                headers=OFFICIAL_ENVIRONMENT_HEADERS,
            ),
            "invalid_json",
        ),
        (
            lambda request: (_ for _ in ()).throw(httpx.ConnectError("secret-token")),
            "transport_failed",
        ),
    )
    for handler, code in scenarios:
        with pytest.raises(DeploymentSmokeError) as captured:
            run_production_siri_smoke(
                BASE_URL,
                now=NOW,
                transport=httpx.MockTransport(handler),
            )
        assert captured.value.code == code
        assert "secret-token" not in str(captured.value)


def test_writer_refuses_to_replace_an_invalid_evidence_file(tmp_path) -> None:
    path = tmp_path / "evidence.json"
    original = "not-json-secret"
    path.write_text(original, encoding="utf-8")

    with pytest.raises(DeploymentSmokeError) as captured:
        write_siri_evidence(path, _receipt())
    assert captured.value.code == "evidence_invalid"
    assert path.read_text(encoding="utf-8") == original

    path.write_text(json.dumps({"schemaVersion": 2, "checks": {}}), encoding="utf-8")
    with pytest.raises(DeploymentSmokeError, match="אינו תקין"):
        write_siri_evidence(path, _receipt())


def test_cli_writes_success_and_returns_safe_failure(tmp_path, monkeypatch, capsys) -> None:
    real_smoke = smoke_module.run_production_siri_smoke
    monkeypatch.setattr(
        smoke_module,
        "run_production_siri_smoke",
        lambda *args, **kwargs: _receipt(),
    )
    output = tmp_path / "evidence.json"
    assert main(["--base-url", BASE_URL, "--output", str(output), "--json"]) == 0
    success = json.loads(capsys.readouterr().out)
    assert success["status"] == "passed"
    assert output.is_file()

    monkeypatch.setattr(smoke_module, "run_production_siri_smoke", real_smoke)
    assert main(
        [
            "--base-url",
            "http://unsafe.example?token=secret",
            "--output",
            str(output),
            "--json",
        ]
    ) == 1
    failure = json.loads(capsys.readouterr().out)
    assert failure["status"] == "failed"
    assert "secret" not in json.dumps(failure)


@pytest.mark.parametrize(
    "value",
    (
        "תל אביב,32.08,34.79",
        "חיפה,32.79,35.03,1500",
    ),
)
def test_cli_accepts_static_israeli_probe_format(value) -> None:
    probe = smoke_module._parse_probe(value)
    assert isinstance(probe, SmokeProbe)
    assert 100 <= probe.radius_meters <= 5000


@pytest.mark.parametrize(
    "value",
    (
        "missing",
        "name,not-a-number,35",
        "name,40,35",
        "name,32,35,99999",
    ),
)
def test_cli_rejects_invalid_or_non_israeli_probes(value) -> None:
    with pytest.raises(Exception, match="תקינ|ישראל|נדרש"):
        smoke_module._parse_probe(value)


def test_smoke_requires_timezone_aware_clock() -> None:
    with pytest.raises(ValueError, match="אזור זמן"):
        run_production_siri_smoke(BASE_URL, now=NOW.replace(tzinfo=None))


def test_route_probe_time_parser_requires_an_explicit_timezone() -> None:
    assert smoke_module._parse_probe_time("2026-08-09T09:30:00+03:00") == datetime(
        2026, 8, 9, 6, 30, tzinfo=UTC
    )
    with pytest.raises(Exception, match="אזור זמן"):
        smoke_module._parse_probe_time("2026-08-09T09:30:00")
    with pytest.raises(ValueError, match="אזור זמן"):
        run_production_siri_smoke(
            BASE_URL,
            route_probe_at=datetime(2026, 8, 9, 9, 30, tzinfo=UTC).replace(
                tzinfo=None
            ),
            now=NOW,
        )


def _response_for(request: httpx.Request) -> httpx.Response:
    response = _response_without_environment_receipt(request)
    response.headers.update(OFFICIAL_ENVIRONMENT_HEADERS)
    return response


def _response_without_environment_receipt(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/v1/health":
        return httpx.Response(
            200,
            json={
                "status": "ok",
                "environment": "production",
                "fixtureMode": False,
                "gtfsConfigured": True,
                "siriConfigured": True,
                "siriEnabled": True,
                "siriRawAuditEncrypted": True,
                "serviceAlertsEnabled": True,
                "serviceAlertsConfigured": True,
                "otpConfigured": True,
                "scheduleIndexConfigured": True,
                "generatedAt": NOW.isoformat(),
            },
        )
    if path == "/v1/meta/feeds/gtfs":
        return httpx.Response(
            200,
            json={
                "available": True,
                "fetchedAt": (NOW - timedelta(hours=2)).isoformat(),
                "sha256": GTFS_SHA,
                "agencies": 30,
                "routes": 7000,
                "stops": 35000,
                "trips": 300000,
                "stopTimes": 11000000,
                "routeTypes": {"0": 20, "2": 900, "3": 6000},
                "tripIdMapAvailable": True,
                "tripIdMapFetchedAt": (NOW - timedelta(hours=2)).isoformat(),
                "tripIdMapSha256": TRIP_ID_SHA,
                "tripIdMapRecords": 1200000,
                "siriTripMappings": 1200000,
                "tripIdMapIndexed": True,
            },
        )
    if path == "/v1/meta/capabilities":
        return httpx.Response(
            200,
            json=[
                _capability("mot-bus", "healthy", live=True),
                _capability("israel-rail", "healthy", live=True),
                _capability("jerusalem-lrt", "unsupported", live=False),
                _capability("tel-aviv-lrt", "unsupported", live=False),
            ],
        )
    if path == "/v1/navigation/plan":
        request_payload = json.loads(request.content)
        latitude = round(request_payload["origin"]["latitude"], 4)
        mode = {
            32.0729: "walk",
            31.2436: "bus",
            32.0834: "rail",
            31.7888: "light_rail",
            32.0840: "light_rail",
        }[latitude]
        departure_at = datetime.fromisoformat(request_payload["departureAt"])
        leg = {"id": f"leg-{mode}", "mode": mode}
        if mode != "walk":
            leg["journeyPointId"] = f"jp:{mode}:probe"
        return httpx.Response(
            200,
            json={
                "sourceHealth": "healthy",
                "itineraries": [
                    {
                        "id": f"otp-{mode}",
                        "departureAt": departure_at.isoformat(),
                        "arrivalAt": (departure_at + timedelta(minutes=20)).isoformat(),
                        "durationMinutes": 20,
                        "legs": [leg],
                    }
                ],
            },
        )
    if path == "/v1/nearby":
        return httpx.Response(
            200,
            json=[
                {
                    "id": "point-public",
                    "arrivals": [
                        _live_arrival("bus", "jp:bus:1"),
                        _live_arrival("rail", "jp:rail:1"),
                    ],
                }
            ],
        )
    if path.startswith("/v1/journey-points/"):
        reference = path.removeprefix("/v1/journey-points/")
        return httpx.Response(
            200,
            json={
                "point": {
                    "id": "gtfs-stop-public",
                    "name": "תחנה ציבורית",
                    "coordinate": {"latitude": 32.08, "longitude": 34.78},
                    "kind": "stop",
                },
                "arrival": {
                    "journeyPointId": reference,
                    "mode": "bus",
                    "line": "18",
                    "destination": "מרכז העיר",
                    "scheduledAt": (NOW + timedelta(minutes=5)).isoformat(),
                },
            },
        )
    if path == "/v1/meta/feeds/siri":
        return httpx.Response(
            200,
            json={
                "enabled": True,
                "configured": True,
                "health": "healthy",
                "checkedAt": NOW.isoformat(),
                "errorCode": None,
                "rawAuditEncrypted": True,
                "rawRetentionDays": 30,
                "minimumRequestIntervalSeconds": 1,
                "maxSourceAgeSeconds": 90,
            },
        )
    if path == "/v1/meta/feeds/service-alerts":
        return httpx.Response(
            200,
            json={
                "enabled": True,
                "configured": True,
                "health": "healthy",
                "checkedAt": NOW.isoformat(),
                "feedTimestamp": (NOW - timedelta(minutes=2)).isoformat(),
                "payloadHash": SERVICE_ALERT_SHA,
                "errorCode": None,
                "currentAlerts": 2,
                "minimumRequestIntervalSeconds": 300,
                "maxSourceAgeSeconds": 600,
                "retentionDays": 180,
            },
        )
    raise AssertionError(f"Unexpected path {path}")


def _capability(source_id: str, health: str, *, live: bool) -> dict[str, object]:
    return {
        "sourceId": source_id,
        "feedHealth": health,
        "schedules": True,
        "positions": live,
        "tripUpdates": live,
        "serviceAlertsHealth": "healthy",
        "cancellations": True,
    }


def _live_arrival(mode: str, reference: str) -> dict[str, object]:
    return {
        "journeyPointId": reference,
        "mode": mode,
        "status": "live",
        "feedHealth": "healthy",
        "observedAt": (NOW - timedelta(seconds=20)).isoformat(),
    }


def _receipt() -> DeploymentSmokeReceipt:
    return DeploymentSmokeReceipt(
        verified_at=NOW,
        expires_at=NOW + timedelta(days=7),
        evidence_ref="smoke/siri/test-receipt",
        gtfs_sha256=GTFS_SHA,
        trip_id_map_sha256=TRIP_ID_SHA,
        siri_checked_at=NOW,
        service_alert_checked_at=NOW,
        service_alert_feed_timestamp=NOW - timedelta(minutes=2),
        service_alert_payload_hash=SERVICE_ALERT_SHA,
        service_alert_count=2,
        probe_count=4,
        live_mode_counts={"bus": 1, "rail": 1},
        route_probe_at=datetime(2026, 8, 9, 6, 30, tzinfo=UTC),
        route_probe_results={probe.name: probe.required_mode for probe in DEFAULT_ROUTE_PROBES},
    )
