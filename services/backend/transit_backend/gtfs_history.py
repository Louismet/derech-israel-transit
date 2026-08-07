import sqlite3
import tempfile
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .feed_sync import read_gtfs_history_manifest
from .schedule_index import (
    INDEX_FILE,
    ScheduleIndex,
    build_schedule_index,
    read_schedule_index_metadata,
)
from .sqlite_runtime import sqlite_connection

GTFS_HISTORY_INDEX_FILE = "gtfs-history.sqlite3"
ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")


class GtfsHistoryError(RuntimeError):
    pass


@dataclass(frozen=True)
class GtfsHistoryBuild:
    path: Path
    observations_materialized: int
    stop_call_rows_written: int
    scheduled_calls_written: int
    latest_service_date: date | None


@dataclass(frozen=True)
class HistoricalStopCallMeasurement:
    counts: dict[tuple[str, str, int], int]
    covered_days: int
    total_days: int
    coverage_percent: float
    version_count: int

    @property
    def complete(self) -> bool:
        return self.total_days > 0 and self.covered_days == self.total_days


def completed_service_day_window(
    days: int,
    *,
    now: datetime | None = None,
) -> tuple[datetime, datetime]:
    if days not in range(1, 91):
        raise ValueError("Completed service-day windows must be between 1 and 90 days")
    instant = _aware_utc(now or datetime.now(UTC)).astimezone(ISRAEL_TZ)
    end = datetime.combine(instant.date(), time.min, tzinfo=ISRAEL_TZ)
    return end - timedelta(days=days), end


def materialize_gtfs_history(
    data_dir: str | Path,
    *,
    maximum_observations: int = 365,
    now: datetime | None = None,
) -> GtfsHistoryBuild:
    if maximum_observations not in range(1, 731):
        raise ValueError("GTFS history materialization must be between 1 and 730 observations")
    directory = Path(data_dir)
    manifest = read_gtfs_history_manifest(directory)
    observations = [
        item
        for item in manifest.get("observations") or []
        if isinstance(item, dict)
        and isinstance(item.get("serviceDate"), str)
        and isinstance(item.get("observedAt"), str)
        and isinstance(item.get("sha256"), str)
    ][-maximum_observations:]
    history_path = directory / GTFS_HISTORY_INDEX_FILE
    _initialize_history_database(history_path)
    existing = _materialized_sources(history_path)
    pending = [
        item
        for item in observations
        if existing.get(item["serviceDate"]) != item["sha256"]
    ]
    if not pending:
        latest = max((date.fromisoformat(item["serviceDate"]) for item in observations), default=None)
        return GtfsHistoryBuild(history_path, 0, 0, 0, latest)

    versions = manifest.get("versions") or {}
    current_metadata = read_schedule_index_metadata(directory)
    current_index = directory / INDEX_FILE
    grouped: dict[str, list[dict]] = {}
    for observation in pending:
        grouped.setdefault(observation["sha256"], []).append(observation)

    materialized = 0
    rows_written = 0
    calls_written = 0
    latest_service_date = None
    for sha256, version_observations in grouped.items():
        if current_index.exists() and current_metadata.get("sourceSha256") == sha256:
            index = ScheduleIndex(current_index)
            temporary = None
        else:
            artifact = _version_artifact(directory, versions, sha256)
            temporary = tempfile.TemporaryDirectory(prefix="derech-gtfs-history-")
            result = build_schedule_index(
                artifact,
                temporary.name,
                Path(temporary.name) / "trip-id-map-not-required.zip",
            )
            if result.sourceSha256 != sha256:
                temporary.cleanup()
                raise GtfsHistoryError("Archived GTFS digest does not match its history receipt")
            index = ScheduleIndex(result.path)
        try:
            for observation in sorted(
                version_observations,
                key=lambda item: item["serviceDate"],
            ):
                service_date = date.fromisoformat(observation["serviceDate"])
                start = datetime.combine(service_date, time.min, tzinfo=ISRAEL_TZ)
                counts = index.all_scheduled_stop_call_counts(
                    start,
                    start + timedelta(days=1),
                )
                _replace_materialized_day(
                    history_path,
                    service_date,
                    observed_at=observation["observedAt"],
                    source_sha256=sha256,
                    counts=counts,
                    materialized_at=_aware_utc(now or datetime.now(UTC)),
                )
                materialized += 1
                rows_written += len(counts)
                calls_written += sum(counts.values())
                latest_service_date = max(latest_service_date or service_date, service_date)
        finally:
            if temporary is not None:
                temporary.cleanup()
    return GtfsHistoryBuild(
        history_path,
        materialized,
        rows_written,
        calls_written,
        latest_service_date,
    )


class GtfsHistoryStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def stop_call_counts(
        self,
        start: datetime,
        end: datetime,
        scopes: tuple[tuple[str, str, int], ...],
    ) -> HistoricalStopCallMeasurement:
        requested = tuple(dict.fromkeys(scopes))
        if len(requested) > 100:
            raise GtfsHistoryError("Historical stop-call counts are limited to 100 scopes")
        if any(
            not route_id or not stop_id or direction_id not in (0, 1)
            for route_id, stop_id, direction_id in requested
        ):
            raise GtfsHistoryError("Historical scopes require route, stop, and GTFS direction")
        local_start = _israel_time(start)
        local_end = _israel_time(end)
        if local_start.timetz().replace(tzinfo=None) != time.min or local_end.timetz().replace(
            tzinfo=None
        ) != time.min:
            raise GtfsHistoryError("Historical stop-call windows must use Israel midnights")
        total_days = (local_end.date() - local_start.date()).days
        if total_days not in range(1, 91):
            raise GtfsHistoryError("Historical stop-call windows must be between 1 and 90 days")
        empty = {scope: 0 for scope in requested}
        if not self.path.exists():
            return HistoricalStopCallMeasurement(empty, 0, total_days, 0, 0)

        try:
            with self._connect() as connection:
                observation_rows = connection.execute(
                    """
                    SELECT service_date, source_sha256 FROM observations
                    WHERE service_date >= ? AND service_date < ?
                    ORDER BY service_date
                    """,
                    (local_start.date().isoformat(), local_end.date().isoformat()),
                ).fetchall()
                counts = dict(empty)
                if requested:
                    route_ids = tuple(sorted({scope[0] for scope in requested}))
                    stop_ids = tuple(sorted({scope[1] for scope in requested}))
                    direction_ids = tuple(sorted({scope[2] for scope in requested}))
                    rows = connection.execute(
                        f"""
                        SELECT route_id, stop_id, direction_id, SUM(call_count)
                        FROM stop_call_counts
                        WHERE service_date >= ? AND service_date < ?
                          AND route_id IN ({','.join('?' for _ in route_ids)})
                          AND stop_id IN ({','.join('?' for _ in stop_ids)})
                          AND direction_id IN ({','.join('?' for _ in direction_ids)})
                        GROUP BY route_id, stop_id, direction_id
                        """,
                        (
                            local_start.date().isoformat(),
                            local_end.date().isoformat(),
                            *route_ids,
                            *stop_ids,
                            *direction_ids,
                        ),
                    ).fetchall()
                    requested_set = set(requested)
                    for row in rows:
                        scope = (row[0], row[1], row[2])
                        if scope in requested_set:
                            counts[scope] = row[3]
        except sqlite3.Error as error:
            raise GtfsHistoryError("Historical GTFS index is unavailable") from error
        covered_days = len(observation_rows)
        return HistoricalStopCallMeasurement(
            counts=counts,
            covered_days=covered_days,
            total_days=total_days,
            coverage_percent=round(100 * covered_days / total_days, 1),
            version_count=len({row[1] for row in observation_rows}),
        )

    def _connect(self):
        return sqlite_connection(
            f"file:{self.path}?mode=ro",
            uri=True,
            row_factory=sqlite3.Row,
        )


def _initialize_history_database(path: Path) -> None:
    with sqlite_connection(path) as connection:
        connection.executescript(
            """
            PRAGMA journal_mode=WAL;
            PRAGMA synchronous=NORMAL;
            CREATE TABLE IF NOT EXISTS observations(
              service_date TEXT PRIMARY KEY,
              observed_at TEXT NOT NULL,
              source_sha256 TEXT NOT NULL,
              materialized_at TEXT NOT NULL,
              scope_count INTEGER NOT NULL,
              scheduled_call_count INTEGER NOT NULL
            ) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS stop_call_counts(
              service_date TEXT NOT NULL,
              route_id TEXT NOT NULL,
              stop_id TEXT NOT NULL,
              direction_id INTEGER NOT NULL CHECK(direction_id IN (0,1)),
              call_count INTEGER NOT NULL CHECK(call_count > 0),
              PRIMARY KEY(service_date, route_id, stop_id, direction_id)
            ) WITHOUT ROWID;
            CREATE INDEX IF NOT EXISTS stop_call_counts_lookup_idx
              ON stop_call_counts(route_id, stop_id, direction_id, service_date);
            """
        )


def _materialized_sources(path: Path) -> dict[str, str]:
    with sqlite_connection(path, row_factory=sqlite3.Row) as connection:
        rows = connection.execute(
            "SELECT service_date, source_sha256 FROM observations"
        ).fetchall()
    return {row[0]: row[1] for row in rows}


def _replace_materialized_day(
    path: Path,
    service_date: date,
    *,
    observed_at: str,
    source_sha256: str,
    counts: dict[tuple[str, str, int], int],
    materialized_at: datetime,
) -> None:
    day = service_date.isoformat()
    with sqlite_connection(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("DELETE FROM stop_call_counts WHERE service_date = ?", (day,))
        connection.executemany(
            """
            INSERT INTO stop_call_counts(
              service_date, route_id, stop_id, direction_id, call_count
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                (day, route_id, stop_id, direction_id, count)
                for (route_id, stop_id, direction_id), count in counts.items()
                if count > 0
            ),
        )
        connection.execute(
            """
            INSERT INTO observations(
              service_date, observed_at, source_sha256, materialized_at,
              scope_count, scheduled_call_count
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(service_date) DO UPDATE SET
              observed_at = excluded.observed_at,
              source_sha256 = excluded.source_sha256,
              materialized_at = excluded.materialized_at,
              scope_count = excluded.scope_count,
              scheduled_call_count = excluded.scheduled_call_count
            """,
            (
                day,
                observed_at,
                source_sha256,
                _aware_utc(materialized_at).isoformat(),
                len(counts),
                sum(counts.values()),
            ),
        )


def _version_artifact(directory: Path, versions: object, sha256: str) -> Path:
    if not isinstance(versions, dict) or not isinstance(versions.get(sha256), dict):
        raise GtfsHistoryError(f"GTFS history is missing version {sha256}")
    relative = versions[sha256].get("artifact")
    if not isinstance(relative, str) or not relative:
        raise GtfsHistoryError(f"GTFS history version {sha256} has no artifact")
    root = directory.resolve()
    artifact = (directory / relative).resolve()
    if not artifact.is_relative_to(root) or not artifact.is_file():
        raise GtfsHistoryError(f"GTFS history artifact is unavailable for {sha256}")
    return artifact


def _israel_time(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=ISRAEL_TZ)
    return value.astimezone(ISRAEL_TZ)


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
