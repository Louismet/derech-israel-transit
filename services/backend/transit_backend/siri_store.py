import gzip
import hashlib
import json
import re
import sqlite3
from collections.abc import Iterable
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography.fernet import Fernet

from .outcomes import OfficialJourneyEvidence
from .schedule_index import ScheduledJourneyOccurrence
from .siri import SiriSnapshot, SiriStopVisit
from .sqlite_runtime import sqlite_connection

SIRI_AUDIT_FILE = "siri-audit.sqlite3"


class SiriAuditStore:
    def __init__(
        self,
        path: str | Path,
        *,
        raw_encryption_key: str | None = None,
        raw_retention_days: int = 30,
    ) -> None:
        if raw_retention_days not in range(366):
            raise ValueError("SIRI raw retention must be between 0 and 365 days")
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.raw_retention_days = raw_retention_days
        self.fernet = Fernet(raw_encryption_key.encode()) if raw_encryption_key else None
        self._initialize()

    def save(self, snapshot: SiriSnapshot, health: str) -> None:
        if health not in {"healthy", "delayed"}:
            raise ValueError("Successful SIRI snapshots may only be healthy or delayed")
        encrypted_payload = (
            self.fernet.encrypt(gzip.compress(snapshot.raw_xml)) if self.fernet else None
        )
        with self._connect() as connection:
            connection.execute(
                """
                INSERT OR IGNORE INTO snapshots(
                  request_message_identifier, requested_refs, response_timestamp,
                  received_at, payload_hash, encrypted_raw_gzip, visit_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snapshot.request_message_identifier,
                    json.dumps(snapshot.requested_refs, ensure_ascii=False),
                    _iso(snapshot.response_timestamp),
                    _iso(snapshot.received_at),
                    snapshot.payload_hash,
                    encrypted_payload,
                    len(snapshot.visits),
                ),
            )
            snapshot_row = connection.execute(
                "SELECT id FROM snapshots WHERE payload_hash = ?", (snapshot.payload_hash,)
            ).fetchone()
            if snapshot_row is None:  # pragma: no cover - protected by the insert/select transaction
                raise RuntimeError("SIRI snapshot insert failed")
            snapshot_id = snapshot_row[0]
            connection.executemany(
                """
                INSERT OR IGNORE INTO visits(
                  snapshot_id, visit_hash, monitoring_ref, line_ref, direction_ref,
                  journey_ref, vehicle_ref, operator_ref, destination_name, recorded_at,
                  aimed_arrival, expected_arrival, aimed_departure, expected_departure,
                  vehicle_at_stop, latitude, longitude, bearing
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    (
                        snapshot_id,
                        _visit_hash(visit),
                        visit.monitoring_ref,
                        visit.line_ref,
                        visit.direction_ref,
                        visit.journey_ref,
                        visit.vehicle_ref,
                        visit.operator_ref,
                        visit.destination_name,
                        _iso(visit.recorded_at),
                        _iso(visit.aimed_arrival),
                        _iso(visit.expected_arrival),
                        _iso(visit.aimed_departure),
                        _iso(visit.expected_departure),
                        _bool_int(visit.vehicle_at_stop),
                        visit.latitude,
                        visit.longitude,
                        visit.bearing,
                    )
                    for visit in snapshot.visits
                ),
            )
            connection.execute(
                """
                INSERT INTO source_checks(checked_at, status, error_code, requested_refs)
                VALUES (?, ?, NULL, ?)
                """,
                (
                    _iso(snapshot.received_at),
                    health,
                    json.dumps(snapshot.requested_refs, ensure_ascii=False),
                ),
            )
            self._purge_raw_payloads(connection, snapshot.received_at)

    def record_failure(
        self,
        error_code: str,
        checked_at: datetime,
        requested_refs: tuple[str, ...] = (),
    ) -> None:
        sanitized = re.sub(r"[^A-Za-z0-9_.-]", "_", error_code)[:80] or "UnknownError"
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO source_checks(checked_at, status, error_code, requested_refs)
                VALUES (?, 'outage', ?, ?)
                """,
                (_iso(checked_at), sanitized, json.dumps(requested_refs, ensure_ascii=False)),
            )

    def evidence_for_journey(
        self,
        journey_ref: str,
        monitoring_ref: str,
        scheduled_at: datetime,
    ) -> OfficialJourneyEvidence:
        occurrence = ScheduledJourneyOccurrence(
            journey_key=f"single:{journey_ref}:{scheduled_at.isoformat()}",
            trip_id=journey_ref,
            service_date=scheduled_at.date(),
            route_id="",
            route_label="",
            operator_id="",
            operator_name="",
            mode="bus",
            direction_id=0,
            headsign=None,
            first_stop_id=monitoring_ref,
            first_monitoring_ref=monitoring_ref,
            scheduled_at=scheduled_at,
        )
        return self.evidence_for_occurrences((occurrence,))[occurrence.journey_key]

    def evidence_for_occurrences(
        self, occurrences: Iterable[ScheduledJourneyOccurrence]
    ) -> dict[str, OfficialJourneyEvidence]:
        items = tuple(occurrences)
        if not items:
            return {}
        observation_start = min(_aware_utc(item.scheduled_at) for item in items) - timedelta(
            minutes=15
        )
        observation_end = max(_aware_utc(item.scheduled_at) for item in items) + timedelta(
            hours=6
        )
        health_start = min(_aware_utc(item.scheduled_at) for item in items) - timedelta(
            minutes=10
        )
        health_end = max(_aware_utc(item.scheduled_at) for item in items) + timedelta(minutes=30)
        visits_by_trip: dict[str, list[tuple[object, ...]]] = {}
        monitoring_refs = {item.first_monitoring_ref for item in items}
        with self._connect() as connection:
            for chunk in _chunks(tuple(dict.fromkeys(item.trip_id for item in items))):
                placeholders = ",".join("?" for _ in chunk)
                rows = connection.execute(
                    f"""
                    SELECT v.journey_ref, v.visit_hash, v.recorded_at,
                           v.aimed_arrival, v.vehicle_at_stop, s.received_at
                    FROM visits v JOIN snapshots s ON s.id = v.snapshot_id
                    WHERE v.journey_ref IN ({placeholders})
                      AND s.received_at >= ? AND s.received_at < ?
                    """,
                    (*chunk, _iso(observation_start), _iso(observation_end)),
                ).fetchall()
                for row in rows:
                    visits_by_trip.setdefault(row[0], []).append(row[1:])
            checks = connection.execute(
                """
                SELECT id, checked_at, status, requested_refs FROM source_checks
                WHERE checked_at >= ? AND checked_at < ?
                """,
                (_iso(health_start), _iso(health_end)),
            ).fetchall()
        checks_by_ref: dict[str, list[tuple[int, str, str]]] = {
            ref: [] for ref in monitoring_refs
        }
        for check_id, checked_at, status, requested_refs in checks:
            for monitoring_ref in set(json.loads(requested_refs)) & monitoring_refs:
                checks_by_ref[monitoring_ref].append((check_id, checked_at, status))

        evidence: dict[str, OfficialJourneyEvidence] = {}
        for item in items:
            scheduled = _aware_utc(item.scheduled_at)
            visit_window_start = scheduled - timedelta(minutes=15)
            visit_window_end = scheduled + timedelta(hours=6)
            rows = [
                row
                for row in visits_by_trip.get(item.trip_id, [])
                if visit_window_start <= _parse_iso(row[4]) < visit_window_end
            ]
            health_window_start = scheduled - timedelta(minutes=10)
            health_window_end = scheduled + timedelta(minutes=30)
            targeted_checks = [
                row
                for row in checks_by_ref.get(item.first_monitoring_ref, [])
                if health_window_start <= _parse_iso(row[1]) < health_window_end
            ]
            delays = []
            for _, recorded_at, aimed_arrival, vehicle_at_stop, _ in rows:
                if vehicle_at_stop and recorded_at and aimed_arrival:
                    delays.append(
                        round(
                            (
                                _parse_iso(recorded_at) - _parse_iso(aimed_arrival)
                            ).total_seconds()
                        )
                    )
            evidence[item.journey_key] = OfficialJourneyEvidence(
                observation_count=len(rows),
                healthy_checks=sum(status == "healthy" for _, _, status in targeted_checks),
                total_checks=len(targeted_checks),
                actual_delay_seconds=tuple(delays),
                observation_refs=tuple(row[0] for row in rows),
                health_check_refs=tuple(str(row[0]) for row in targeted_checks),
            )
        return evidence

    def latest_health(self) -> dict[str, str | None] | None:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT checked_at, status, error_code
                FROM source_checks ORDER BY id DESC LIMIT 1
                """
            ).fetchone()
            if row is None:
                return None
            return {"checkedAt": row[0], "status": row[1], "errorCode": row[2]}

    def decrypt_raw_payload(self, payload_hash: str) -> bytes | None:
        if self.fernet is None:
            return None
        with self._connect() as connection:
            row = connection.execute(
                "SELECT encrypted_raw_gzip FROM snapshots WHERE payload_hash = ?",
                (payload_hash,),
            ).fetchone()
        if row is None or row[0] is None:
            return None
        return gzip.decompress(self.fernet.decrypt(row[0]))

    def purge_raw_payloads(self, *, now: datetime | None = None) -> int:
        instant = _aware_utc(now or datetime.now(UTC))
        with self._connect() as connection:
            return self._purge_raw_payloads(connection, instant)

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                PRAGMA journal_mode=WAL;
                PRAGMA synchronous=NORMAL;
                CREATE TABLE IF NOT EXISTS snapshots(
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  request_message_identifier TEXT NOT NULL,
                  requested_refs TEXT NOT NULL,
                  response_timestamp TEXT,
                  received_at TEXT NOT NULL,
                  payload_hash TEXT NOT NULL UNIQUE,
                  encrypted_raw_gzip BLOB,
                  visit_count INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS visits(
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
                  visit_hash TEXT NOT NULL,
                  monitoring_ref TEXT NOT NULL,
                  line_ref TEXT,
                  direction_ref TEXT,
                  journey_ref TEXT,
                  vehicle_ref TEXT,
                  operator_ref TEXT,
                  destination_name TEXT,
                  recorded_at TEXT,
                  aimed_arrival TEXT,
                  expected_arrival TEXT,
                  aimed_departure TEXT,
                  expected_departure TEXT,
                  vehicle_at_stop INTEGER,
                  latitude REAL,
                  longitude REAL,
                  bearing REAL,
                  UNIQUE(snapshot_id, visit_hash)
                );
                CREATE INDEX IF NOT EXISTS visits_monitoring_time_idx
                  ON visits(monitoring_ref, expected_arrival);
                CREATE INDEX IF NOT EXISTS visits_journey_snapshot_idx
                  ON visits(journey_ref, snapshot_id);
                CREATE TABLE IF NOT EXISTS source_checks(
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  checked_at TEXT NOT NULL,
                  status TEXT NOT NULL CHECK(status IN ('healthy', 'delayed', 'outage')),
                  error_code TEXT,
                  requested_refs TEXT NOT NULL DEFAULT '[]'
                );
                CREATE INDEX IF NOT EXISTS source_checks_time_idx
                  ON source_checks(checked_at);
                """
            )
            columns = {
                row[1] for row in connection.execute("PRAGMA table_info(source_checks)")
            }
            if "requested_refs" not in columns:
                connection.execute(
                    "ALTER TABLE source_checks ADD COLUMN requested_refs TEXT NOT NULL DEFAULT '[]'"
                )

    def _connect(self):
        return sqlite_connection(
            self.path,
            timeout=10,
            pragmas=("PRAGMA foreign_keys=ON",),
        )

    def _purge_raw_payloads(self, connection: sqlite3.Connection, now: datetime) -> int:
        cutoff = _aware_utc(now) - timedelta(days=self.raw_retention_days)
        cursor = connection.execute(
            """
            UPDATE snapshots SET encrypted_raw_gzip = NULL
            WHERE encrypted_raw_gzip IS NOT NULL AND received_at < ?
            """,
            (_iso(cutoff),),
        )
        return cursor.rowcount


def _visit_hash(visit: SiriStopVisit) -> str:
    canonical = json.dumps(asdict(visit), sort_keys=True, default=_json_default, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _json_default(value: object) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(f"Unsupported value: {type(value).__name__}")


def _iso(value: datetime | None) -> str | None:
    return _aware_utc(value).isoformat() if value else None


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _bool_int(value: bool | None) -> int | None:
    return int(value) if value is not None else None


def _parse_iso(value: str) -> datetime:
    return _aware_utc(datetime.fromisoformat(value))


def _chunks(values: tuple[str, ...], size: int = 500) -> Iterable[tuple[str, ...]]:
    for start in range(0, len(values), size):
        yield values[start : start + size]
