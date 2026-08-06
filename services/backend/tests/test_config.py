from cryptography.fernet import Fernet

from transit_backend.config import Settings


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
