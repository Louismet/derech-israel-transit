import json
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.fernet import Fernet

import transit_backend.release_readiness as readiness_module
from transit_backend.config import Settings
from transit_backend.feed_sync import CURRENT_ARCHIVE, TRIP_ID_ARCHIVE, TRIP_ID_METADATA_FILE
from transit_backend.gtfs_normalize import OTP_ARCHIVE, REPORT_FILE
from transit_backend.release_contracts import (
    GOOGLE_KEY_API_TARGETS,
    GOOGLE_KEY_APPLICATION_ID,
    GOOGLE_KEY_RESTRICTION_KINDS,
    GOOGLE_KEY_SMOKE_VERSION,
    OTP_ROUTE_PROBE_RESULTS,
    PRODUCTION_SMOKE_VERSION,
)
from transit_backend.release_readiness import (
    EVIDENCE_GATES,
    evaluate_beta_readiness,
    load_backend_settings,
    load_mobile_environment,
    main,
    render_text,
)
from transit_backend.schedule_index import INDEX_FILE, INDEX_METADATA_FILE
from transit_backend.supabase_contract import (
    SUPABASE_SMOKE_VERSION,
    SUPABASE_TABLE_CONTRACT,
    supabase_project_ref_hash,
    supabase_schema_contract_hash,
)

NOW = datetime(2026, 8, 7, 9, tzinfo=UTC)


def test_default_readiness_is_honestly_incomplete_and_never_prints_secrets(
    capsys,
) -> None:
    secret = "report-secret-that-must-never-appear-123456"
    settings = Settings(_env_file=None, report_actor_hash_key=secret)

    result = evaluate_beta_readiness(settings, now=NOW)
    payload = json.dumps(result.to_payload(), ensure_ascii=False)
    text = render_text(result)

    assert result.configuration_ready is False
    assert result.deployment_ready is False
    assert any(check.code == "siri_configured" and check.status == "fail" for check in result.checks)
    assert any(
        check.code == "service_alerts_configured" and check.status == "fail"
        for check in result.checks
    )
    assert all(
        check.status == "manual"
        for check in result.checks
        if check.code in EVIDENCE_GATES
    )
    assert secret not in payload
    assert secret not in text
    assert "הבטא עדיין אינה מוכנה לפריסה" in text

    assert main(["--json", "--strict"]) == 1
    assert secret not in capsys.readouterr().out


def test_complete_config_and_fresh_receipts_pass_strict_readiness(tmp_path) -> None:
    settings = _complete_settings(tmp_path)
    evidence_path = _write_evidence(tmp_path, verified_at=NOW - timedelta(hours=1))

    result = evaluate_beta_readiness(
        settings,
        mobile_environment=_complete_mobile_environment(),
        evidence_path=evidence_path,
        now=NOW,
    )

    assert result.configuration_ready is True
    assert result.deployment_ready is True
    assert {check.status for check in result.checks} == {"pass"}
    assert "הבטא מוכנה לפריסה" in render_text(result)


