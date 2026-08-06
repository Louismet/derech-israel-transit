from functools import lru_cache
from pathlib import Path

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
    mot_gtfs_url: str = (
        "https://gtfs.mot.gov.il/gtfsfiles/israel-public-transportation.zip"
    )
    gtfs_data_dir: Path = DEFAULT_DATA_DIR
    osm_pbf_url: str = (
        "https://download.geofabrik.de/asia/israel-and-palestine-latest.osm.pbf"
    )
    osm_data_dir: Path = DEFAULT_DATA_DIR
    mot_siri_url: str | None = None
    mot_siri_access_key: str | None = Field(default=None, repr=False)
    otp_graphql_url: str = "http://localhost:8080/otp/gtfs/v1"
    otp_enabled: bool = False
    schedule_index_enabled: bool = False
    raw_retention_days: int = 30

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.api_allowed_origins.split(",") if origin.strip()]

    @property
    def siri_configured(self) -> bool:
        return bool(self.mot_siri_url and self.mot_siri_access_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()
