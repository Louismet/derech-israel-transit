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
