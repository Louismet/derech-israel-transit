import asyncio
import json
import logging
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from .config import Settings, get_settings
from .feed_sync import sync_gtfs, sync_trip_id_map
from .gtfs_history import materialize_gtfs_history
from .schedule_index import (
    INDEX_FILE,
    build_schedule_index,
    read_schedule_index_metadata,
)

LOGGER = logging.getLogger("derech.gtfs-sync")


@dataclass(frozen=True)
class GtfsSyncWorkerRun:
    gtfs_sha256: str
    trip_id_sha256: str
    gtfs_changed: bool
    trip_id_changed: bool
    schedule_index_rebuilt: bool
    history_observations_materialized: int
    history_latest_service_date: str | None


async def run_gtfs_sync(
    settings: Settings,
    *,
    now: datetime | None = None,
) -> GtfsSyncWorkerRun:
    instant = _aware_utc(now or datetime.now(UTC))
    gtfs = await sync_gtfs(
        settings.mot_gtfs_url,
        settings.gtfs_data_dir,
        observed_at=instant,
    )
    trip_ids = await sync_trip_id_map(
        settings.mot_trip_id_url,
        settings.gtfs_data_dir,
    )
    metadata = read_schedule_index_metadata(settings.gtfs_data_dir)
    index_path = settings.gtfs_data_dir / INDEX_FILE
    rebuild = (
        not index_path.exists()
        or metadata.get("sourceSha256") != gtfs.sha256
        or metadata.get("tripIdSourceSha256") != trip_ids.sha256
    )
    if rebuild:
        build_schedule_index(
            gtfs.path,
            settings.gtfs_data_dir,
            trip_ids.path,
        )
    history = materialize_gtfs_history(
        settings.gtfs_data_dir,
        maximum_observations=settings.gtfs_history_maximum_observations,
        now=instant,
    )
    return GtfsSyncWorkerRun(
        gtfs_sha256=gtfs.sha256,
        trip_id_sha256=trip_ids.sha256,
        gtfs_changed=gtfs.changed,
        trip_id_changed=trip_ids.changed,
        schedule_index_rebuilt=rebuild,
        history_observations_materialized=history.observations_materialized,
        history_latest_service_date=(
            history.latest_service_date.isoformat()
            if history.latest_service_date is not None
            else None
        ),
    )


def main() -> None:  # pragma: no cover - long-running operations entry point
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = get_settings()
    if not settings.gtfs_sync_enabled:
        raise SystemExit("GTFS_SYNC_ENABLED=true is required")
    while True:
        try:
            result = asyncio.run(run_gtfs_sync(settings))
            LOGGER.info("gtfs_sync %s", json.dumps(asdict(result), ensure_ascii=False))
        except Exception:
            LOGGER.exception("gtfs_sync_failed")
        time.sleep(settings.gtfs_sync_interval_seconds)


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


if __name__ == "__main__":  # pragma: no cover
    main()
