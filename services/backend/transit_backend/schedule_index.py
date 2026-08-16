import argparse
import csv
import hashlib
import io
import json
import math
import os
import re
import sqlite3
import zipfile
from collections.abc import Iterable, Iterator
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .config import get_settings
from .feed_sync import CURRENT_ARCHIVE, TRIP_ID_ARCHIVE, TRIP_ID_FILENAME
from .sqlite_runtime import sqlite_connection

INDEX_FILE = "schedule-index.sqlite3"
INDEX_METADATA_FILE = "schedule-index.json"
ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")
POINT_PREFIX = "gtfs-stop-"
JOURNEY_POINT_MATCH_TOLERANCE_SECONDS = 300
REQUIRED_FILES = {
    "agency.txt",
    "routes.txt",
    "stops.txt",
    "trips.txt",
    "stop_times.txt",
    "calendar.txt",
}
WEEKDAY_COLUMNS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


class ScheduleIndexError(RuntimeError):
    pass


@dataclass(frozen=True)
class ScheduleIndexBuild:
    path: Path
    sourceSha256: str
    outputSha256: str
    builtAt: str
    routes: int
    stops: int
    trips: int
    stopTimes: int
    siriTripMappings: int = 0
    tripIdSourceSha256: str | None = None


@dataclass(frozen=True)
class JourneyPointContext:
    journey_point_id: str
    trip_id: str
    service_date: date
    stop_sequence: int
    stop_id: str
    stop_code: str | None
    latitude: float
    longitude: float
    scheduled_at: datetime
    stop_name: str | None = None
    route_id: str | None = None
    route_label: str | None = None
    operator_id: str | None = None
    operator_name: str | None = None
    mode: str | None = None
    headsign: str | None = None
    stop_description: str | None = None
    location_type: int = 0
    direction_id: int = 0
    route_type: int | None = None
    trip_start_seconds: int | None = None


@dataclass(frozen=True)
class ScheduledJourneyOccurrence:
    journey_key: str
    trip_id: str
    service_date: date
    route_id: str
    route_label: str
    operator_id: str
    operator_name: str
    mode: str
    direction_id: int
    headsign: str | None
    first_stop_id: str
    first_monitoring_ref: str
    scheduled_at: datetime


def build_schedule_index(
    source: str | Path,
    output_dir: str | Path,
    trip_id_source: str | Path | None = None,
) -> ScheduleIndexBuild:
    source_path = Path(source)
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    trip_id_path = Path(trip_id_source) if trip_id_source else directory / TRIP_ID_ARCHIVE
    output_path = directory / INDEX_FILE
    partial_path = directory / f"{INDEX_FILE}.part"
    partial_path.unlink(missing_ok=True)
    connection: sqlite3.Connection | None = None
    try:
        with zipfile.ZipFile(source_path) as archive:
            missing = REQUIRED_FILES - set(archive.namelist())
            if missing:
                raise ScheduleIndexError(f"GTFS archive is missing: {', '.join(sorted(missing))}")
            connection = sqlite3.connect(partial_path)
            _prepare_database(connection)
            counts = _import_archive(connection, archive)
            source_sha = _sha256(source_path)
            trip_id_sha: str | None = None
            trip_id_count = 0
            if trip_id_path.exists():
                with zipfile.ZipFile(trip_id_path) as trip_id_archive:
                    trip_id_count = _import_trip_id_archive(connection, trip_id_archive)
                trip_id_sha = _sha256(trip_id_path)
            built_at = datetime.now(UTC).isoformat()
            metadata = [("source_sha256", source_sha), ("built_at", built_at)]
            if trip_id_sha:
                metadata.append(("trip_id_source_sha256", trip_id_sha))
            connection.executemany("INSERT INTO metadata(key, value) VALUES (?, ?)", metadata)
            connection.commit()
            connection.execute("PRAGMA optimize")
            connection.close()
            connection = None
        output_sha = _sha256(partial_path)
        os.replace(partial_path, output_path)
        result = ScheduleIndexBuild(
            path=output_path,
            sourceSha256=source_sha,
            outputSha256=output_sha,
            builtAt=built_at,
            routes=counts["routes"],
            stops=counts["stops"],
            trips=counts["trips"],
            stopTimes=counts["stop_times"],
            siriTripMappings=trip_id_count,
            tripIdSourceSha256=trip_id_sha,
        )
        _write_json(directory / INDEX_METADATA_FILE, asdict(result))
        return result
    finally:
        if connection is not None:
            connection.close()
        partial_path.unlink(missing_ok=True)


