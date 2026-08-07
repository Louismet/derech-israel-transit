from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from transit_backend.config import Settings


def test_allowed_origins_are_trimmed_and_empty_values_are_removed() -> None:
    configured = Settings(
        _env_file=None,
        api_allowed_origins=" https://one.example, ,https://two.example ",
    )
    assert configured.allowed_origins == ["https://one.example", "https://two.example"]


def test_supabase_export_requires_an_https_project_and_service_role() -> None:
    configured = Settings(
        _env_file=None,
        supabase_export_enabled=True,
        supabase_url="https://project.supabase.co",
        supabase_service_role_key="service-role-secret-value",
    )
    assert configured.supabase_export_configured is True

    disabled = Settings(
        _env_file=None,
        supabase_export_enabled=False,
        supabase_url="https://project.supabase.co",
        supabase_service_role_key="service-role-secret-value",
    )
    assert disabled.supabase_export_configured is False


def test_alerts_require_schedule_and_encryption_secrets() -> None:
    configured = Settings(
        _env_file=None,
        alerts_enabled=True,
        schedule_index_enabled=True,
        alert_actor_hash_key="alert-actor-secret-" * 3,
        push_token_encryption_key=Fernet.generate_key().decode(),
    )
    assert configured.alerts_configured is True
    assert configured.model_dump()["expo_access_token"] is None

    configured.schedule_index_enabled = False
    assert configured.alerts_configured is False


def test_google_place_search_requires_an_explicit_server_key() -> None:
    configured = Settings(
        _env_file=None,
        google_place_search_enabled=True,
        google_maps_server_api_key="restricted-google-places-server-key",
    )
    assert configured.google_place_search_configured is True

    configured.google_maps_server_api_key = None
    assert configured.google_place_search_configured is False


def test_service_alerts_require_a_credential_free_https_endpoint() -> None:
    configured = Settings(
        _env_file=None,
        service_alerts_enabled=True,
        mot_service_alerts_url="https://alerts.example.test/feed.pb",
    )
    assert configured.service_alerts_configured is True

    for endpoint in (
        "http://alerts.example.test/feed.pb",
        "https://user:secret@alerts.example.test/feed.pb",
        "https://alerts.example.test/feed.pb?token=secret",
        "https://alerts.example.test/feed.pb#secret",
        "https://",
    ):
        configured.mot_service_alerts_url = endpoint
        assert configured.service_alerts_configured is False


def test_prediction_activation_requires_explicit_enablement_and_both_stores(tmp_path) -> None:
    audit = tmp_path / "prediction.sqlite3"
    outcomes = tmp_path / "outcomes.sqlite3"
    audit.touch()
    outcomes.touch()
    configured = Settings(
        _env_file=None,
        prediction_activation_enabled=True,
        accountability_enabled=True,
        prediction_audit_path=audit,
        outcome_store_path=outcomes,
    )

    assert configured.prediction_activation_configured is True
    configured.accountability_enabled = False
    assert configured.prediction_activation_configured is False


def test_recurring_forecast_requires_explicit_enablement_history_and_schedule(tmp_path) -> None:
    outcomes = tmp_path / "outcomes.sqlite3"
    outcomes.touch()
    configured = Settings(
        _env_file=None,
        prediction_forecast_enabled=True,
        accountability_enabled=True,
        schedule_index_enabled=True,
        outcome_store_path=outcomes,
    )

    assert configured.prediction_forecast_configured is True
    configured.schedule_index_enabled = False
    assert configured.prediction_forecast_configured is False


def test_app_attest_risk_requires_complete_backend_only_credentials(tmp_path) -> None:
    private_key_path = tmp_path / "AuthKey_TEST123.p8"
    private_key_path.write_bytes(
        ec.generate_private_key(ec.SECP256R1()).private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    configured = Settings(
        _env_file=None,
        apple_app_attest_risk_enabled=True,
        apple_app_attest_app_id="TEAM123456.il.derech.transit",
        apple_app_attest_team_id="TEAM123456",
        apple_app_attest_key_id="KEY123",
        apple_app_attest_private_key_path=private_key_path,
        report_actor_hash_key="report-actor-secret-" * 3,
    )

    assert configured.apple_app_attest_risk_configured is True

    configured.apple_app_attest_team_id = "מזההלאתקין"
    assert configured.apple_app_attest_risk_configured is False
    configured.apple_app_attest_team_id = "TEAM123456"
    private_key_path.unlink()
    assert configured.apple_app_attest_risk_configured is False


def test_coordination_monitoring_requires_existing_reports_and_private_key(tmp_path) -> None:
    reports = tmp_path / "reports.sqlite3"
    reports.touch()
    configured = Settings(
        _env_file=None,
        coordination_monitoring_enabled=True,
        report_store_path=reports,
        report_actor_hash_key="report-actor-secret-" * 3,
    )

    assert configured.coordination_monitoring_configured is True

    configured.report_actor_hash_key = None
    assert configured.coordination_monitoring_configured is False
    configured.report_actor_hash_key = "report-actor-secret-" * 3
    reports.unlink()
    assert configured.coordination_monitoring_configured is False