def test_strict_readiness_rejects_unpaired_or_malformed_smoke_receipts(tmp_path) -> None:
    evidence_path = _write_evidence(tmp_path, verified_at=NOW - timedelta(hours=1))
    original = json.loads(evidence_path.read_text(encoding="utf-8"))
    mutations = (
        ("siri_authorized_live", "details", "dataEnvironment", "demo"),
        ("service_alerts_authorized_feed", "details", "smokeVersion", "old-version"),
        ("siri_authorized_live", "details", "gtfsSha256", "short"),
        ("service_alerts_authorized_feed", "details", "payloadHash", "short"),
        ("service_alerts_authorized_feed", None, "evidenceRef", "smoke/service-alerts/other-run"),
        ("otp_national_graph", "details", "routeProbeResults", {"walk_tel_aviv": "walk"}),
        ("otp_national_graph", "details", "gtfsSha256", "d" * 64),
        ("otp_national_graph", None, "evidenceRef", "smoke/otp/other-run"),
    )

    for code, container, field, value in mutations:
        payload = json.loads(json.dumps(original))
        target = payload["checks"][code]
        if container is not None:
            target = target[container]
        target[field] = value
        evidence_path.write_text(json.dumps(payload), encoding="utf-8")

        result = evaluate_beta_readiness(
            _complete_settings(tmp_path),
            mobile_environment=_complete_mobile_environment(),
            evidence_path=evidence_path,
            now=NOW,
        )
        statuses = {check.code: check.status for check in result.checks}

        assert statuses["siri_authorized_live"] == "manual"
        assert statuses["service_alerts_authorized_feed"] == "manual"
        assert statuses["otp_national_graph"] == "manual"
        assert result.deployment_ready is False


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("smokeVersion", "old-version"),
        ("schemaContractHash", "short"),
        ("projectRefHash", "d" * 64),
        ("writeReceiptHash", "short"),
        ("tableCount", 1),
        ("writeVerified", False),
    ),
)
def test_strict_readiness_rejects_invalid_supabase_machine_receipt(
    tmp_path,
    field,
    value,
) -> None:
    evidence_path = _write_evidence(tmp_path, verified_at=NOW - timedelta(hours=1))
    payload = json.loads(evidence_path.read_text(encoding="utf-8"))
    payload["checks"]["supabase_migrations_applied"]["details"][field] = value
    evidence_path.write_text(json.dumps(payload), encoding="utf-8")

    result = evaluate_beta_readiness(
        _complete_settings(tmp_path),
        mobile_environment=_complete_mobile_environment(),
        evidence_path=evidence_path,
        now=NOW,
    )
    gate = next(
        check for check in result.checks if check.code == "supabase_migrations_applied"
    )

    assert gate.status == "manual"
    assert result.deployment_ready is False


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("smokeVersion", "old-version"),
        ("distinctKeys", False),
        ("projectNumberHash", "short"),
        ("keyResourceHashes", {"android": "b" * 64}),
        (
            "keyResourceHashes",
            {"android": "b" * 64, "ios": "b" * 64, "server": "d" * 64},
        ),
        ("apiTargets", {"server": "places.googleapis.com"}),
        ("restrictionKinds", {"server": "serverKeyRestrictions"}),
    ),
)
def test_strict_readiness_rejects_invalid_google_key_machine_receipt(
    tmp_path,
    field,
    value,
) -> None:
    evidence_path = _write_evidence(tmp_path, verified_at=NOW - timedelta(hours=1))
    payload = json.loads(evidence_path.read_text(encoding="utf-8"))
    payload["checks"]["google_key_restrictions"]["details"][field] = value
    evidence_path.write_text(json.dumps(payload), encoding="utf-8")

    result = evaluate_beta_readiness(
        _complete_settings(tmp_path),
        mobile_environment=_complete_mobile_environment(),
        evidence_path=evidence_path,
        now=NOW,
    )
    gate = next(check for check in result.checks if check.code == "google_key_restrictions")

    assert gate.status == "manual"
    assert result.deployment_ready is False


def test_beta_rejects_enforcement_reused_secrets_and_unsafe_origins(tmp_path) -> None:
    settings = _complete_settings(tmp_path)
    settings.device_integrity_mode = "enforced"
    settings.api_allowed_origins = "https://app.example.test,http://localhost:8081"
    settings.alert_actor_hash_key = settings.report_actor_hash_key

    result = evaluate_beta_readiness(
        settings,
        mobile_environment=_complete_mobile_environment(),
        now=NOW,
    )
    statuses = {check.code: check.status for check in result.checks}

    assert statuses["cross_platform_integrity"] == "fail"
    assert statuses["secure_allowed_origins"] == "fail"
    assert statuses["secret_separation"] == "fail"


def test_beta_rejects_schedule_index_built_from_another_trip_id_map(tmp_path) -> None:
    settings = _complete_settings(tmp_path)
    metadata_path = settings.gtfs_data_dir / INDEX_METADATA_FILE
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["tripIdSourceSha256"] = "c" * 64
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")

    result = evaluate_beta_readiness(
        settings,
        mobile_environment=_complete_mobile_environment(),
        now=NOW,
    )

    artifacts = next(
        check for check in result.checks if check.code == "national_data_artifacts"
    )
    assert artifacts.status == "fail"


