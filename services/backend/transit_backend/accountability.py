import hashlib
import json
import sqlite3
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .outcomes import (
    JourneyEvidence,
    JourneyResolution,
    OfficialJourneyEvidence,
    ResolvedOutcome,
    resolve_journey,
)
from .report_store import ReportStore
from .schedule_index import ScheduleIndex
from .siri_store import SiriAuditStore
from .sqlite_runtime import sqlite_connection

RESOLVER_VERSION = "journey-resolver-v2"


@dataclass(frozen=True)
class AccountabilityRun:
    window_start: datetime
    window_end: datetime
    scheduled_count: int
    closed_count: int
    revision_count: int
    outcome_counts: dict[str, int]


@dataclass(frozen=True)
class OutcomeRevisionExport:
    local_id: int
    journey_key: str
    scheduled_at: datetime
    route_id: str
    route_label: str
    operator_id: str
    operator_name: str
    mode: str
    direction_id: int | None
    outcome: str
    confidence: float
    actual_delay_seconds: int | None
    reason_code: str
    evidence_summary: dict[str, int | float]
    evidence_references: dict[str, tuple[str, ...]]
    evidence_hash: str
    resolver_version: str
    resolved_at: datetime


@dataclass(frozen=True)
class OperatorReliabilityAggregate:
    operator_id: str
    operator_name: str
    mode: str
    scheduled_count: int
    resolved_count: int
    operated_count: int
    likely_not_operated_count: int
    unknown_count: int
    conflicting_count: int
    average_actual_delay_seconds: float | None
    delay_sample_count: int


class OutcomeStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def save(self, resolution: JourneyResolution, *, resolved_at: datetime) -> bool:
        return self.save_many((resolution,), resolved_at=resolved_at) == 1

    def save_many(
        self, resolutions: tuple[JourneyResolution, ...], *, resolved_at: datetime
    ) -> int:
        values = [_resolution_values(resolution, resolved_at) for resolution in resolutions]
        if not values:
            return 0
        with self._connect() as connection:
            cursor = connection.executemany(
                """
                INSERT OR IGNORE INTO outcome_revisions(
                  journey_key, scheduled_at, route_id, route_label, operator_id,
                  operator_name, mode, direction_id, outcome, confidence, actual_delay_seconds,
                  reason_code, evidence_json, evidence_hash, resolver_version, resolved_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                values,
            )
        return cursor.rowcount

    def latest(
        self,
        start: datetime,
        end: datetime,
        *,
        route_id: str | None = None,
        through_local_id: int | None = None,
    ) -> tuple[JourneyResolution, ...]:
        parameters: list[object] = [_iso(start), _iso(end)]
        route_filter = ""
        if route_id is not None:
            route_filter = "AND current.route_id = ?"
            parameters.append(route_id)
        outer_checkpoint_filter = ""
        inner_checkpoint_filter = ""
        if through_local_id is not None:
            if through_local_id < 0:
                raise ValueError("Revision checkpoint cannot be negative")
            outer_checkpoint_filter = "AND current.id <= ?"
            inner_checkpoint_filter = "AND newer.id <= ?"
            parameters.extend((through_local_id, through_local_id))
        with self._connect() as connection:
            rows = connection.execute(
                f"""
                SELECT current.* FROM outcome_revisions current
                WHERE current.scheduled_at >= ? AND current.scheduled_at < ?
                  {route_filter}
                  {outer_checkpoint_filter}
                  AND current.id = (
                    SELECT newer.id FROM outcome_revisions newer
                    WHERE newer.journey_key = current.journey_key
                      {inner_checkpoint_filter}
                    ORDER BY newer.id DESC LIMIT 1
                  )
                ORDER BY current.scheduled_at
                """,
                parameters,
            ).fetchall()
        return tuple(_row_to_resolution(row) for row in rows)

    def revision_count(self, journey_key: str) -> int:
        with self._connect() as connection:
            return connection.execute(
                "SELECT COUNT(*) FROM outcome_revisions WHERE journey_key = ?",
                (journey_key,),
            ).fetchone()[0]

    def operator_reliability(
        self,
        start: datetime,
        end: datetime,
    ) -> tuple[OperatorReliabilityAggregate, ...]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                WITH latest AS (
                  SELECT current.*
                  FROM outcome_revisions current
                  WHERE current.scheduled_at >= ? AND current.scheduled_at < ?
                    AND NOT EXISTS (
                      SELECT 1 FROM outcome_revisions newer
                      WHERE newer.journey_key = current.journey_key
                        AND newer.id > current.id
                    )
                )
                SELECT
                  operator_id,
                  MAX(operator_name) AS operator_name,
                  mode,
                  COUNT(*) AS scheduled_count,
                  SUM(CASE WHEN outcome IN (
                    'operated', 'official_cancelled', 'likely_not_operated'
                  ) THEN 1 ELSE 0 END) AS resolved_count,
                  SUM(CASE WHEN outcome = 'operated' THEN 1 ELSE 0 END)
                    AS operated_count,
                  SUM(CASE WHEN outcome = 'likely_not_operated' THEN 1 ELSE 0 END)
                    AS likely_not_operated_count,
                  SUM(CASE WHEN outcome = 'insufficient_evidence' THEN 1 ELSE 0 END)
                    AS unknown_count,
                  SUM(CASE WHEN outcome = 'conflicting' THEN 1 ELSE 0 END)
                    AS conflicting_count,
                  AVG(actual_delay_seconds) AS average_actual_delay_seconds,
                  COUNT(actual_delay_seconds) AS delay_sample_count
                FROM latest
                GROUP BY operator_id, mode
                ORDER BY operator_name COLLATE NOCASE, mode, operator_id
                """,
                (_iso(start), _iso(end)),
            ).fetchall()
        return tuple(
            OperatorReliabilityAggregate(
                operator_id=row["operator_id"],
                operator_name=row["operator_name"],
                mode=row["mode"],
                scheduled_count=row["scheduled_count"],
                resolved_count=row["resolved_count"],
                operated_count=row["operated_count"],
                likely_not_operated_count=row["likely_not_operated_count"],
                unknown_count=row["unknown_count"],
                conflicting_count=row["conflicting_count"],
                average_actual_delay_seconds=row["average_actual_delay_seconds"],
                delay_sample_count=row["delay_sample_count"],
            )
            for row in rows
        )

    def revisions_after(
        self, local_id: int, *, limit: int = 1000
    ) -> tuple[OutcomeRevisionExport, ...]:
        if limit not in range(1, 5001):
            raise ValueError("Revision export limit must be between 1 and 5000")
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM outcome_revisions WHERE id > ? ORDER BY id LIMIT ?
                """,
                (local_id, limit),
            ).fetchall()
        exports = []
        for row in rows:
            evidence = json.loads(row["evidence_json"])
            exports.append(
                OutcomeRevisionExport(
                    local_id=row["id"],
                    journey_key=row["journey_key"],
                    scheduled_at=datetime.fromisoformat(row["scheduled_at"]),
                    route_id=row["route_id"],
                    route_label=row["route_label"],
                    operator_id=row["operator_id"],
                    operator_name=row["operator_name"],
                    mode=row["mode"],
                    direction_id=row["direction_id"],
                    outcome=row["outcome"],
                    confidence=row["confidence"],
                    actual_delay_seconds=row["actual_delay_seconds"],
                    reason_code=row["reason_code"],
                    evidence_summary=evidence["summary"],
                    evidence_references={
                        key: tuple(values) for key, values in evidence["references"].items()
                    },
                    evidence_hash=row["evidence_hash"],
                    resolver_version=row["resolver_version"],
                    resolved_at=datetime.fromisoformat(row["resolved_at"]),
                )
            )
        return tuple(exports)

    def checkpoint(self, name: str) -> int:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT value FROM export_checkpoints WHERE name = ?", (name,)
            ).fetchone()
        return int(row[0]) if row else 0

    def save_checkpoint(self, name: str, value: int) -> None:
        if value < 0:
            raise ValueError("Export checkpoint cannot be negative")
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO export_checkpoints(name, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET value = excluded.value,
                                                updated_at = excluded.updated_at
                """,
                (name, value, _iso(datetime.now(UTC))),
            )

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                PRAGMA journal_mode=WAL;
                PRAGMA synchronous=NORMAL;
                CREATE TABLE IF NOT EXISTS outcome_revisions(
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  journey_key TEXT NOT NULL,
                  scheduled_at TEXT NOT NULL,
                  route_id TEXT NOT NULL,
                  route_label TEXT NOT NULL,
                  operator_id TEXT NOT NULL,
                  operator_name TEXT NOT NULL,
                  mode TEXT NOT NULL,
                  direction_id INTEGER,
                  outcome TEXT NOT NULL CHECK(outcome IN (
                    'operated','official_cancelled','likely_not_operated',
                    'insufficient_evidence','conflicting'
                  )),
                  confidence REAL NOT NULL CHECK(confidence >= 0 AND confidence <= 1),
                  actual_delay_seconds INTEGER,
                  reason_code TEXT NOT NULL,
                  evidence_json TEXT NOT NULL,
                  evidence_hash TEXT NOT NULL,
                  resolver_version TEXT NOT NULL,
                  resolved_at TEXT NOT NULL,
                  UNIQUE(journey_key, evidence_hash, resolver_version)
                );
                CREATE INDEX IF NOT EXISTS outcome_route_time_idx
                  ON outcome_revisions(route_id, scheduled_at);
                CREATE INDEX IF NOT EXISTS outcome_journey_latest_idx
                  ON outcome_revisions(journey_key, id DESC);
                CREATE INDEX IF NOT EXISTS outcome_time_operator_idx
                  ON outcome_revisions(scheduled_at, operator_id, mode);
                CREATE TABLE IF NOT EXISTS export_checkpoints(
                  name TEXT PRIMARY KEY,
                  value INTEGER NOT NULL CHECK(value >= 0),
                  updated_at TEXT NOT NULL
                );
                """
            )
            columns = {
                row[1] for row in connection.execute("PRAGMA table_info(outcome_revisions)")
            }
            if "direction_id" not in columns:
                connection.execute(
                    "ALTER TABLE outcome_revisions ADD COLUMN direction_id INTEGER"
                )

    def _connect(self):
        return sqlite_connection(self.path, timeout=10, row_factory=sqlite3.Row)


class AccountabilityPipeline:
    def __init__(
        self,
        schedule_index: ScheduleIndex,
        outcome_store: OutcomeStore,
        *,
        siri_store: SiriAuditStore | None = None,
        report_store: ReportStore | None = None,
        evidence_close_minutes: int = 30,
    ) -> None:
        self.schedule_index = schedule_index
        self.outcome_store = outcome_store
        self.siri_store = siri_store
        self.report_store = report_store
        self.evidence_close_minutes = evidence_close_minutes

    def resolve_window(
        self, start: datetime, end: datetime, *, now: datetime | None = None
    ) -> AccountabilityRun:
        resolved_at = _aware_utc(now or datetime.now(UTC))
        occurrences = self.schedule_index.journey_occurrences(start, end)
        closed = [
            occurrence
            for occurrence in occurrences
            if _aware_utc(occurrence.scheduled_at)
            <= resolved_at - timedelta(minutes=self.evidence_close_minutes)
        ]
        official_by_journey = (
            self.siri_store.evidence_for_occurrences(closed) if self.siri_store else {}
        )
        reports_by_journey = (
            self.report_store.evidence_for_journeys(
                occurrence.journey_key for occurrence in closed
            )
            if self.report_store
            else {}
        )
        counts: Counter[str] = Counter()
        resolutions = []
        for occurrence in closed:
            official = official_by_journey.get(
                occurrence.journey_key, OfficialJourneyEvidence()
            )
            passenger = reports_by_journey.get(occurrence.journey_key, ())
            resolution = resolve_journey(
                JourneyEvidence(
                    journey_key=occurrence.journey_key,
                    scheduled_at=occurrence.scheduled_at,
                    route_id=occurrence.route_id,
                    route_label=occurrence.route_label,
                    operator_id=occurrence.operator_id,
                    operator_name=occurrence.operator_name,
                    mode=occurrence.mode,
                    direction_id=occurrence.direction_id,
                    official=official,
                    passenger_reports=passenger,
                )
            )
            counts[resolution.outcome.value] += 1
            resolutions.append(resolution)
        revisions = self.outcome_store.save_many(tuple(resolutions), resolved_at=resolved_at)
        if isinstance(self.report_store, ReportStore):
            self.report_store.reconcile_official_reputation(
                tuple(resolutions),
                resolved_at=resolved_at,
            )
        return AccountabilityRun(
            window_start=start,
            window_end=end,
            scheduled_count=len(occurrences),
            closed_count=len(closed),
            revision_count=revisions,
            outcome_counts=dict(counts),
        )


def _row_to_resolution(row: sqlite3.Row) -> JourneyResolution:
    evidence = json.loads(row["evidence_json"])
    return JourneyResolution(
        journey_key=row["journey_key"],
        scheduled_at=datetime.fromisoformat(row["scheduled_at"]),
        route_id=row["route_id"],
        route_label=row["route_label"],
        operator_id=row["operator_id"],
        operator_name=row["operator_name"],
        mode=row["mode"],
        outcome=ResolvedOutcome(row["outcome"]),
        confidence=row["confidence"],
        actual_delay_seconds=row["actual_delay_seconds"],
        reason_code=row["reason_code"],
        evidence_summary=evidence["summary"],
        evidence_references={
            key: tuple(values) for key, values in evidence["references"].items()
        },
        direction_id=row["direction_id"],
    )


def _resolution_values(
    resolution: JourneyResolution, resolved_at: datetime
) -> tuple[object, ...]:
    evidence_json = json.dumps(
        {
            "summary": resolution.evidence_summary,
            "references": resolution.evidence_references,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    evidence_hash = hashlib.sha256(evidence_json.encode()).hexdigest()
    return (
        resolution.journey_key,
        _iso(resolution.scheduled_at),
        resolution.route_id,
        resolution.route_label,
        resolution.operator_id,
        resolution.operator_name,
        resolution.mode,
        resolution.direction_id,
        resolution.outcome.value,
        resolution.confidence,
        resolution.actual_delay_seconds,
        resolution.reason_code,
        evidence_json,
        evidence_hash,
        RESOLVER_VERSION,
        _iso(resolved_at),
    )


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _iso(value: datetime) -> str:
    return _aware_utc(value).isoformat()
