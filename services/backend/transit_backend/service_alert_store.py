import gzip
import json
import re
import sqlite3
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .service_alerts import (
    AlertHealth,
    ServiceAlert,
    ServiceAlertPeriod,
    ServiceAlertSelector,
    ServiceAlertSnapshot,
)
from .sqlite_runtime import sqlite_connection


class ServiceAlertStoreError(RuntimeError):
    pass


class ServiceAlertStore:
    def __init__(self, path: str | Path, *, retention_days: int = 180) -> None:
        if retention_days not in range(30, 731):
            raise ValueError("Service Alert retention must be between 30 and 730 days")
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.retention_days = retention_days
        self._initialize()

    def save(self, snapshot: ServiceAlertSnapshot, health: AlertHealth) -> None:
        if health not in {"healthy", "delayed"}:
            raise ValueError("Successful Service Alert snapshots may not be outages")
        with self._connect() as connection:
            connection.execute(
                """
                INSERT OR IGNORE INTO snapshots(
                  feed_timestamp, received_at, payload_hash, raw_gzip, alert_count
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    _iso(snapshot.feed_timestamp),
                    _iso(snapshot.received_at),
                    snapshot.payload_hash,
                    gzip.compress(snapshot.raw_payload),
                    len(snapshot.alerts),
                ),
            )
            row = connection.execute(
                "SELECT id FROM snapshots WHERE payload_hash = ?",
                (snapshot.payload_hash,),
            ).fetchone()
            if row is None:  # pragma: no cover - protected by transaction
                raise RuntimeError("Service Alert snapshot insert failed")
            snapshot_id = row[0]
            self._insert_alerts(connection, snapshot_id, snapshot.alerts)
            connection.execute(
                """
                INSERT INTO current_snapshot(singleton, snapshot_id) VALUES (1, ?)
                ON CONFLICT(singleton) DO UPDATE SET snapshot_id = excluded.snapshot_id
                """,
                (snapshot_id,),
            )
            connection.execute(
                """
                INSERT INTO source_checks(checked_at, status, error_code, payload_hash)
                VALUES (?, ?, NULL, ?)
                """,
                (_iso(snapshot.received_at), health, snapshot.payload_hash),
            )
            self._purge(connection, snapshot.received_at)

    def record_failure(self, error_code: str, checked_at: datetime) -> None:
        sanitized = re.sub(r"[^A-Za-z0-9_.-]", "_", error_code)[:80] or "UnknownError"
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO source_checks(checked_at, status, error_code, payload_hash)
                VALUES (?, 'outage', ?, NULL)
                """,
                (_iso(checked_at), sanitized),
            )

    def latest_snapshot(self) -> ServiceAlertSnapshot | None:
        try:
            with self._connect() as connection:
                row = connection.execute(
                    """
                    SELECT s.id, s.feed_timestamp, s.received_at, s.payload_hash, s.raw_gzip
                    FROM current_snapshot c JOIN snapshots s ON s.id = c.snapshot_id
                    WHERE c.singleton = 1
                    """
                ).fetchone()
                if row is None:
                    return None
                alerts = self._load_alerts(connection, row[0])
            return ServiceAlertSnapshot(
                feed_timestamp=_parse_iso(row[1]),
                received_at=_parse_iso(row[2]),
                payload_hash=row[3],
                alerts=alerts,
                raw_payload=gzip.decompress(row[4]),
            )
        except (sqlite3.Error, OSError, ValueError, json.JSONDecodeError) as error:
            raise ServiceAlertStoreError("Service Alert store could not be read") from error

    def current_alerts_for(
        self,
        *,
        agency_id: str | None = None,
        route_id: str | None = None,
        stop_ids: tuple[str, ...] = (),
        siri_trip_id: str | None = None,
        at: datetime | None = None,
    ) -> tuple[ServiceAlert, ...]:
        snapshot = self.latest_snapshot()
        if snapshot is None:
            return ()
        return matching_alerts(
            snapshot,
            agency_id=agency_id,
            route_id=route_id,
            stop_ids=stop_ids,
            siri_trip_id=siri_trip_id,
            at=at,
        )

    def latest_health(self) -> dict[str, str | None] | None:
        try:
            with self._connect() as connection:
                row = connection.execute(
                    """
                    SELECT checked_at, status, error_code, payload_hash
                    FROM source_checks ORDER BY id DESC LIMIT 1
                    """
                ).fetchone()
        except sqlite3.Error as error:
            raise ServiceAlertStoreError("Service Alert health could not be read") from error
        if row is None:
            return None
        return {
            "checkedAt": row[0],
            "status": row[1],
            "errorCode": row[2],
            "payloadHash": row[3],
        }

    def snapshot_count(self) -> int:
        with self._connect() as connection:
            return connection.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]

    def purge(self, *, now: datetime | None = None) -> int:
        instant = _aware_utc(now or datetime.now(UTC))
        with self._connect() as connection:
            return self._purge(connection, instant)

    def _insert_alerts(
        self,
        connection: sqlite3.Connection,
        snapshot_id: int,
        alerts: tuple[ServiceAlert, ...],
    ) -> None:
        for alert in alerts:
            connection.execute(
                """
                INSERT OR IGNORE INTO alerts(
                  snapshot_id, alert_id, cause, effect, header_he, description_he,
                  url_he, extension_commands
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snapshot_id,
                    alert.alert_id,
                    alert.cause,
                    alert.effect,
                    alert.header_he,
                    alert.description_he,
                    alert.url_he,
                    json.dumps(alert.extension_commands, ensure_ascii=False),
                ),
            )
            connection.executemany(
                """
                INSERT OR IGNORE INTO active_periods(
                  snapshot_id, alert_id, start_at, end_at
                ) VALUES (?, ?, ?, ?)
                """,
                (
                    (
                        snapshot_id,
                        alert.alert_id,
                        _iso(period.start_at),
                        _iso(period.end_at),
                    )
                    for period in alert.periods
                ),
            )
            connection.executemany(
                """
                INSERT OR IGNORE INTO selectors(
                  snapshot_id, alert_id, agency_id, route_id, stop_id, trip_id,
                  trip_route_id, trip_relationship, trip_start_time
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    (
                        snapshot_id,
                        alert.alert_id,
                        selector.agency_id,
                        selector.route_id,
                        selector.stop_id,
                        selector.trip_id,
                        selector.trip_route_id,
                        selector.trip_relationship,
                        selector.trip_start_time,
                    )
                    for selector in alert.selectors
                ),
            )

    def _load_alerts(
        self,
        connection: sqlite3.Connection,
        snapshot_id: int,
    ) -> tuple[ServiceAlert, ...]:
        period_rows: dict[str, list[ServiceAlertPeriod]] = defaultdict(list)
        for row in connection.execute(
            """
            SELECT alert_id, start_at, end_at FROM active_periods
            WHERE snapshot_id = ? ORDER BY alert_id, start_at
            """,
            (snapshot_id,),
        ):
            period_rows[row[0]].append(
                ServiceAlertPeriod(start_at=_parse_iso(row[1]), end_at=_parse_iso(row[2]))
            )
        selector_rows: dict[str, list[ServiceAlertSelector]] = defaultdict(list)
        for row in connection.execute(
            """
            SELECT alert_id, agency_id, route_id, stop_id, trip_id, trip_route_id,
                   trip_relationship, trip_start_time
            FROM selectors WHERE snapshot_id = ? ORDER BY alert_id, id
            """,
            (snapshot_id,),
        ):
            selector_rows[row[0]].append(
                ServiceAlertSelector(
                    agency_id=row[1],
                    route_id=row[2],
                    stop_id=row[3],
                    trip_id=row[4],
                    trip_route_id=row[5],
                    trip_relationship=row[6],
                    trip_start_time=row[7],
                )
            )
        return tuple(
            ServiceAlert(
                alert_id=row[0],
                cause=row[1],
                effect=row[2],
                header_he=row[3],
                description_he=row[4],
                url_he=row[5],
                extension_commands=tuple(json.loads(row[6])),
                periods=tuple(period_rows[row[0]]),
                selectors=tuple(selector_rows[row[0]]),
            )
            for row in connection.execute(
                """
                SELECT alert_id, cause, effect, header_he, description_he, url_he,
                       extension_commands
                FROM alerts WHERE snapshot_id = ? ORDER BY alert_id
                """,
                (snapshot_id,),
            )
        )

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                PRAGMA journal_mode=WAL;
                PRAGMA synchronous=NORMAL;
                CREATE TABLE IF NOT EXISTS snapshots(
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  feed_timestamp TEXT NOT NULL,
                  received_at TEXT NOT NULL,
                  payload_hash TEXT NOT NULL UNIQUE,
                  raw_gzip BLOB NOT NULL,
                  alert_count INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS alerts(
                  snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
                  alert_id TEXT NOT NULL,
                  cause TEXT NOT NULL,
                  effect TEXT NOT NULL,
                  header_he TEXT NOT NULL,
                  description_he TEXT NOT NULL,
                  url_he TEXT,
                  extension_commands TEXT NOT NULL,
                  PRIMARY KEY(snapshot_id, alert_id)
                ) WITHOUT ROWID;
                CREATE TABLE IF NOT EXISTS active_periods(
                  snapshot_id INTEGER NOT NULL,
                  alert_id TEXT NOT NULL,
                  start_at TEXT NOT NULL,
                  end_at TEXT NOT NULL,
                  FOREIGN KEY(snapshot_id, alert_id)
                    REFERENCES alerts(snapshot_id, alert_id) ON DELETE CASCADE,
                  PRIMARY KEY(snapshot_id, alert_id, start_at, end_at)
                ) WITHOUT ROWID;
                CREATE TABLE IF NOT EXISTS selectors(
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  snapshot_id INTEGER NOT NULL,
                  alert_id TEXT NOT NULL,
                  agency_id TEXT,
                  route_id TEXT,
                  stop_id TEXT,
                  trip_id TEXT,
                  trip_route_id TEXT,
                  trip_relationship TEXT,
                  trip_start_time TEXT,
                  FOREIGN KEY(snapshot_id, alert_id)
                    REFERENCES alerts(snapshot_id, alert_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS selectors_lookup_idx
                  ON selectors(snapshot_id, route_id, stop_id, trip_id);
                CREATE TABLE IF NOT EXISTS current_snapshot(
                  singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
                  snapshot_id INTEGER NOT NULL REFERENCES snapshots(id)
                );
                CREATE TABLE IF NOT EXISTS source_checks(
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  checked_at TEXT NOT NULL,
                  status TEXT NOT NULL CHECK(status IN ('healthy', 'delayed', 'outage')),
                  error_code TEXT,
                  payload_hash TEXT
                );
                CREATE INDEX IF NOT EXISTS service_alert_checks_time_idx
                  ON source_checks(checked_at);
                """
            )

    def _connect(self):
        return sqlite_connection(
            self.path,
            timeout=10,
            pragmas=("PRAGMA foreign_keys=ON",),
        )

    def _purge(self, connection: sqlite3.Connection, now: datetime) -> int:
        cutoff = _aware_utc(now) - timedelta(days=self.retention_days)
        cursor = connection.execute(
            """
            DELETE FROM snapshots
            WHERE received_at < ?
              AND id NOT IN (SELECT snapshot_id FROM current_snapshot WHERE singleton = 1)
            """,
            (_iso(cutoff),),
        )
        connection.execute("DELETE FROM source_checks WHERE checked_at < ?", (_iso(cutoff),))
        return cursor.rowcount


def _selector_matches(
    selector: ServiceAlertSelector,
    *,
    agency_id: str | None,
    route_id: str | None,
    stop_ids: set[str],
    siri_trip_id: str | None,
) -> bool:
    if selector.agency_id and selector.agency_id != "1" and selector.agency_id != agency_id:
        return False
    if selector.route_id and selector.route_id != route_id:
        return False
    if selector.stop_id and selector.stop_id not in stop_ids:
        return False
    if selector.trip_id and selector.trip_id != siri_trip_id:
        return False
    return not selector.trip_route_id or selector.trip_route_id == route_id


def matching_alerts(
    snapshot: ServiceAlertSnapshot,
    *,
    agency_id: str | None = None,
    route_id: str | None = None,
    stop_ids: tuple[str, ...] = (),
    siri_trip_id: str | None = None,
    at: datetime | None = None,
) -> tuple[ServiceAlert, ...]:
    instant = _aware_utc(at or datetime.now(UTC))
    stops = set(stop_ids)
    return tuple(
        alert
        for alert in snapshot.alerts
        if any(period.start_at <= instant < period.end_at for period in alert.periods)
        and any(
            _selector_matches(
                selector,
                agency_id=agency_id,
                route_id=route_id,
                stop_ids=stops,
                siri_trip_id=siri_trip_id,
            )
            for selector in alert.selectors
        )
    )


def _iso(value: datetime) -> str:
    return _aware_utc(value).isoformat()


def _parse_iso(value: str) -> datetime:
    return _aware_utc(datetime.fromisoformat(value))


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("Service Alert times must be timezone-aware")
    return value.astimezone(UTC)