def test_mobile_env_loader_reads_only_allowlisted_values_and_validates_mobile_gate(
    tmp_path,
) -> None:
    env_path = tmp_path / "mobile.env"
    env_path.write_text(
        """# build configuration
export EXPO_PUBLIC_API_URL='https://api.example.test'
GOOGLE_MAPS_ANDROID_API_KEY="android-key-that-is-long-enough"
GOOGLE_MAPS_IOS_API_KEY=ios-key-that-is-long-enough
EXPO_PUBLIC_GOOGLE_CLOUD_PROJECT_NUMBER=123456789012
EXPO_PUBLIC_EAS_PROJECT_ID=123e4567-e89b-42d3-a456-426614174000
EXPO_PUBLIC_APP_ATTEST_ENABLED=true
APP_ATTEST_ENVIRONMENT=production
UNRELATED_SECRET=must-be-ignored
""",
        encoding="utf-8",
    )

    loaded = load_mobile_environment(env_path)

    assert loaded == _complete_mobile_environment()
    assert "UNRELATED_SECRET" not in loaded
    with pytest.raises(ValueError, match="does not exist"):
        load_mobile_environment(tmp_path / "missing.env")


def test_backend_env_relative_paths_resolve_from_the_env_file(tmp_path) -> None:
    env_path = tmp_path / "backend" / ".env"
    env_path.parent.mkdir()
    env_path.write_text(
        "GTFS_DATA_DIR=data\nGOOGLE_APPLICATION_CREDENTIALS=secrets/google.json\n",
        encoding="utf-8",
    )

    settings = load_backend_settings(env_path)

    assert settings.gtfs_data_dir == (env_path.parent / "data").resolve()
    assert settings.google_application_credentials == (
        env_path.parent / "secrets/google.json"
    ).resolve()
    assert settings.apple_app_attest_root_certificate_path.is_absolute()


@pytest.mark.parametrize(
    ("entry_override", "age", "expected"),
    (
        ({"status": "failed"}, timedelta(hours=1), "manual"),
        ({"evidenceRef": "https://ops.example.test/run?token=secret"}, timedelta(hours=1), "manual"),
        ({"verifiedAt": "not-a-date"}, timedelta(hours=1), "manual"),
        ({"expiresAt": "2026-08-01T00:00:00+00:00"}, timedelta(hours=1), "manual"),
        ({}, timedelta(days=400), "manual"),
        ({"verifiedAt": "2026-08-08T10:00:00+00:00"}, timedelta(hours=1), "manual"),
    ),
)
def test_invalid_or_expired_receipts_remain_manual(
    tmp_path,
    entry_override,
    age,
    expected,
) -> None:
    verified_at = NOW - age
    evidence_path = _write_evidence(
        tmp_path,
        verified_at=verified_at,
        overrides={"privacy_legal_review": entry_override},
    )

    result = evaluate_beta_readiness(
        _complete_settings(tmp_path),
        mobile_environment=_complete_mobile_environment(),
        evidence_path=evidence_path,
        now=NOW,
    )
    privacy = next(check for check in result.checks if check.code == "privacy_legal_review")

    assert privacy.status == expected
    assert result.deployment_ready is False


@pytest.mark.parametrize(
    "content",
    (
        "not-json",
        json.dumps({"schemaVersion": 2, "checks": {}}),
        json.dumps({"schemaVersion": 1, "checks": []}),
    ),
)
def test_invalid_evidence_manifest_is_a_safe_failure(tmp_path, content) -> None:
    evidence_path = tmp_path / "evidence.json"
    evidence_path.write_text(content, encoding="utf-8")

    result = evaluate_beta_readiness(
        _complete_settings(tmp_path),
        mobile_environment=_complete_mobile_environment(),
        evidence_path=evidence_path,
        now=NOW,
    )

    manifest = next(check for check in result.checks if check.code == "evidence_manifest")
    assert manifest.status == "fail"


def test_readiness_requires_timezone_aware_clock(tmp_path) -> None:
    with pytest.raises(ValueError, match="timezone"):
        evaluate_beta_readiness(
            _complete_settings(tmp_path),
            mobile_environment=_complete_mobile_environment(),
            now=NOW.replace(tzinfo=None),
        )


def test_readiness_helper_failures_and_success_text_cli(tmp_path, monkeypatch, capsys) -> None:
    assert readiness_module._parse_timestamp("2026-08-08T12:00:00") is None
    assert readiness_module._safe_evidence_reference(None) is False
    assert readiness_module._valid_fernet_key(None) is False
    assert readiness_module._valid_fernet_key("invalid") is False

    class BrokenPath:
        def is_file(self):
            raise OSError("private filesystem detail")

    assert readiness_module._nonempty_file(BrokenPath()) is False

    mobile_env = tmp_path / "mobile.env"
    mobile_env.write_text("EXPO_PUBLIC_API_URL=https://api.example.test\n", encoding="utf-8")
    ready = readiness_module.ReleaseReadiness(
        profile="hebrew-beta",
        generated_at=NOW,
        checks=(),
    )
    monkeypatch.setattr(readiness_module, "evaluate_beta_readiness", lambda *args, **kwargs: ready)

    assert readiness_module.main(["--mobile-env-file", str(mobile_env)]) == 0
    assert "הבטא מוכנה לפריסה" in capsys.readouterr().out