def _prepare_database(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        PRAGMA journal_mode=OFF;
        PRAGMA synchronous=OFF;
        PRAGMA temp_store=MEMORY;
        PRAGMA cache_size=-262144;
        CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE agencies(
          agency_id TEXT PRIMARY KEY, name TEXT NOT NULL
        ) WITHOUT ROWID;
        CREATE TABLE routes(
          route_id TEXT PRIMARY KEY, agency_id TEXT, short_name TEXT,
          long_name TEXT, route_type INTEGER NOT NULL, color TEXT
        ) WITHOUT ROWID;
        CREATE TABLE stops(
          stop_id TEXT PRIMARY KEY, stop_code TEXT, name TEXT NOT NULL, description TEXT,
          latitude REAL NOT NULL, longitude REAL NOT NULL, location_type INTEGER,
          parent_station TEXT, zone_id TEXT
        ) WITHOUT ROWID;
        CREATE TABLE services(
          service_id TEXT PRIMARY KEY, monday INTEGER, tuesday INTEGER, wednesday INTEGER,
          thursday INTEGER, friday INTEGER, saturday INTEGER, sunday INTEGER,
          start_date INTEGER NOT NULL, end_date INTEGER NOT NULL
        ) WITHOUT ROWID;
        CREATE TABLE service_exceptions(
          service_id TEXT NOT NULL, service_date INTEGER NOT NULL, exception_type INTEGER NOT NULL,
          PRIMARY KEY(service_id, service_date)
        ) WITHOUT ROWID;
        CREATE TABLE trips(
          trip_id TEXT PRIMARY KEY, route_id TEXT NOT NULL, service_id TEXT NOT NULL,
          headsign TEXT, direction_id INTEGER, wheelchair_accessible INTEGER
        ) WITHOUT ROWID;
        CREATE TABLE stop_times(
          trip_id TEXT NOT NULL, stop_id TEXT NOT NULL, stop_sequence INTEGER NOT NULL,
          arrival_seconds INTEGER NOT NULL, departure_seconds INTEGER NOT NULL,
          pickup_type INTEGER, drop_off_type INTEGER,
          PRIMARY KEY(trip_id, stop_sequence)
        ) WITHOUT ROWID;
        CREATE TABLE stop_modes(
          stop_id TEXT NOT NULL, mode TEXT NOT NULL, PRIMARY KEY(stop_id, mode)
        ) WITHOUT ROWID;
        CREATE TABLE siri_trip_mappings(
          route_id TEXT NOT NULL, direction INTEGER NOT NULL,
          from_date INTEGER NOT NULL, to_date INTEGER NOT NULL,
          day_in_week INTEGER NOT NULL, departure_seconds INTEGER NOT NULL,
          siri_trip_id TEXT NOT NULL,
          PRIMARY KEY(
            route_id, direction, from_date, to_date, day_in_week,
            departure_seconds, siri_trip_id
          )
        ) WITHOUT ROWID;
        """
    )


def _import_archive(connection: sqlite3.Connection, archive: zipfile.ZipFile) -> dict[str, int]:
    agencies = list(_rows(archive, "agency.txt"))
    connection.executemany(
        "INSERT INTO agencies VALUES (?, ?)",
        ((row["agency_id"], row["agency_name"]) for row in agencies),
    )

    route_modes: dict[str, str] = {}
    route_rows = []
    for row in _rows(archive, "routes.txt"):
        route_type = int(row["route_type"])
        route_modes[row["route_id"]] = _mode_for_route_type(route_type)
        route_rows.append(
            (
                row["route_id"],
                row.get("agency_id"),
                row.get("route_short_name"),
                row.get("route_long_name"),
                route_type,
                row.get("route_color"),
            )
        )
    connection.executemany("INSERT INTO routes VALUES (?, ?, ?, ?, ?, ?)", route_rows)

    stop_count = _insert_batches(
        connection,
        "INSERT INTO stops VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            (
                row["stop_id"],
                row.get("stop_code"),
                row["stop_name"],
                row.get("stop_desc"),
                float(row["stop_lat"]),
                float(row["stop_lon"]),
                int(row.get("location_type") or 0),
                row.get("parent_station"),
                row.get("zone_id"),
            )
            for row in _rows(archive, "stops.txt")
        ),
    )
    connection.executemany(
        "INSERT INTO services VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            (
                row["service_id"],
                int(row["monday"]),
                int(row["tuesday"]),
                int(row["wednesday"]),
                int(row["thursday"]),
                int(row["friday"]),
                int(row["saturday"]),
                int(row["sunday"]),
                int(row["start_date"]),
                int(row["end_date"]),
            )
            for row in _rows(archive, "calendar.txt")
        ),
    )
    if "calendar_dates.txt" in archive.namelist():
        connection.executemany(
            "INSERT INTO service_exceptions VALUES (?, ?, ?)",
            (
                (row["service_id"], int(row["date"]), int(row["exception_type"]))
                for row in _rows(archive, "calendar_dates.txt")
            ),
        )

    trip_modes: dict[str, str] = {}
    trip_rows = []
    for row in _rows(archive, "trips.txt"):
        trip_modes[row["trip_id"]] = route_modes[row["route_id"]]
        trip_rows.append(
            (
                row["trip_id"],
                row["route_id"],
                row["service_id"],
                row.get("trip_headsign"),
                int(row.get("direction_id") or 0),
                int(row.get("wheelchair_accessible") or 0),
            )
        )
    connection.executemany("INSERT INTO trips VALUES (?, ?, ?, ?, ?, ?)", trip_rows)

    stop_modes: dict[str, set[str]] = {}

    def stop_time_values() -> Iterator[tuple[Any, ...]]:
        for row in _rows(archive, "stop_times.txt"):
            stop_modes.setdefault(row["stop_id"], set()).add(trip_modes[row["trip_id"]])
            yield (
                row["trip_id"],
                row["stop_id"],
                int(row["stop_sequence"]),
                _parse_gtfs_time(row["arrival_time"]),
                _parse_gtfs_time(row["departure_time"]),
                int(row.get("pickup_type") or 0),
                int(row.get("drop_off_type") or 0),
            )

    stop_time_count = _insert_batches(
        connection,
        "INSERT INTO stop_times VALUES (?, ?, ?, ?, ?, ?, ?)",
        stop_time_values(),
    )
    connection.executemany(
        "INSERT INTO stop_modes VALUES (?, ?)",
        ((stop_id, mode) for stop_id, modes in stop_modes.items() for mode in sorted(modes)),
    )
    connection.executescript(
        """
        CREATE TABLE trip_starts(
          trip_id TEXT PRIMARY KEY,
          stop_id TEXT NOT NULL,
          stop_sequence INTEGER NOT NULL,
          departure_seconds INTEGER NOT NULL
        ) WITHOUT ROWID;
        INSERT INTO trip_starts(trip_id, stop_id, stop_sequence, departure_seconds)
        SELECT st.trip_id, st.stop_id, st.stop_sequence, st.departure_seconds
        FROM stop_times st
        JOIN (
          SELECT trip_id, MIN(stop_sequence) AS first_sequence
          FROM stop_times GROUP BY trip_id
        ) first
          ON first.trip_id = st.trip_id AND first.first_sequence = st.stop_sequence;
        CREATE INDEX stops_coordinates_idx ON stops(latitude, longitude);
        CREATE INDEX stop_times_departure_idx ON stop_times(stop_id, departure_seconds);
        CREATE INDEX trips_service_idx ON trips(service_id, route_id);
        CREATE INDEX trip_starts_departure_idx ON trip_starts(departure_seconds);
        """
    )
    return {
        "routes": len(route_rows),
        "stops": stop_count,
        "trips": len(trip_rows),
        "stop_times": stop_time_count,
    }


def _import_trip_id_archive(
    connection: sqlite3.Connection,
    archive: zipfile.ZipFile,
) -> int:
    member = next(
        (name for name in archive.namelist() if Path(name).name == TRIP_ID_FILENAME),
        None,
    )
    if member is None:
        raise ScheduleIndexError(f"Trip ID archive is missing {TRIP_ID_FILENAME}")

    def values() -> Iterator[tuple[Any, ...]]:
        for row in _rows(archive, member):
            try:
                route_id = row["LineDetailRecordId"].strip()
                direction = int(row["Direction"])
                from_date = _parse_trip_id_date(row["FromDate"])
                to_date = _parse_trip_id_date(row["ToDate"])
                day_in_week = int(row["DayInWeek"])
                siri_trip_id = row["TripId"].strip()
                if (
                    not route_id
                    or not siri_trip_id
                    or direction not in {1, 2, 3}
                    or day_in_week not in range(1, 8)
                    or to_date < from_date
                ):
                    raise ValueError("Invalid TripIdToDate values")
                yield (
                    route_id,
                    direction,
                    from_date,
                    to_date,
                    day_in_week,
                    _parse_trip_id_time(row["DepartureTime"]),
                    siri_trip_id,
                )
            except (KeyError, TypeError, ValueError) as error:
                raise ScheduleIndexError("Trip ID archive contains an invalid mapping") from error

    _insert_batches(
        connection,
        "INSERT OR IGNORE INTO siri_trip_mappings VALUES (?, ?, ?, ?, ?, ?, ?)",
        values(),
    )
    connection.execute(
        "CREATE INDEX siri_trip_lookup_idx ON siri_trip_mappings("
        "route_id, direction, day_in_week, departure_seconds, from_date, to_date)"
    )
    return connection.execute("SELECT COUNT(*) FROM siri_trip_mappings").fetchone()[0]


def _rows(archive: zipfile.ZipFile, filename: str) -> Iterator[dict[str, str]]:
    with archive.open(filename) as raw:
        yield from csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline=""))


def _insert_batches(
    connection: sqlite3.Connection,
    statement: str,
    values: Iterable[tuple[Any, ...]],
    batch_size: int = 50_000,
) -> int:
    batch: list[tuple[Any, ...]] = []
    count = 0
    for value in values:
        batch.append(value)
        if len(batch) >= batch_size:
            connection.executemany(statement, batch)
            count += len(batch)
            batch.clear()
    if batch:
        connection.executemany(statement, batch)
        count += len(batch)
    return count


class ScheduleIndex:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def nearby(
        self,
        latitude: float,
        longitude: float,
        radius_meters: int,
        *,
        at: datetime | None = None,
        limit: int = 12,
    ) -> list[dict[str, Any]]:
        if not self.path.exists():
            raise ScheduleIndexError("National schedule index is not available")
        instant = _israel_time(at)
        latitude_delta = radius_meters / 111_320
        longitude_delta = radius_meters / max(1, 111_320 * math.cos(math.radians(latitude)))
        with self._connect() as connection:
            candidates = connection.execute(
                """
                SELECT s.*, GROUP_CONCAT(sm.mode) AS modes,
                       ((s.latitude - ?) * (s.latitude - ?)
                        + (s.longitude - ?) * (s.longitude - ?)) AS distance_key
                FROM stops s JOIN stop_modes sm ON sm.stop_id = s.stop_id
                WHERE s.latitude BETWEEN ? AND ? AND s.longitude BETWEEN ? AND ?
                GROUP BY s.stop_id ORDER BY distance_key LIMIT 200
                """,
                (
                    latitude,
                    latitude,
                    longitude,
                    longitude,
                    latitude - latitude_delta,
                    latitude + latitude_delta,
                    longitude - longitude_delta,
                    longitude + longitude_delta,
                ),
            ).fetchall()
            ranked: list[tuple[sqlite3.Row, int]] = []
            for row in candidates:
                distance = round(_haversine(latitude, longitude, row["latitude"], row["longitude"]))
                if distance <= radius_meters:
                    ranked.append((row, distance))
            selected = _select_diverse_stops(
                sorted(ranked, key=lambda candidate: candidate[1]), limit
            )
            return [
                self._map_point(connection, row, distance, instant)
                for row, distance in selected
            ]

    def arrivals(
        self,
        point_id: str,
        *,
        at: datetime | None = None,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        stop_id = _stop_id_from_point(point_id)
        if not 1 <= limit <= 20:
            raise ScheduleIndexError("Departure limit must be between 1 and 20")
        if not self.path.exists():
            raise ScheduleIndexError("National schedule index is not available")
        with self._connect() as connection:
            if not connection.execute(
                "SELECT 1 FROM stops WHERE stop_id = ?", (stop_id,)
            ).fetchone():
                return []
            return self._departures(
                connection,
                stop_id,
                _israel_time(at),
                limit=limit,
            )

    def stop_detail(self, point_id: str) -> dict[str, Any] | None:
        """Return one public GTFS stop without requiring passenger coordinates."""
        stop_id = _stop_id_from_point(point_id)
        if not self.path.exists():
            raise ScheduleIndexError("National schedule index is not available")
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT s.*, GROUP_CONCAT(sm.mode) AS modes
                FROM stops s
                JOIN stop_modes sm ON sm.stop_id = s.stop_id
                WHERE s.stop_id = ?
                GROUP BY s.stop_id
                """,
                (stop_id,),
            ).fetchone()
        if row is None:
            return None
        return _map_stop_summary(row)

    def search_stops(self, query: str, *, limit: int = 20) -> list[dict[str, Any]]:
        """Search public GTFS stops nationwide without passenger coordinates."""
        if not self.path.exists():
            raise ScheduleIndexError("National schedule index is not available")
        normalized = " ".join(query.strip().split())
        if not normalized or limit <= 0:
            return []
        clauses: list[str] = []
        parameters: list[Any] = []
        for term in normalized.split(" "):
            pattern = f"%{_escape_like(term)}%"
            clauses.append(
                "(COALESCE(s.stop_code, '') LIKE ? ESCAPE '\\' "
                "OR COALESCE(s.name, '') LIKE ? ESCAPE '\\' "
                "OR COALESCE(s.description, '') LIKE ? ESCAPE '\\')"
            )
            parameters.extend((pattern, pattern, pattern))
        prefix = f"{_escape_like(normalized)}%"
        parameters.extend(
            (normalized, normalized, prefix, prefix, prefix, limit)
        )
        with self._connect() as connection:
            rows = connection.execute(
                f"""
                SELECT s.*, GROUP_CONCAT(sm.mode) AS modes
                FROM stops s
                JOIN stop_modes sm ON sm.stop_id = s.stop_id
                WHERE {' AND '.join(clauses)}
                GROUP BY s.stop_id
                ORDER BY
                  CASE
                    WHEN s.stop_code = ? THEN 0
                    WHEN s.name = ? THEN 1
                    WHEN s.stop_code LIKE ? ESCAPE '\\' THEN 2
                    WHEN s.name LIKE ? ESCAPE '\\' THEN 3
                    WHEN s.description LIKE ? ESCAPE '\\' THEN 4
                    ELSE 5
                  END,
                  LENGTH(s.name),
                  s.name,
                  s.stop_id
                LIMIT ?
                """,
                tuple(parameters),
            ).fetchall()
        return [_map_stop_summary(row) for row in rows]

    def search_routes(self, query: str, *, limit: int = 20) -> list[dict[str, Any]]:
        """Search the official national route catalogue without passenger location data."""
        if not self.path.exists():
            raise ScheduleIndexError("National schedule index is not available")
        normalized = " ".join(query.strip().split())
        if not normalized or limit <= 0:
            return []
        terms = normalized.split(" ")
        clauses: list[str] = []
        parameters: list[Any] = []
        for term in terms:
            pattern = f"%{_escape_like(term)}%"
            clauses.append(
                "(COALESCE(r.short_name, '') LIKE ? ESCAPE '\\' "
                "OR COALESCE(r.long_name, '') LIKE ? ESCAPE '\\' "
                "OR COALESCE(a.name, '') LIKE ? ESCAPE '\\')"
            )
            parameters.extend((pattern, pattern, pattern))
        escaped_query = _escape_like(normalized)
        parameters.extend(
            (
                normalized,
                f"{escaped_query}%",
                f"{escaped_query}%",
                f"{escaped_query}%",
                limit,
            )
        )
        with self._connect() as connection:
            rows = connection.execute(
                f"""
                SELECT r.route_id, r.short_name, r.long_name, r.route_type, r.color,
                       a.agency_id, a.name AS agency_name,
                       (
                         SELECT GROUP_CONCAT(headsign, '|||')
                         FROM (
                           SELECT DISTINCT t2.headsign AS headsign
                           FROM trips t2
                           WHERE t2.route_id = r.route_id
                             AND t2.headsign IS NOT NULL
                             AND TRIM(t2.headsign) <> ''
                           ORDER BY t2.headsign
                           LIMIT 4
                         )
                       ) AS headsigns
                FROM routes r
                LEFT JOIN agencies a ON a.agency_id = r.agency_id
                WHERE {' AND '.join(clauses)}
                ORDER BY
                  CASE
                    WHEN r.short_name = ? THEN 0
                    WHEN r.short_name LIKE ? ESCAPE '\\' THEN 1
                    WHEN r.long_name LIKE ? ESCAPE '\\' THEN 2
                    WHEN a.name LIKE ? ESCAPE '\\' THEN 3
                    ELSE 4
                  END,
                  LENGTH(COALESCE(NULLIF(r.short_name, ''), r.long_name, '')),
                  COALESCE(NULLIF(r.short_name, ''), r.long_name, ''),
                  a.name,
                  r.route_id
                LIMIT ?
                """,
                tuple(parameters),
            ).fetchall()
        return [_map_route(row) for row in rows]

    def route_detail(self, route_id: str) -> dict[str, Any] | None:
        """Return bounded official metadata for one route, even before evidence exists."""
        if not self.path.exists():
            raise ScheduleIndexError("National schedule index is not available")
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT r.route_id, r.short_name, r.long_name, r.route_type, r.color,
                       a.agency_id, a.name AS agency_name,
                       (
                         SELECT GROUP_CONCAT(headsign, '|||')
                         FROM (
                           SELECT DISTINCT t2.headsign AS headsign
                           FROM trips t2
                           WHERE t2.route_id = r.route_id
                             AND t2.headsign IS NOT NULL
                             AND TRIM(t2.headsign) <> ''
                           ORDER BY t2.headsign
                           LIMIT 4
                         )
                       ) AS headsigns
                FROM routes r
                LEFT JOIN agencies a ON a.agency_id = r.agency_id
                WHERE r.route_id = ?
                """,
                (route_id,),
            ).fetchone()
        return _map_route(row) if row is not None else None

    def route_directions(self, route_id: str) -> list[dict[str, Any]]:
        """Return one deterministic official headsign for each GTFS direction."""
        if not self.path.exists():
            raise ScheduleIndexError("National schedule index is not available")
        with self._connect() as connection:
            rows = connection.execute(
                """
                WITH headsign_counts AS (
                  SELECT direction_id, TRIM(headsign) AS headsign, COUNT(*) AS trip_count
                  FROM trips
                  WHERE route_id = ?
                    AND direction_id IN (0, 1)
                    AND headsign IS NOT NULL
                    AND TRIM(headsign) <> ''
                  GROUP BY direction_id, TRIM(headsign)
                ), ranked AS (
                  SELECT direction_id, headsign,
                         ROW_NUMBER() OVER (
                           PARTITION BY direction_id
                           ORDER BY trip_count DESC, headsign
                         ) AS row_number
                  FROM headsign_counts
                )
                SELECT direction_id, headsign
                FROM ranked
                WHERE row_number = 1
                ORDER BY direction_id
                """,
                (route_id,),
            ).fetchall()
        return [
            {"directionId": int(row["direction_id"]), "label": row["headsign"]}
            for row in rows
        ]

    def monitoring_refs(self, point_ids: Iterable[str]) -> dict[str, str]:
        parsed = {
            point_id: _stop_id_from_point(point_id)
            for point_id in dict.fromkeys(point_ids)
        }
        if not parsed:
            return {}
        if not self.path.exists():
            raise ScheduleIndexError("National schedule index is not available")
        placeholders = ",".join("?" for _ in parsed)
        with self._connect() as connection:
            rows = connection.execute(
                f"SELECT stop_id, stop_code FROM stops WHERE stop_id IN ({placeholders})",
                tuple(parsed.values()),
            ).fetchall()
        by_stop = {row["stop_id"]: row["stop_code"] or row["stop_id"] for row in rows}
        return {
            point_id: by_stop[stop_id]
            for point_id, stop_id in parsed.items()
            if stop_id in by_stop
        }

    def boarding_journey_point(
        self,
        trip_id: str,
        stop_id: str,
        service_date: date,
        scheduled_at: datetime,
    ) -> str | None:
        """Resolve an OTP boarding place to the immutable GTFS journey-point ID."""
        if not self.path.exists():
            raise ScheduleIndexError("National schedule index is not available")
        service_midnight = datetime.combine(service_date, time.min, tzinfo=ISRAEL_TZ)
        departure_seconds = round(
            (_israel_time(scheduled_at) - service_midnight).total_seconds()
        )
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT stop_sequence, departure_seconds
                FROM stop_times
                WHERE trip_id = ? AND stop_id = ?
                ORDER BY ABS(departure_seconds - ?), stop_sequence
                LIMIT 1
                """,
                (trip_id, stop_id, departure_seconds),
            ).fetchone()
        if (
            row is None
            or abs(row["departure_seconds"] - departure_seconds)
            > JOURNEY_POINT_MATCH_TOLERANCE_SECONDS
        ):
            return None
        return f"jp:{service_date.isoformat()}:{trip_id}:{row['stop_sequence']}"

    def journey_point_context(self, journey_point_id: str) -> JourneyPointContext | None:
        service_date, trip_id, stop_sequence = _parse_journey_point_id(journey_point_id)
        if not self.path.exists():
            raise ScheduleIndexError("National schedule index is not available")
        day_column = WEEKDAY_COLUMNS[service_date.weekday()]
        date_number = int(service_date.strftime("%Y%m%d"))
        with self._connect() as connection:
            row = connection.execute(
                f"""
                SELECT st.stop_id, st.departure_seconds, s.stop_code,
                       s.latitude, s.longitude, s.name AS stop_name,
                       s.description AS stop_description, s.location_type,
                       r.route_id, r.short_name, r.long_name, r.route_type,
                       a.agency_id, a.name AS agency_name, t.headsign,
                       t.direction_id, ts.departure_seconds AS trip_start_seconds
                FROM stop_times st
                JOIN stops s ON s.stop_id = st.stop_id
                JOIN trips t ON t.trip_id = st.trip_id
                JOIN routes r ON r.route_id = t.route_id
                JOIN agencies a ON a.agency_id = r.agency_id
                JOIN trip_starts ts ON ts.trip_id = t.trip_id
                LEFT JOIN services c ON c.service_id = t.service_id
                WHERE st.trip_id = ? AND st.stop_sequence = ?
                  AND (
                    (c.start_date <= ? AND c.end_date >= ? AND c.{day_column} = 1
                     AND NOT EXISTS (
                       SELECT 1 FROM service_exceptions x
                       WHERE x.service_id = t.service_id AND x.service_date = ?
                         AND x.exception_type = 2
                     ))
                    OR EXISTS (
                      SELECT 1 FROM service_exceptions x
                      WHERE x.service_id = t.service_id AND x.service_date = ?
                        AND x.exception_type = 1
                    )
                  )
                """,
                (
                    trip_id,
                    stop_sequence,
                    date_number,
                    date_number,
                    date_number,
                    date_number,
                ),
            ).fetchone()
        if row is None:
            return None
        scheduled = datetime.combine(service_date, time.min, tzinfo=ISRAEL_TZ) + timedelta(
            seconds=row["departure_seconds"]
        )
        return JourneyPointContext(
            journey_point_id=journey_point_id,
            trip_id=trip_id,
            service_date=service_date,
            stop_sequence=stop_sequence,
            stop_id=row["stop_id"],
            stop_code=row["stop_code"],
            latitude=row["latitude"],
            longitude=row["longitude"],
            scheduled_at=scheduled,
            stop_name=row["stop_name"],
            route_id=row["route_id"],
            route_label=row["short_name"] or row["long_name"] or "—",
            operator_id=row["agency_id"],
            operator_name=row["agency_name"],
            mode=_mode_for_route_type(row["route_type"]),
            headsign=row["headsign"],
            stop_description=row["stop_description"],
            location_type=row["location_type"],
            direction_id=row["direction_id"],
            route_type=row["route_type"],
            trip_start_seconds=row["trip_start_seconds"],
        )

    def journey_point_detail(
        self,
        journey_point_id: str,
        *,
        at: datetime | None = None,
    ) -> dict[str, Any] | None:
        """Return public schedule context even after the departure left nearby results."""
        context = self.journey_point_context(journey_point_id)
        if context is None:
            return None
        instant = _israel_time(at)
        mode = context.mode or "bus"
        line = context.route_label or ("רכבת" if mode == "rail" else "—")
        point: dict[str, Any] = {
            "id": f"{POINT_PREFIX}{context.stop_id}",
            "name": context.stop_name or context.stop_id,
            "coordinate": {
                "latitude": context.latitude,
                "longitude": context.longitude,
            },
            "kind": "station"
            if context.location_type == 1 or mode == "rail"
            else "stop",
        }
        if secondary_name := _secondary_label(context.stop_description):
            point["secondaryName"] = secondary_name
        arrival: dict[str, Any] = {
            "id": journey_point_id,
            "journeyPointId": journey_point_id,
            "tripRef": context.trip_id,
            "routeId": context.route_id,
            "mode": mode,
            "line": line,
            "destination": context.headsign or "יעד לא צוין",
            "scheduledAt": context.scheduled_at.isoformat(),
            "expectedAt": context.scheduled_at.isoformat(),
            "minutes": max(
                0,
                math.ceil((context.scheduled_at - instant).total_seconds() / 60),
            ),
            "status": "scheduled_only",
            "feedHealth": "healthy",
            "sourceLabel": "לוח זמנים רשמי — אין אות חי",
            "crowding": "unknown",
        }
        if platform := _platform_from_description(context.stop_description):
            arrival["platform"] = platform
        arrival.update(self._siri_match_fields_for_context(context))
        return {"point": point, "arrival": arrival}

    def siri_journey_ref(self, journey_point_id: str) -> str | None:
        context = self.journey_point_context(journey_point_id)
        if context is None:
            return None
        value = self._siri_match_fields_for_context(context).get("siriJourneyRef")
        return value if isinstance(value, str) else None

    def _siri_match_fields_for_context(
        self, context: JourneyPointContext
    ) -> dict[str, str]:
        if context.route_id is None or context.trip_start_seconds is None:
            return {}
        with self._connect() as connection:
            return _siri_match_fields(
                connection,
                route_id=context.route_id,
                route_type=context.route_type,
                direction_id=context.direction_id,
                service_date=context.service_date,
                trip_start_seconds=context.trip_start_seconds,
            )

    def journey_occurrences(
        self,
        start: datetime,
        end: datetime,
        *,
        limit: int = 50_000,
    ) -> list[ScheduledJourneyOccurrence]:
        if not self.path.exists():
            raise ScheduleIndexError("National schedule index is not available")
        local_start = _israel_time(start)
        local_end = _israel_time(end)
        if local_end <= local_start:
            raise ScheduleIndexError("Journey occurrence window end must be after start")
        if local_end - local_start > timedelta(hours=24):
            raise ScheduleIndexError("Journey occurrence windows may not exceed 24 hours")
        occurrences: list[ScheduledJourneyOccurrence] = []
        with self._connect() as connection:
            if not connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='trip_starts'"
            ).fetchone():
                raise ScheduleIndexError("Schedule index must be rebuilt for accountability jobs")
            service_date = local_start.date() - timedelta(days=1)
            while service_date <= local_end.date():
                midnight = datetime.combine(service_date, time.min, tzinfo=ISRAEL_TZ)
                start_seconds = max(0, math.floor((local_start - midnight).total_seconds()))
                end_seconds = math.ceil((local_end - midnight).total_seconds())
                if end_seconds >= 0 and start_seconds <= 172_800:
                    occurrences.extend(
                        self._occurrences_for_service_date(
                            connection,
                            service_date,
                            start_seconds,
                            end_seconds,
                            limit=max(0, limit - len(occurrences)),
                        )
                    )
                if len(occurrences) >= limit:
                    break
                service_date += timedelta(days=1)
        return sorted(occurrences, key=lambda item: item.scheduled_at)[:limit]

    def scheduled_stop_call_counts(
        self,
        start: datetime,
        end: datetime,
        scopes: Iterable[tuple[str, str, int]],
    ) -> dict[tuple[str, str, int], int]:
        """Count official GTFS stop calls for exact route, stop, and direction scopes."""
        requested = tuple(dict.fromkeys(scopes))
        if not requested:
            return {}
        if len(requested) > 100:
            raise ScheduleIndexError("Stop-call counts are limited to 100 scopes")
        if any(
            not route_id or not stop_id or direction_id not in (0, 1)
            for route_id, stop_id, direction_id in requested
        ):
            raise ScheduleIndexError("Stop-call scopes require route, stop, and GTFS direction")
        if not self.path.exists():
            raise ScheduleIndexError("National schedule index is not available")
        local_start = _israel_time(start)
        local_end = _israel_time(end)
        if local_end <= local_start:
            raise ScheduleIndexError("Stop-call window end must be after start")
        if local_end - local_start > timedelta(days=90):
            raise ScheduleIndexError("Stop-call windows may not exceed 90 days")

        route_ids = tuple(sorted({scope[0] for scope in requested}))
        stop_ids = tuple(sorted({scope[1] for scope in requested}))
        direction_ids = tuple(sorted({scope[2] for scope in requested}))
        requested_set = set(requested)
        counts = {scope: 0 for scope in requested}
        route_placeholders = ",".join("?" for _ in route_ids)
        stop_placeholders = ",".join("?" for _ in stop_ids)
        direction_placeholders = ",".join("?" for _ in direction_ids)

        with self._connect() as connection:
            service_date = local_start.date() - timedelta(days=1)
            while service_date <= local_end.date():
                midnight = datetime.combine(service_date, time.min, tzinfo=ISRAEL_TZ)
                start_seconds = max(0, math.floor((local_start - midnight).total_seconds()))
                end_seconds = math.ceil((local_end - midnight).total_seconds())
                if end_seconds > 0 and start_seconds <= 172_800:
                    day_column = WEEKDAY_COLUMNS[service_date.weekday()]
                    date_number = int(service_date.strftime("%Y%m%d"))
                    rows = connection.execute(
                        f"""
                        SELECT t.route_id, st.stop_id, t.direction_id, COUNT(*)
                        FROM stop_times st
                        JOIN trips t ON t.trip_id = st.trip_id
                        LEFT JOIN services c ON c.service_id = t.service_id
                        WHERE st.departure_seconds >= ? AND st.departure_seconds < ?
                          AND COALESCE(st.pickup_type, 0) = 0
                          AND t.route_id IN ({route_placeholders})
                          AND st.stop_id IN ({stop_placeholders})
                          AND t.direction_id IN ({direction_placeholders})
                          AND (
                            (c.start_date <= ? AND c.end_date >= ? AND c.{day_column} = 1
                             AND NOT EXISTS (
                               SELECT 1 FROM service_exceptions x
                               WHERE x.service_id = t.service_id AND x.service_date = ?
                                 AND x.exception_type = 2
                             ))
                            OR EXISTS (
                              SELECT 1 FROM service_exceptions x
                              WHERE x.service_id = t.service_id AND x.service_date = ?
                                AND x.exception_type = 1
                            )
                          )
                        GROUP BY t.route_id, st.stop_id, t.direction_id
                        """,
                        (
                            start_seconds,
                            end_seconds,
                            *route_ids,
                            *stop_ids,
                            *direction_ids,
                            date_number,
                            date_number,
                            date_number,
                            date_number,
                        ),
                    ).fetchall()
                    for row in rows:
                        scope = (row[0], row[1], row[2])
                        if scope in requested_set:
                            counts[scope] += row[3]
                service_date += timedelta(days=1)
        return counts

    def all_scheduled_stop_call_counts(
        self,
        start: datetime,
        end: datetime,
    ) -> dict[tuple[str, str, int], int]:
        """Count every boardable stop call in a bounded local-day materialization window."""
        if not self.path.exists():
            raise ScheduleIndexError("National schedule index is not available")
        local_start = _israel_time(start)
        local_end = _israel_time(end)
        if local_end <= local_start:
            raise ScheduleIndexError("Stop-call window end must be after start")
        if local_end - local_start > timedelta(hours=24):
            raise ScheduleIndexError("Stop-call materialization windows may not exceed 24 hours")
        counts: dict[tuple[str, str, int], int] = {}
        with self._connect() as connection:
            service_date = local_start.date() - timedelta(days=1)
            while service_date <= local_end.date():
                midnight = datetime.combine(service_date, time.min, tzinfo=ISRAEL_TZ)
                start_seconds = max(0, math.floor((local_start - midnight).total_seconds()))
                end_seconds = math.ceil((local_end - midnight).total_seconds())
                if end_seconds > 0 and start_seconds <= 172_800:
                    day_column = WEEKDAY_COLUMNS[service_date.weekday()]
                    date_number = int(service_date.strftime("%Y%m%d"))
                    rows = connection.execute(
                        f"""
                        SELECT t.route_id, st.stop_id, t.direction_id, COUNT(*)
                        FROM stop_times st
                        JOIN trips t ON t.trip_id = st.trip_id
                        LEFT JOIN services c ON c.service_id = t.service_id
                        WHERE st.departure_seconds >= ? AND st.departure_seconds < ?
                          AND COALESCE(st.pickup_type, 0) = 0
                          AND t.direction_id IN (0, 1)
                          AND (
                            (c.start_date <= ? AND c.end_date >= ? AND c.{day_column} = 1
                             AND NOT EXISTS (
                               SELECT 1 FROM service_exceptions x
                               WHERE x.service_id = t.service_id AND x.service_date = ?
                                 AND x.exception_type = 2
                             ))
                            OR EXISTS (
                              SELECT 1 FROM service_exceptions x
                              WHERE x.service_id = t.service_id AND x.service_date = ?
                                AND x.exception_type = 1
                            )
                          )
                        GROUP BY t.route_id, st.stop_id, t.direction_id
                        """,
                        (
                            start_seconds,
                            end_seconds,
                            date_number,
                            date_number,
                            date_number,
                            date_number,
                        ),
                    ).fetchall()
                    for row in rows:
                        scope = (row[0], row[1], row[2])
                        counts[scope] = counts.get(scope, 0) + row[3]
                service_date += timedelta(days=1)
        return counts

    def _occurrences_for_service_date(
        self,
        connection: sqlite3.Connection,
        service_date: date,
        start_seconds: int,
        end_seconds: int,
        *,
        limit: int,
    ) -> list[ScheduledJourneyOccurrence]:
        if limit <= 0 or end_seconds < start_seconds:
            return []
        day_column = WEEKDAY_COLUMNS[service_date.weekday()]
        date_number = int(service_date.strftime("%Y%m%d"))
        rows = connection.execute(
            f"""
            SELECT ts.trip_id, ts.stop_id, ts.stop_sequence, ts.departure_seconds,
                   s.stop_code, t.headsign, t.direction_id, r.route_id,
                   r.short_name, r.long_name, r.route_type,
                   a.agency_id, a.name AS agency_name
            FROM trip_starts ts
            JOIN trips t ON t.trip_id = ts.trip_id
            JOIN routes r ON r.route_id = t.route_id
            JOIN agencies a ON a.agency_id = r.agency_id
            JOIN stops s ON s.stop_id = ts.stop_id
            LEFT JOIN services c ON c.service_id = t.service_id
            WHERE ts.departure_seconds >= ? AND ts.departure_seconds < ?
              AND (
                (c.start_date <= ? AND c.end_date >= ? AND c.{day_column} = 1
                 AND NOT EXISTS (
                   SELECT 1 FROM service_exceptions x
                   WHERE x.service_id = t.service_id AND x.service_date = ?
                     AND x.exception_type = 2
                 ))
                OR EXISTS (
                  SELECT 1 FROM service_exceptions x
                  WHERE x.service_id = t.service_id AND x.service_date = ?
                    AND x.exception_type = 1
                )
              )
            ORDER BY ts.departure_seconds LIMIT ?
            """,
            (
                start_seconds,
                end_seconds,
                date_number,
                date_number,
                date_number,
                date_number,
                limit,
            ),
        ).fetchall()
        midnight = datetime.combine(service_date, time.min, tzinfo=ISRAEL_TZ)
        return [
            ScheduledJourneyOccurrence(
                journey_key=f"jp:{service_date.isoformat()}:{row['trip_id']}",
                trip_id=row["trip_id"],
                service_date=service_date,
                route_id=row["route_id"],
                route_label=row["short_name"] or row["long_name"] or "—",
                operator_id=row["agency_id"],
                operator_name=row["agency_name"],
                mode=_mode_for_route_type(row["route_type"]),
                direction_id=row["direction_id"],
                headsign=row["headsign"],
                first_stop_id=row["stop_id"],
                first_monitoring_ref=row["stop_code"] or row["stop_id"],
                scheduled_at=midnight + timedelta(seconds=row["departure_seconds"]),
            )
            for row in rows
        ]

    def _connect(self):
        return sqlite_connection(
            f"file:{self.path}?mode=ro",
            uri=True,
            row_factory=sqlite3.Row,
        )

    def _map_point(
        self,
        connection: sqlite3.Connection,
        row: sqlite3.Row,
        distance: int,
        instant: datetime,
    ) -> dict[str, Any]:
        modes = sorted(set((row["modes"] or "bus").split(",")))
        return {
            "id": f"{POINT_PREFIX}{row['stop_id']}",
            "name": row["name"],
            "secondaryName": _secondary_label(row["description"]),
            "coordinate": {"latitude": row["latitude"], "longitude": row["longitude"]},
            "kind": "station" if row["location_type"] == 1 or "rail" in modes else "stop",
            "distanceMeters": distance,
            "modes": modes,
            "arrivals": self._departures(connection, row["stop_id"], instant),
        }

    def _departures(
        self,
        connection: sqlite3.Connection,
        stop_id: str,
        instant: datetime,
        *,
        lookahead_minutes: int = 120,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for service_date, start_seconds, end_seconds in _service_windows(
            instant, lookahead_minutes
        ):
            day_column = WEEKDAY_COLUMNS[service_date.weekday()]
            date_number = int(service_date.strftime("%Y%m%d"))
            rows = connection.execute(
                f"""
                SELECT st.trip_id, st.stop_sequence, st.departure_seconds, r.route_id,
                       t.headsign, t.direction_id, r.short_name, r.long_name,
                       r.route_type, r.color, s.description,
                       ts.departure_seconds AS trip_start_seconds
                FROM stop_times st
                JOIN trips t ON t.trip_id = st.trip_id
                JOIN routes r ON r.route_id = t.route_id
                JOIN stops s ON s.stop_id = st.stop_id
                JOIN trip_starts ts ON ts.trip_id = t.trip_id
                LEFT JOIN services c ON c.service_id = t.service_id
                WHERE st.stop_id = ?
                  AND st.departure_seconds BETWEEN ? AND ?
                  AND (
                    (c.start_date <= ? AND c.end_date >= ? AND c.{day_column} = 1
                     AND NOT EXISTS (
                       SELECT 1 FROM service_exceptions x
                       WHERE x.service_id = t.service_id AND x.service_date = ?
                         AND x.exception_type = 2
                     ))
                    OR EXISTS (
                      SELECT 1 FROM service_exceptions x
                      WHERE x.service_id = t.service_id AND x.service_date = ?
                        AND x.exception_type = 1
                    )
                  )
                ORDER BY st.departure_seconds LIMIT ?
                """,
                (
                    stop_id,
                    start_seconds,
                    end_seconds,
                    date_number,
                    date_number,
                    date_number,
                    date_number,
                    limit,
                ),
            ).fetchall()
            for row in rows:
                scheduled = datetime.combine(service_date, time.min, tzinfo=ISRAEL_TZ) + timedelta(
                    seconds=row["departure_seconds"]
                )
                if instant <= scheduled <= instant + timedelta(minutes=lookahead_minutes):
                    siri_match = _siri_match_fields(
                        connection,
                        route_id=row["route_id"],
                        route_type=row["route_type"],
                        direction_id=row["direction_id"],
                        service_date=service_date,
                        trip_start_seconds=row["trip_start_seconds"],
                    )
                    results.append(
                        _map_arrival(row, service_date, scheduled, instant, siri_match)
                    )
        results.sort(key=lambda arrival: arrival["scheduledAt"])
        return results[:limit]


def _map_arrival(
    row: sqlite3.Row,
    service_date: date,
    scheduled: datetime,
    instant: datetime,
    siri_match: dict[str, str] | None = None,
) -> dict[str, Any]:
    mode = _mode_for_route_type(row["route_type"])
    line = row["short_name"] or ("רכבת" if mode == "rail" else row["long_name"] or "—")
    journey_point = (
        f"jp:{service_date.isoformat()}:{row['trip_id']}:{row['stop_sequence']}"
    )
    arrival: dict[str, Any] = {
        "id": journey_point,
        "journeyPointId": journey_point,
        "tripRef": row["trip_id"],
        "routeId": row["route_id"],
        "mode": mode,
        "line": line,
        "destination": row["headsign"] or row["long_name"] or "יעד לא צוין",
        "scheduledAt": scheduled.isoformat(),
        "expectedAt": scheduled.isoformat(),
        "minutes": max(0, math.ceil((scheduled - instant).total_seconds() / 60)),
        "status": "scheduled_only",
        "feedHealth": "healthy",
        "sourceLabel": "לוח זמנים רשמי — אין אות חי",
        "crowding": "unknown",
    }
    if platform := _platform_from_description(row["description"]):
        arrival["platform"] = platform
    arrival.update(siri_match or {})
    return arrival


def _siri_match_fields(
    connection: sqlite3.Connection,
    *,
    route_id: str,
    route_type: int | None,
    direction_id: int,
    service_date: date,
    trip_start_seconds: int,
) -> dict[str, str]:
    if route_type is None or _mode_for_route_type(route_type) != "bus":
        return {}
    mapping_available = connection.execute(
        "SELECT 1 FROM siri_trip_mappings LIMIT 1"
    ).fetchone()
    if mapping_available is None:
        return {}
    date_number = int(service_date.strftime("%Y%m%d"))
    official_weekday = ((service_date.weekday() + 1) % 7) + 1
    rows = connection.execute(
        """
        SELECT siri_trip_id
        FROM siri_trip_mappings
        WHERE route_id = ? AND direction = ? AND day_in_week = ?
          AND from_date <= ? AND to_date >= ?
          AND departure_seconds BETWEEN ? AND ?
        ORDER BY ABS(departure_seconds - ?), siri_trip_id
        LIMIT 2
        """,
        (
            route_id,
            int(direction_id) + 1,
            official_weekday,
            date_number,
            date_number,
            trip_start_seconds - 59,
            trip_start_seconds + 59,
            trip_start_seconds,
        ),
    ).fetchall()
    if len(rows) == 1:
        return {"siriMatchPolicy": "exact", "siriJourneyRef": rows[0]["siri_trip_id"]}
    return {"siriMatchPolicy": "exact_unresolved"}


def _map_route(row: sqlite3.Row) -> dict[str, Any]:
    mode = _mode_for_route_type(row["route_type"])
    line_label = row["short_name"] or ("רכבת" if mode == "rail" else row["long_name"] or "—")
    color = row["color"]
    result: dict[str, Any] = {
        "routeId": row["route_id"],
        "lineLabel": line_label,
        "operatorId": row["agency_id"] or "unknown",
        "operatorName": row["agency_name"] or "מפעיל לא צוין",
        "mode": mode,
        "destinations": [
            value for value in (row["headsigns"] or "").split("|||") if value
        ],
    }
    if row["long_name"]:
        result["longName"] = row["long_name"]
    if color and re.fullmatch(r"[0-9A-Fa-f]{6}", color):
        result["color"] = f"#{color.upper()}"
    return result


def _map_stop_summary(row: sqlite3.Row) -> dict[str, Any]:
    modes = sorted(set((row["modes"] or "bus").split(",")))
    return {
        "id": f"{POINT_PREFIX}{row['stop_id']}",
        "name": row["name"],
        "secondaryName": _secondary_label(row["description"]),
        "coordinate": {
            "latitude": row["latitude"],
            "longitude": row["longitude"],
        },
        "kind": "station" if row["location_type"] == 1 or "rail" in modes else "stop",
        "modes": modes,
    }


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _select_diverse_stops(
    ranked: list[tuple[sqlite3.Row, int]], limit: int
) -> list[tuple[sqlite3.Row, int]]:
    anchors: list[tuple[sqlite3.Row, int]] = []
    covered_modes: set[str] = set()
    for candidate in ranked:
        modes = set((candidate[0]["modes"] or "bus").split(","))
        if modes - covered_modes:
            anchors.append(candidate)
            covered_modes.update(modes)
        if covered_modes == {"bus", "rail", "light_rail"}:
            break
    selected = anchors[:limit]
    selected_ids = {candidate[0]["stop_id"] for candidate in selected}
    for candidate in ranked:
        if len(selected) >= limit:
            break
        if candidate[0]["stop_id"] not in selected_ids:
            selected.append(candidate)
            selected_ids.add(candidate[0]["stop_id"])
    return sorted(selected, key=lambda candidate: candidate[1])


def _service_windows(instant: datetime, lookahead_minutes: int) -> list[tuple[date, int, int]]:
    seconds = instant.hour * 3600 + instant.minute * 60 + instant.second
    horizon = seconds + lookahead_minutes * 60
    windows = [
        (instant.date() - timedelta(days=1), seconds + 86_400, horizon + 86_400),
        (instant.date(), seconds, horizon),
    ]
    if horizon >= 86_400:
        windows.append((instant.date() + timedelta(days=1), 0, horizon - 86_400))
    return windows


def _mode_for_route_type(route_type: int) -> str:
    if route_type in {2, 100, 101, 102, 103, 104, 105, 106, 109}:
        return "rail"
    if route_type in {0, 1, 5, 400, 401, 402, 403, 404, 405}:
        return "light_rail"
    return "bus"


def _parse_gtfs_time(value: str) -> int:
    try:
        hours, minutes, seconds = (int(part) for part in value.split(":"))
    except (TypeError, ValueError) as error:
        raise ScheduleIndexError(f"Invalid GTFS time: {value}") from error
    if hours < 0 or minutes not in range(60) or seconds not in range(60):
        raise ScheduleIndexError(f"Invalid GTFS time: {value}")
    return hours * 3600 + minutes * 60 + seconds


def _parse_trip_id_date(value: str) -> int:
    try:
        date_text, time_text = value.strip().split(" ", 1)
        day, month, year = (int(part) for part in date_text.split("/"))
        parsed = date(year, month, day)
    except (AttributeError, TypeError, ValueError) as error:
        raise ScheduleIndexError(f"Invalid TripIdToDate date: {value}") from error
    if time_text != "00:00:00":
        raise ScheduleIndexError(f"Invalid TripIdToDate date: {value}")
    return int(parsed.strftime("%Y%m%d"))


def _parse_trip_id_time(value: str) -> int:
    try:
        hours, minutes = (int(part) for part in value.strip().split(":"))
    except (AttributeError, TypeError, ValueError) as error:
        raise ScheduleIndexError(f"Invalid TripIdToDate time: {value}") from error
    if hours < 0 or hours > 47 or minutes not in range(60):
        raise ScheduleIndexError(f"Invalid TripIdToDate time: {value}")
    return hours * 3600 + minutes * 60


def _stop_id_from_point(point_id: str) -> str:
    if not point_id.startswith(POINT_PREFIX):
        raise ScheduleIndexError("Unknown scheduled stop identifier")
    return point_id.removeprefix(POINT_PREFIX)


def _parse_journey_point_id(journey_point_id: str) -> tuple[date, str, int]:
    if not journey_point_id.startswith("jp:"):
        raise ScheduleIndexError("Unknown scheduled journey-point identifier")
    try:
        service_date_text, remainder = journey_point_id.removeprefix("jp:").split(":", 1)
        trip_id, sequence_text = remainder.rsplit(":", 1)
        service_date = date.fromisoformat(service_date_text)
        stop_sequence = int(sequence_text)
    except (ValueError, TypeError) as error:
        raise ScheduleIndexError("Unknown scheduled journey-point identifier") from error
    if not trip_id or stop_sequence < 0:
        raise ScheduleIndexError("Unknown scheduled journey-point identifier")
    return service_date, trip_id, stop_sequence


def distance_meters(
    latitude_a: float, longitude_a: float, latitude_b: float, longitude_b: float
) -> float:
    return _haversine(latitude_a, longitude_a, latitude_b, longitude_b)


def _israel_time(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(ISRAEL_TZ)
    if value.tzinfo is None:
        return value.replace(tzinfo=ISRAEL_TZ)
    return value.astimezone(ISRAEL_TZ)


def _haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6_371_000
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)
    value = (
        math.sin(delta_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    )
    return radius * 2 * math.atan2(math.sqrt(value), math.sqrt(1 - value))


def _city_from_description(description: str | None) -> str | None:
    if not description:
        return None
    match = re.search(r"עיר:\s*(.*?)\s+רציף:", description)
    return match.group(1).strip() if match and match.group(1).strip() else None


def _secondary_label(description: str | None) -> str | None:
    city = _city_from_description(description)
    platform = _platform_from_description(description)
    if city and platform:
        return f"{city} · רציף {platform}"
    if platform:
        return f"רציף {platform}"
    return city


def _platform_from_description(description: str | None) -> str | None:
    if not description:
        return None
    match = re.search(r"רציף:\s*(.*?)\s+קומה:", description)
    return match.group(1).strip() if match and match.group(1).strip() else None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(4 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: Path, value: dict[str, Any]) -> None:
    temporary = path.with_suffix(".json.part")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    os.replace(temporary, path)


def read_schedule_index_metadata(data_dir: str | Path) -> dict[str, Any]:
    directory = Path(data_dir)
    if not (directory / INDEX_FILE).exists():
        return {}
    metadata_path = directory / INDEX_METADATA_FILE
    if not metadata_path.exists():
        return {}
    try:
        value = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def main() -> None:  # pragma: no cover - exercised through the installed command
    parser = argparse.ArgumentParser(description="Build the national scheduled-departure index")
    parser.add_argument("--source", type=Path)
    parser.add_argument("--trip-id-source", type=Path)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    settings = get_settings()
    data_dir = args.output_dir or settings.gtfs_data_dir
    result = build_schedule_index(
        args.source or data_dir / CURRENT_ARCHIVE,
        data_dir,
        args.trip_id_source,
    )
    from .gtfs_history import materialize_gtfs_history

    history = materialize_gtfs_history(data_dir)
    print(
        json.dumps(
            {**asdict(result), "history": asdict(history)},
            ensure_ascii=False,
            default=str,
        )
    )


if __name__ == "__main__":  # pragma: no cover
    main()
