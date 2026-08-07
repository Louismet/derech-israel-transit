from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "data"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "development"
    api_allowed_origins: str = "http://localhost:8081,http://localhost:19006"
    database_url: str | None = None
    supabase_url: str | None = None
    supabase_service_role_key: str | None = Field(default=None, repr=False)
    supabase_export_enabled: bool = False
    supabase_export_interval_seconds: int = Field(default=900, ge=60, le=3600)
    supabase_export_batch_size: int = Field(default=1000, ge=1, le=5000)
    supabase_export_maximum_rows: int = Field(default=20_000, ge=1, le=100_000)
    supabase_issue_period_days: int = Field(default=28, ge=7, le=90)
    mot_gtfs_url: str = (
        "https://gtfs.mot.gov.il/gtfsfiles/israel-public-transportation.zip"
    )
    mot_trip_id_url: str = "https://gtfs.mot.gov.il/gtfsfiles/TripIdToDate.zip"
    gtfs_data_dir: Path = DEFAULT_DATA_DIR
    gtfs_sync_enabled: bool = False
    gtfs_sync_interval_seconds: int = Field(default=21_600, ge=3600, le=86_400)
    gtfs_history_maximum_observations: int = Field(default=365, ge=90, le=730)
    osm_pbf_url: str = (
        "https://download.geofabrik.de/asia/israel-and-palestine-latest.osm.pbf"
    )
    osm_data_dir: Path = DEFAULT_DATA_DIR
    mot_siri_url: str | None = None
    mot_siri_access_key: str | None = Field(default=None, repr=False)
    siri_enabled: bool = False
    siri_timeout_seconds: float = Field(default=20, gt=0, le=60)
    siri_cache_seconds: float = Field(default=20, ge=5, le=60)
    siri_max_source_age_seconds: float = Field(default=90, ge=30, le=300)
    siri_raw_encryption_key: str | None = Field(default=None, repr=False)
    siri_audit_path: Path = DEFAULT_DATA_DIR / "siri-audit.sqlite3"
    mot_service_alerts_url: str | None = Field(default=None, repr=False)
    service_alerts_enabled: bool = False
    service_alerts_timeout_seconds: float = Field(default=20, gt=0, le=60)
    service_alerts_minimum_request_interval_seconds: int = Field(
        default=300, ge=300, le=3600
    )
    service_alerts_maximum_source_age_seconds: int = Field(
        default=600, ge=300, le=1800
    )
    service_alerts_store_path: Path = DEFAULT_DATA_DIR / "service-alerts.sqlite3"
    service_alerts_retention_days: int = Field(default=180, ge=30, le=730)
    report_persistence_enabled: bool = False
    report_actor_hash_key: str | None = Field(default=None, repr=False)
    report_store_path: Path = DEFAULT_DATA_DIR / "passenger-reports.sqlite3"
    report_maximum_attempts: int = Field(default=12, ge=3, le=100)
    report_reputation_retention_days: int = Field(default=365, ge=30, le=730)
    device_integrity_mode: Literal["disabled", "shadow", "enforced"] = "disabled"
    device_integrity_store_path: Path = DEFAULT_DATA_DIR / "device-integrity.sqlite3"
    device_integrity_challenge_ttl_seconds: int = Field(default=120, ge=30, le=300)
    google_application_credentials: Path | None = Field(default=None, repr=False)
    google_play_package_name: str = "il.derech.transit"
    google_play_integrity_timeout_seconds: float = Field(default=12, gt=0, le=30)
    google_play_integrity_maximum_token_age_seconds: int = Field(
        default=120, ge=30, le=300
    )
    google_play_require_licensed: bool = True
    apple_app_attest_app_id: str | None = None
    apple_app_attest_environment: Literal["development", "production"] = "development"
    apple_app_attest_root_certificate_path: Path = (
        Path(__file__).resolve().parent
        / "certificates"
        / "apple-app-attestation-root.pem"
    )
    apple_app_attest_receipt_root_certificate_path: Path = (
        Path(__file__).resolve().parent
        / "certificates"
        / "apple-root-ca-g3.pem"
    )
    apple_app_attest_risk_enabled: bool = False
    apple_app_attest_team_id: str | None = None
    apple_app_attest_key_id: str | None = None
    apple_app_attest_private_key_path: Path | None = Field(default=None, repr=False)
    apple_app_attest_risk_timeout_seconds: float = Field(default=15, gt=0, le=60)
    apple_app_attest_risk_interval_seconds: int = Field(default=300, ge=60, le=3600)
    apple_app_attest_risk_batch_size: int = Field(default=50, ge=1, le=500)
    apple_app_attest_risk_lease_seconds: int = Field(default=300, ge=60, le=3600)
    coordination_monitoring_enabled: bool = False
    coordination_monitoring_path: Path = DEFAULT_DATA_DIR / "coordination-monitoring.sqlite3"
    coordination_monitoring_interval_seconds: int = Field(default=900, ge=300, le=3600)
    coordination_monitoring_revisit_hours: int = Field(default=24, ge=1, le=168)
    coordination_monitoring_minimum_baseline_samples: int = Field(default=8, ge=4, le=26)
    coordination_monitoring_retention_days: int = Field(default=180, ge=30, le=730)
    coordination_fingerprint_retention_days: int = Field(default=30, ge=1, le=90)
    accountability_enabled: bool = False
    outcome_store_path: Path = DEFAULT_DATA_DIR / "journey-outcomes.sqlite3"
    accountability_worker_interval_seconds: int = Field(default=900, ge=60, le=3600)
    accountability_revisit_hours: int = Field(default=6, ge=2, le=24)
    prediction_audit_path: Path = DEFAULT_DATA_DIR / "prediction-audit.sqlite3"
    prediction_forecast_enabled: bool = False
    prediction_forecast_interval_seconds: int = Field(default=10_800, ge=900, le=21_600)
    prediction_forecast_horizon_hours: int = Field(default=24, ge=1, le=24)
    prediction_history_days: int = Field(default=180, ge=56, le=730)
    prediction_forecast_maximum_occurrences: int = Field(
        default=250_000, ge=1_000, le=500_000
    )
    prediction_activation_enabled: bool = False
    prediction_maximum_forecast_age_hours: int = Field(default=6, ge=1, le=24)
    prediction_activation_review_interval_seconds: int = Field(
        default=3600, ge=300, le=86_400
    )
    alerts_enabled: bool = False
    alert_store_path: Path = DEFAULT_DATA_DIR / "journey-alerts.sqlite3"
    alert_actor_hash_key: str | None = Field(default=None, repr=False)
    push_token_encryption_key: str | None = Field(default=None, repr=False)
    expo_access_token: str | None = Field(default=None, repr=False)
    alert_worker_interval_seconds: int = Field(default=15, ge=5, le=60)
    alert_maximum_active_per_device: int = Field(default=20, ge=1, le=100)
    alert_record_retention_days: int = Field(default=7, ge=1, le=30)
    google_place_search_enabled: bool = False
    google_maps_server_api_key: str | None = Field(default=None, repr=False)
    google_place_search_cache_path: Path = DEFAULT_DATA_DIR / "google-place-search.sqlite3"
    google_place_search_timeout_seconds: float = Field(default=12, gt=0, le=30)
    google_place_search_cache_days: int = Field(default=30, ge=1, le=30)
    google_place_search_maximum_per_minute: int = Field(default=12, ge=1, le=60)
    otp_graphql_url: str = "http://localhost:8080/otp/gtfs/v1"
    otp_enabled: bool = False
    schedule_index_enabled: bool = False
    raw_retention_days: int = Field(default=30, ge=0, le=365)

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.api_allowed_origins.split(",") if origin.strip()]

    @property
    def siri_configured(self) -> bool:
        return bool(self.mot_siri_url and self.mot_siri_access_key)

    @property
    def service_alerts_configured(self) -> bool:
        if not self.service_alerts_enabled or not self.mot_service_alerts_url:
            return False
        parsed = urlparse(self.mot_service_alerts_url)
        return bool(
            parsed.scheme == "https"
            and parsed.netloc
            and not parsed.username
            and not parsed.password
            and not parsed.query
            and not parsed.fragment
        )

    @property
    def reports_configured(self) -> bool:
        return bool(
            self.report_persistence_enabled
            and self.report_actor_hash_key
            and len(self.report_actor_hash_key) >= 32
            and self.schedule_index_enabled
        )

    @property
    def google_play_integrity_configured(self) -> bool:
        return bool(
            self.google_application_credentials
            and self.google_application_credentials.is_file()
            and self.google_play_package_name.strip()
        )

    @property
    def apple_app_attest_configured(self) -> bool:
        return bool(
            self.apple_app_attest_app_id
            and "." in self.apple_app_attest_app_id
            and self.apple_app_attest_root_certificate_path.is_file()
            and self.apple_app_attest_receipt_root_certificate_path.is_file()
        )

    @property
    def device_integrity_configured(self) -> bool:
        return bool(
            self.device_integrity_mode != "disabled"
            and (
                self.google_play_integrity_configured
                or self.apple_app_attest_configured
            )
        )

    @property
    def apple_app_attest_risk_configured(self) -> bool:
        return bool(
            self.apple_app_attest_risk_enabled
            and self.apple_app_attest_configured
            and self.report_actor_hash_key
            and len(self.report_actor_hash_key) >= 32
            and self.apple_app_attest_team_id
            and 6 <= len(self.apple_app_attest_team_id.strip()) <= 64
            and self.apple_app_attest_team_id.strip().isascii()
            and self.apple_app_attest_team_id.strip().isalnum()
            and self.apple_app_attest_key_id
            and 6 <= len(self.apple_app_attest_key_id.strip()) <= 64
            and self.apple_app_attest_key_id.strip().isascii()
            and self.apple_app_attest_key_id.strip().isalnum()
            and self.apple_app_attest_private_key_path
            and self.apple_app_attest_private_key_path.is_file()
        )

    @property
    def coordination_monitoring_configured(self) -> bool:
        return bool(
            self.coordination_monitoring_enabled
            and self.report_store_path.is_file()
            and self.report_actor_hash_key
            and len(self.report_actor_hash_key) >= 32
            and self.coordination_fingerprint_retention_days
            <= self.coordination_monitoring_retention_days
        )

    @property
    def supabase_export_configured(self) -> bool:
        return bool(
            self.supabase_export_enabled
            and self.supabase_url
            and self.supabase_url.startswith("https://")
            and self.supabase_service_role_key
            and len(self.supabase_service_role_key) >= 20
        )

    @property
    def alerts_configured(self) -> bool:
        return bool(
            self.alerts_enabled
            and self.schedule_index_enabled
            and self.alert_actor_hash_key
            and len(self.alert_actor_hash_key) >= 32
            and self.push_token_encryption_key
            and len(self.push_token_encryption_key) == 44
        )

    @property
    def prediction_activation_configured(self) -> bool:
        return bool(
            self.prediction_activation_enabled
            and self.accountability_enabled
            and self.prediction_audit_path.exists()
            and self.outcome_store_path.exists()
        )

    @property
    def prediction_forecast_configured(self) -> bool:
        return bool(
            self.prediction_forecast_enabled
            and self.accountability_enabled
            and self.schedule_index_enabled
            and self.outcome_store_path.exists()
        )

    @property
    def google_place_search_configured(self) -> bool:
        return bool(
            self.google_place_search_enabled
            and self.google_maps_server_api_key
            and len(self.google_maps_server_api_key) >= 20
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