def _complete_settings(tmp_path) -> Settings:
    data_dir = tmp_path / "data"
    data_dir.mkdir(exist_ok=True)
    for name in (CURRENT_ARCHIVE, TRIP_ID_ARCHIVE, OTP_ARCHIVE, REPORT_FILE, INDEX_FILE):
        (data_dir / name).write_bytes(b"verified-artifact")
    trip_id_sha = "b" * 64
    (data_dir / TRIP_ID_METADATA_FILE).write_text(
        json.dumps({"sha256": trip_id_sha, "records": 1200000}),
        encoding="utf-8",
    )
    (data_dir / INDEX_METADATA_FILE).write_text(
        json.dumps(
            {
                "siriTripMappings": 1200000,
                "tripIdSourceSha256": trip_id_sha,
            }
        ),
        encoding="utf-8",
    )
    reports = data_dir / "passenger-reports.sqlite3"
    outcomes = data_dir / "journey-outcomes.sqlite3"
    service_alerts = data_dir / "service-alerts.sqlite3"
    reports.write_bytes(b"reports")
    outcomes.write_bytes(b"outcomes")
    service_alerts.write_bytes(b"service-alerts")
    google_credentials = tmp_path / "google-service-account.json"
    google_credentials.write_text("{}", encoding="utf-8")
    devicecheck_key = tmp_path / "AuthKey_DEVICECHECK.p8"
    devicecheck_key.write_text("private-key-placeholder", encoding="utf-8")

    return Settings(
        _env_file=None,
        environment="production",
        api_allowed_origins="https://app.example.test",
        gtfs_data_dir=data_dir,
        osm_data_dir=data_dir,
        mot_siri_url="https://siri.example.test",
        mot_siri_access_key="siri-access-key",
        siri_enabled=True,
        siri_raw_encryption_key=Fernet.generate_key().decode(),
        service_alerts_enabled=True,
        mot_service_alerts_url="https://service-alerts.example.test/feed.pb",
        service_alerts_store_path=service_alerts,
        report_persistence_enabled=True,
        report_actor_hash_key="report-hmac-secret-" * 3,
        report_store_path=reports,
        device_integrity_mode="shadow",
        google_application_credentials=google_credentials,
        apple_app_attest_app_id="TEAM123456.il.derech.transit",
        apple_app_attest_environment="production",
        apple_app_attest_risk_enabled=True,
        apple_app_attest_team_id="TEAM123456",
        apple_app_attest_key_id="KEY12345",
        apple_app_attest_private_key_path=devicecheck_key,
        coordination_monitoring_enabled=True,
        accountability_enabled=True,
        outcome_store_path=outcomes,
        supabase_export_enabled=True,
        supabase_url="https://project.supabase.co",
        supabase_service_role_key="supabase-service-role-key-that-is-distinct",
        alerts_enabled=True,
        alert_actor_hash_key="alert-hmac-secret-" * 3,
        push_token_encryption_key=Fernet.generate_key().decode(),
        google_place_search_enabled=True,
        google_maps_server_api_key="google-server-key-that-is-distinct",
        otp_enabled=True,
        schedule_index_enabled=True,
    )


def _complete_mobile_environment() -> dict[str, str]:
    return {
        "EXPO_PUBLIC_API_URL": "https://api.example.test",
        "GOOGLE_MAPS_ANDROID_API_KEY": "android-key-that-is-long-enough",
        "GOOGLE_MAPS_IOS_API_KEY": "ios-key-that-is-long-enough",
        "EXPO_PUBLIC_GOOGLE_CLOUD_PROJECT_NUMBER": "123456789012",
        "EXPO_PUBLIC_EAS_PROJECT_ID": "123e4567-e89b-42d3-a456-426614174000",
        "EXPO_PUBLIC_APP_ATTEST_ENABLED": "true",
        "APP_ATTEST_ENVIRONMENT": "production",
    }


def _write_evidence(
    tmp_path,
    *,
    verified_at: datetime,
    overrides: dict[str, dict[str, object]] | None = None,
):
    checks = {}
    for code in EVIDENCE_GATES:
        entry = {
            "status": "passed",
            "verifiedAt": verified_at.isoformat(),
            "expiresAt": (NOW + timedelta(days=2)).isoformat(),
            "evidenceRef": f"ops/{code}/run-001",
        }
        if code == "siri_authorized_live":
            entry.update(
                {
                    "expiresAt": (verified_at + timedelta(days=7)).isoformat(),
                    "evidenceRef": "smoke/siri/test-run",
                    "details": {
                        "smokeVersion": PRODUCTION_SMOKE_VERSION,
                        "dataEnvironment": "official",
                        "gtfsSha256": "a" * 64,
                        "tripIdMapSha256": "b" * 64,
                        "siriCheckedAt": verified_at.isoformat(),
                        "probeCount": 4,
                        "liveModeCounts": {"bus": 1, "rail": 1},
                    },
                }
            )
        elif code == "service_alerts_authorized_feed":
            entry.update(
                {
                    "expiresAt": (verified_at + timedelta(days=7)).isoformat(),
                    "evidenceRef": "smoke/service-alerts/test-run",
                    "details": {
                        "smokeVersion": PRODUCTION_SMOKE_VERSION,
                        "dataEnvironment": "official",
                        "checkedAt": verified_at.isoformat(),
                        "feedTimestamp": (verified_at - timedelta(minutes=2)).isoformat(),
                        "payloadHash": "c" * 64,
                        "currentAlerts": 0,
                    },
                }
            )
        elif code == "supabase_migrations_applied":
            entry.update(
                {
                    "expiresAt": (verified_at + timedelta(days=30)).isoformat(),
                    "evidenceRef": "smoke/supabase/test-run",
                    "details": {
                        "smokeVersion": SUPABASE_SMOKE_VERSION,
                        "schemaContractHash": supabase_schema_contract_hash(),
                        "projectRefHash": supabase_project_ref_hash(
                            "https://project.supabase.co"
                        ),
                        "writeReceiptHash": "d" * 64,
                        "tableCount": len(SUPABASE_TABLE_CONTRACT),
                        "writeVerified": True,
                    },
                }
            )
        elif code == "otp_national_graph":
            entry.update(
                {
                    "expiresAt": (verified_at + timedelta(days=7)).isoformat(),
                    "evidenceRef": "smoke/otp/test-run",
                    "details": {
                        "smokeVersion": PRODUCTION_SMOKE_VERSION,
                        "dataEnvironment": "official",
                        "gtfsSha256": "a" * 64,
                        "tripIdMapSha256": "b" * 64,
                        "routeProbeAt": (verified_at + timedelta(days=2)).isoformat(),
                        "routeProbeResults": OTP_ROUTE_PROBE_RESULTS,
                    },
                }
            )
        elif code == "google_key_restrictions":
            entry.update(
                {
                    "expiresAt": (verified_at + timedelta(days=30)).isoformat(),
                    "evidenceRef": "smoke/google-api-keys/test-run",
                    "details": {
                        "smokeVersion": GOOGLE_KEY_SMOKE_VERSION,
                        "verifiedKeyCount": 3,
                        "distinctKeys": True,
                        "applicationId": GOOGLE_KEY_APPLICATION_ID,
                        "projectNumberHash": "a" * 64,
                        "keyResourceHashes": {
                            "android": "b" * 64,
                            "ios": "c" * 64,
                            "server": "d" * 64,
                        },
                        "restrictionHashes": {
                            "android": "e" * 64,
                            "ios": "f" * 64,
                            "server": "1" * 64,
                        },
                        "androidCertificateHash": "2" * 64,
                        "serverIpHash": "3" * 64,
                        "apiTargets": GOOGLE_KEY_API_TARGETS,
                        "restrictionKinds": GOOGLE_KEY_RESTRICTION_KINDS,
                    },
                }
            )
        entry.update((overrides or {}).get(code, {}))
        checks[code] = entry
    path = tmp_path / "evidence.json"
    path.write_text(
        json.dumps({"schemaVersion": 1, "checks": checks}),
        encoding="utf-8",
    )
    return path
