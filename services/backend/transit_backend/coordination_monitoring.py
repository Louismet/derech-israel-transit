import hashlib
import hmac
import json
import math
import sqlite3
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

from .sqlite_runtime import sqlite_connection

ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")
MONITOR_VERSION = "privacy-aggregate-v1"


class CoordinationMonitoringError(RuntimeError):
    pass


@dataclass(frozen=True)
class CoordinationSnapshot:
    window_start: datetime
    window_end: datetime
    hour_of_week: int
    report_count: int
    confirmation_count: int
    actor_count: int
    journey_point_count: int
    attested_actor_count: int
    agreeing_confirmation_count: int
    disagreeing_confirmation_count: int
    top_journey_actor_count: int
    top_journey_point_id: str | None
    repeated_pair_journey_max: int
    reciprocal_pair_count: int
    official_known_events: int
    official_incorrect_events: int
    official_incorrect_share: float | None
    apple_risk_actor_count: int
    apple_risk_p90: int | None
    apple_risk_maximum: int | None
    group_fingerprint: str | None
    baseline_samples: int
    signals: tuple[str, ...]
    status: str
    evaluated_at: datetime


@dataclass(frozen=True)
class MonitoringMaintenance:
    snapshots_removed: int
    fingerprints_removed: int


class CoordinationMonitoringStore:
    def __init__(
        self,
        path: str | Path,
        *,
        retention_days: int = 180,
        fingerprint_retention_days: int = 30,
    ) -> None:
        if not 30 <= retention_days <= 730:
            raise ValueError("Coordination snapshot retention must be between 30 and 730 days")
        if not 1 <= fingerprint_retention_days <= min(90, retention_days):
            raise ValueError("Coordination fingerprint retention was invalid")
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.retention_days = retention_days
        self.fingerprint_retention_days = fingerprint_retention_days
        self._initialize()

    def upsert(self, snapshot: CoordinationSnapshot) -> None:
        with sqlite_connection(self.path, timeout=10) as connection:
            connection.execute(
                """
                INSERT INTO coordination_snapshots(
                  window_start, window_end, hour_of_week, report_count,
                  confirmation_count, actor_count, journey_point_count,
                  attested_actor_count, agreeing_confirmation_count,
                  disagreeing_confirmation_count, top_journey_actor_count,
                  top_journey_point_id, repeated_pair_journey_max,
                  reciprocal_pair_count, official_known_events,
                  official_incorrect_events, official_incorrect_share,
                  apple_risk_actor_count, apple_risk_p90, apple_risk_maximum,
                  group_fingerprint, baseline_samples, signals_json, status,
                  monitor_version, evaluated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(window_start) DO UPDATE SET
                  window_end = excluded.window_end,
                  hour_of_week = excluded.hour_of_week,
                  report_count = excluded.report_count,
                  confirmation_count = excluded.confirmation_count,
                  actor_count = excluded.actor_count,
                  journey_point_count = excluded.journey_point_count,
                  attested_actor_count = excluded.attested_actor_count,
                  agreeing_confirmation_count = excluded.agreeing_confirmation_count,
                  disagreeing_confirmation_count = excluded.disagreeing_confirmation_count,
                  top_journey_actor_count = excluded.top_journey_actor_count,
                  top_journey_point_id = excluded.top_journey_point_id,
                  repeated_pair_journey_max = excluded.repeated_pair_journey_max,
                  reciprocal_pair_count = excluded.reciprocal_pair_count,
                  official_known_events = excluded.official_known_events,
                  official_incorrect_events = excluded.official_incorrect_events,
                  official_incorrect_share = excluded.official_incorrect_share,
                  apple_risk_actor_count = excluded.apple_risk_actor_count,
                  apple_risk_p90 = excluded.apple_risk_p90,
                  apple_risk_maximum = excluded.apple_risk_maximum,
                  group_fingerprint = excluded.group_fingerprint,
                  baseline_samples = excluded.baseline_samples,
                  signals_json = excluded.signals_json,
                  status = excluded.status,
                  monitor_version = excluded.monitor_version,
                  evaluated_at = excluded.evaluated_at
                """,
                _snapshot_values(snapshot),
            )

    def history(
        self,
        *,
        hour_of_week: int,
        before: datetime,
        limit: int = 12,
    ) -> tuple[CoordinationSnapshot, ...]:
        if not 1 <= limit <= 52:
            raise ValueError("Coordination baseline limit was invalid")
        with sqlite_connection(self.path, timeout=10, row_factory=sqlite3.Row) as connection:
            rows = connection.execute(
                """
                SELECT * FROM coordination_snapshots
                WHERE hour_of_week = ? AND window_start < ?
                ORDER BY window_start DESC LIMIT ?
                """,
                (hour_of_week, _iso(before), limit),
            ).fetchall()
        return tuple(_snapshot_from_row(row) for row in rows)

    def review_snapshots(self, *, limit: int = 50) -> tuple[CoordinationSnapshot, ...]:
        if not 1 <= limit <= 500:
            raise ValueError("Coordination review limit was invalid")
        with sqlite_connection(self.path, timeout=10, row_factory=sqlite3.Row) as connection:
            rows = connection.execute(
                """
                SELECT * FROM coordination_snapshots WHERE status = 'review'
                ORDER BY window_start DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return tuple(_snapshot_from_row(row) for row in rows)

    def export_rows(
        self,
        *,
        since: datetime,
        limit: int = 5000,
    ) -> list[dict[str, object]]:
        if not 1 <= limit <= 10_000:
            raise ValueError("Coordination export limit was invalid")
        with sqlite_connection(self.path, timeout=10, row_factory=sqlite3.Row) as connection:
            rows = connection.execute(
                """
                SELECT * FROM coordination_snapshots
                WHERE window_end >= ? ORDER BY window_start LIMIT ?
                """,
                (_iso(since), limit),
            ).fetchall()
        return [
            {
                "window_start": row["window_start"],
                "window_end": row["window_end"],
                "hour_of_week": row["hour_of_week"],
                "report_count": row["report_count"],
                "confirmation_count": row["confirmation_count"],
                "actor_count": row["actor_count"],
                "journey_point_count": row["journey_point_count"],
                "attested_actor_count": row["attested_actor_count"],
                "agreeing_confirmation_count": row["agreeing_confirmation_count"],
                "disagreeing_confirmation_count": row[
                    "disagreeing_confirmation_count"
                ],
                "top_journey_actor_count": row["top_journey_actor_count"],
                "top_journey_point_id": row["top_journey_point_id"],
                "repeated_pair_journey_max": row["repeated_pair_journey_max"],
                "reciprocal_pair_count": row["reciprocal_pair_count"],
                "official_known_events": row["official_known_events"],
                "official_incorrect_events": row["official_incorrect_events"],
                "official_incorrect_share": row["official_incorrect_share"],
                "apple_risk_actor_count": row["apple_risk_actor_count"],
                "apple_risk_p90": row["apple_risk_p90"],
                "apple_risk_maximum": row["apple_risk_maximum"],
                "baseline_samples": row["baseline_samples"],
                "signals": json.loads(row["signals_json"]),
                "status": row["status"],
                "monitor_version": row["monitor_version"],
                "evaluated_at": row["evaluated_at"],
            }
            for row in rows
        ]

    def maintain(self, *, now: datetime) -> MonitoringMaintenance:
        instant = _aware_utc(now)
        snapshot_cutoff = instant - timedelta(days=self.retention_days)
        fingerprint_cutoff = instant - timedelta(days=self.fingerprint_retention_days)
        with sqlite_connection(self.path, timeout=10) as connection:
            removed = connection.execute(
                "DELETE FROM coordination_snapshots WHERE window_end < ?",
                (_iso(snapshot_cutoff),),
            ).rowcount
            redacted = connection.execute(
                """
                UPDATE coordination_snapshots SET group_fingerprint = NULL
                WHERE window_end < ? AND group_fingerprint IS NOT NULL
                """,
                (_iso(fingerprint_cutoff),),
            ).rowcount
        return MonitoringMaintenance(
            snapshots_removed=removed,
            fingerprints_removed=redacted,
        )

    def _initialize(self) -> None:
        with sqlite_connection(self.path, timeout=10) as connection:
            connection.executescript(
                """
                PRAGMA journal_mode=WAL;
                PRAGMA synchronous=NORMAL;
                CREATE TABLE IF NOT EXISTS coordination_snapshots(
                  window_start TEXT PRIMARY KEY,
                  window_end TEXT NOT NULL,
                  hour_of_week INTEGER NOT NULL CHECK(hour_of_week BETWEEN 0 AND 167),
                  report_count INTEGER NOT NULL CHECK(report_count >= 0),
                  confirmation_count INTEGER NOT NULL CHECK(confirmation_count >= 0),
                  actor_count INTEGER NOT NULL CHECK(actor_count >= 0),
                  journey_point_count INTEGER NOT NULL CHECK(journey_point_count >= 0),
                  attested_actor_count INTEGER NOT NULL CHECK(attested_actor_count >= 0),
                  agreeing_confirmation_count INTEGER NOT NULL CHECK(agreeing_confirmation_count >= 0),
                  disagreeing_confirmation_count INTEGER NOT NULL CHECK(disagreeing_confirmation_count >= 0),
                  top_journey_actor_count INTEGER NOT NULL CHECK(top_journey_actor_count >= 0),
                  top_journey_point_id TEXT,
                  repeated_pair_journey_max INTEGER NOT NULL CHECK(repeated_pair_journey_max >= 0),
                  reciprocal_pair_count INTEGER NOT NULL CHECK(reciprocal_pair_count >= 0),
                  official_known_events INTEGER NOT NULL CHECK(official_known_events >= 0),
                  official_incorrect_events INTEGER NOT NULL CHECK(official_incorrect_events >= 0),
                  official_incorrect_share REAL,
                  apple_risk_actor_count INTEGER NOT NULL CHECK(apple_risk_actor_count >= 0),
                  apple_risk_p90 INTEGER,
                  apple_risk_maximum INTEGER,
                  group_fingerprint TEXT,
                  baseline_samples INTEGER NOT NULL CHECK(baseline_samples >= 0),
                  signals_json TEXT NOT NULL,
                  status TEXT NOT NULL CHECK(status IN ('learning','normal','observe','review')),
                  monitor_version TEXT NOT NULL,
                  evaluated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS coordination_snapshot_review_idx
                  ON coordination_snapshots(status, window_start DESC);
                CREATE INDEX IF NOT EXISTS coordination_snapshot_baseline_idx
                  ON coordination_snapshots(hour_of_week, window_start DESC);
                """
            )


class CoordinationMonitor:
    def __init__(
        self,
        *,
        report_store_path: str | Path,
        device_integrity_store_path: str | Path | None,
        output_store: CoordinationMonitoringStore,
        fingerprint_key: str,
        minimum_baseline_samples: int = 8,
    ) -> None:
        if len(fingerprint_key) < 32:
            raise ValueError("Coordination fingerprint key must contain at least 32 characters")
        if not 4 <= minimum_baseline_samples <= 26:
            raise ValueError("Coordination baseline samples must be between 4 and 26")
        self.report_store_path = Path(report_store_path)
        self.device_integrity_store_path = (
            Path(device_integrity_store_path) if device_integrity_store_path else None
        )
        self.output_store = output_store
        self.fingerprint_key = fingerprint_key.encode()
        self.minimum_baseline_samples = minimum_baseline_samples

    def evaluate(
        self,
        start: datetime,
        end: datetime,
        *,
        evaluated_at: datetime | None = None,
    ) -> CoordinationSnapshot:
        window_start = _aware_utc(start)
        window_end = _aware_utc(end)
        if window_end <= window_start or window_end - window_start > timedelta(hours=24):
            raise ValueError("Coordination monitoring window was invalid")
        if not self.report_store_path.is_file():
            raise CoordinationMonitoringError("Passenger report store was not available")
        instant = _aware_utc(evaluated_at or datetime.now(UTC))
        reports, confirmations, reputation = self._report_activity(window_start, window_end)

        actors = {
            row[2]
            for row in reports
            if row[2] and not row[2].startswith("retired:")
        }
        actors.update(
            row[3]
            for row in confirmations
            if row[3] and not row[3].startswith("retired:")
        )
        actors.update(
            row[2]
            for row in confirmations
            if row[2] and not row[2].startswith("retired:")
        )
        attested_actors = {row[2] for row in reports if row[4]}
        attested_actors.update(row[2] for row in confirmations if row[5])
        attested_actors.update(row[3] for row in confirmations if row[6])

        journey_actors: dict[str, set[str]] = defaultdict(set)
        for _report_id, journey_point_id, actor_hash, _journey_key, _attested in reports:
            if actor_hash in actors:
                journey_actors[journey_point_id].add(actor_hash)
        pair_journeys: dict[tuple[str, str], set[str]] = defaultdict(set)
        agreeing = 0
        disagreeing = 0
        for (
            _confirmation_id,
            journey_point_id,
            reporter_hash,
            confirmer_hash,
            agrees,
            _report_attested,
            _confirmation_attested,
        ) in confirmations:
            if reporter_hash in actors:
                journey_actors[journey_point_id].add(reporter_hash)
            if confirmer_hash in actors:
                journey_actors[journey_point_id].add(confirmer_hash)
            if agrees:
                agreeing += 1
                if reporter_hash in actors and confirmer_hash in actors:
                    pair_journeys[(reporter_hash, confirmer_hash)].add(journey_point_id)
            else:
                disagreeing += 1

        repeated_pairs = {
            pair: journeys for pair, journeys in pair_journeys.items() if len(journeys) >= 3
        }
        coordinated_actors = {actor for pair in repeated_pairs for actor in pair}
        reciprocal_pairs = {
            tuple(sorted((reporter, confirmer)))
            for reporter, confirmer in repeated_pairs
            if (confirmer, reporter) in repeated_pairs
        }
        top_journey = max(
            journey_actors.items(),
            key=lambda item: (len(item[1]), item[0]),
            default=(None, set()),
        )
        known_reputation = [row for row in reputation if row[0] in actors]
        incorrect = sum(1 for row in known_reputation if row[2] == "incorrect")
        incorrect_share = (
            incorrect / len(known_reputation) if known_reputation else None
        )
        risk_metrics = self._risk_metrics(actors)
        local_start = window_start.astimezone(ISRAEL_TZ)
        hour_of_week = local_start.weekday() * 24 + local_start.hour
        history = self.output_store.history(
            hour_of_week=hour_of_week,
            before=window_start,
            limit=12,
        )
        group_fingerprint = (
            self._group_fingerprint(coordinated_actors)
            if len(coordinated_actors) >= 4
            else None
        )
        preliminary = CoordinationSnapshot(
            window_start=window_start,
            window_end=window_end,
            hour_of_week=hour_of_week,
            report_count=len(reports),
            confirmation_count=len(confirmations),
            actor_count=len(actors),
            journey_point_count=len(journey_actors),
            attested_actor_count=len(attested_actors & actors),
            agreeing_confirmation_count=agreeing,
            disagreeing_confirmation_count=disagreeing,
            top_journey_actor_count=len(top_journey[1]),
            top_journey_point_id=top_journey[0],
            repeated_pair_journey_max=max(
                (len(journeys) for journeys in pair_journeys.values()),
                default=0,
            ),
            reciprocal_pair_count=len(reciprocal_pairs),
            official_known_events=len(known_reputation),
            official_incorrect_events=incorrect,
            official_incorrect_share=incorrect_share,
            apple_risk_actor_count=len(risk_metrics),
            apple_risk_p90=_percentile_90(risk_metrics),
            apple_risk_maximum=max(risk_metrics, default=None),
            group_fingerprint=group_fingerprint,
            baseline_samples=len(history),
            signals=(),
            status="learning",
            evaluated_at=instant,
        )
        signals, status = _evaluate_snapshot(
            preliminary,
            history,
            minimum_baseline_samples=self.minimum_baseline_samples,
        )
        snapshot = replace(preliminary, signals=signals, status=status)
        self.output_store.upsert(snapshot)
        return snapshot

    def _report_activity(
        self,
        start: datetime,
        end: datetime,
    ) -> tuple[list[tuple], list[tuple], list[tuple]]:
        try:
            with sqlite_connection(
                self.report_store_path,
                timeout=10,
                pragmas=("PRAGMA query_only=ON",),
            ) as connection:
                reports = connection.execute(
                    """
                    SELECT id, journey_point_id, actor_hash, journey_key, device_attested
                    FROM reports
                    WHERE received_at >= ? AND received_at < ?
                      AND superseded_at IS NULL
                      AND eligibility_strength IN ('eligible','strong')
                    """,
                    (_iso(start), _iso(end)),
                ).fetchall()
                confirmations = connection.execute(
                    """
                    SELECT c.id, r.journey_point_id, r.actor_hash, c.actor_hash,
                           c.agrees, r.device_attested, c.device_attested
                    FROM confirmations c JOIN reports r ON r.id = c.report_id
                    WHERE c.confirmed_at >= ? AND c.confirmed_at < ?
                      AND r.superseded_at IS NULL
                    """,
                    (_iso(start), _iso(end)),
                ).fetchall()
                reputation = connection.execute(
                    """
                    SELECT DISTINCT e.actor_hash, e.journey_key, e.verdict
                    FROM contributor_reputation_events e
                    JOIN reports r ON r.journey_key = e.journey_key
                    WHERE r.received_at >= ? AND r.received_at < ?
                      AND r.superseded_at IS NULL
                    """,
                    (_iso(start), _iso(end)),
                ).fetchall()
        except sqlite3.DatabaseError as error:
            raise CoordinationMonitoringError(
                "Passenger report monitoring data could not be read"
            ) from error
        return reports, confirmations, reputation

    def _risk_metrics(self, actors: set[str]) -> list[int]:
        path = self.device_integrity_store_path
        if not actors or path is None or not path.is_file():
            return []
        metrics: list[int] = []
        try:
            with sqlite_connection(
                path,
                timeout=10,
                pragmas=("PRAGMA query_only=ON",),
            ) as connection:
                actor_values = sorted(actors)
                for offset in range(0, len(actor_values), 400):
                    chunk = actor_values[offset : offset + 400]
                    placeholders = ",".join("?" for _ in chunk)
                    rows = connection.execute(
                        f"""
                        SELECT MAX(risk_metric) FROM ios_app_attest_keys
                        WHERE revoked_at IS NULL AND risk_metric IS NOT NULL
                          AND actor_hash IN ({placeholders})
                        GROUP BY actor_hash
                        """,
                        chunk,
                    ).fetchall()
                    metrics.extend(int(row[0]) for row in rows if row[0] is not None)
        except sqlite3.DatabaseError as error:
            raise CoordinationMonitoringError(
                "Device integrity monitoring data could not be read"
            ) from error
        return metrics

    def _group_fingerprint(self, actors: set[str]) -> str:
        value = "coordination-group-v1\n" + "\n".join(sorted(actors))
        return hmac.new(self.fingerprint_key, value.encode(), hashlib.sha256).hexdigest()


def _evaluate_snapshot(
    snapshot: CoordinationSnapshot,
    history: tuple[CoordinationSnapshot, ...],
    *,
    minimum_baseline_samples: int,
) -> tuple[tuple[str, ...], str]:
    if len(history) < minimum_baseline_samples:
        return (), "learning"
    signals: list[str] = []
    if (
        snapshot.group_fingerprint is not None
        and snapshot.reciprocal_pair_count >= 2
        and _robust_high(
            snapshot.repeated_pair_journey_max,
            [item.repeated_pair_journey_max for item in history],
            minimum_samples=minimum_baseline_samples,
            absolute_minimum=3,
            minimum_delta=1,
        )
    ):
        signals.append("repeated_reciprocal_confirmations")
    if _robust_high(
        snapshot.top_journey_actor_count,
        [item.top_journey_actor_count for item in history],
        minimum_samples=minimum_baseline_samples,
        absolute_minimum=8,
        minimum_delta=3,
    ):
        signals.append("journey_point_actor_burst")
    historical_incorrect = [
        item.official_incorrect_share
        for item in history
        if item.official_known_events >= 8 and item.official_incorrect_share is not None
    ]
    if (
        snapshot.official_known_events >= 8
        and snapshot.official_incorrect_share is not None
        and snapshot.official_incorrect_share >= 0.75
        and _robust_high(
            snapshot.official_incorrect_share,
            historical_incorrect,
            minimum_samples=minimum_baseline_samples,
            absolute_minimum=0.75,
            minimum_delta=0.25,
        )
    ):
        signals.append("official_contradiction_cluster")
    historical_risk = [
        item.apple_risk_p90
        for item in history
        if item.apple_risk_actor_count >= 4 and item.apple_risk_p90 is not None
    ]
    if (
        snapshot.apple_risk_actor_count >= 4
        and snapshot.apple_risk_p90 is not None
        and _robust_high(
            snapshot.apple_risk_p90,
            historical_risk,
            minimum_samples=minimum_baseline_samples,
            absolute_minimum=0,
            minimum_delta=3,
        )
    ):
        signals.append("apple_key_creation_anomaly")
    if len(signals) >= 2:
        return tuple(signals), "review"
    if signals:
        return tuple(signals), "observe"
    return (), "normal"


def _robust_high(
    value: float,
    history: list[float | int],
    *,
    minimum_samples: int,
    absolute_minimum: float,
    minimum_delta: float,
) -> bool:
    if len(history) < minimum_samples or value < absolute_minimum:
        return False
    center = float(median(history))
    deviation = float(median(abs(item - center) for item in history))
    threshold = center + max(minimum_delta, 6 * deviation)
    return value > threshold


def _percentile_90(values: list[int]) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(0.9 * len(ordered)) - 1)
    return ordered[index]


def _snapshot_values(snapshot: CoordinationSnapshot) -> tuple[object, ...]:
    return (
        _iso(snapshot.window_start),
        _iso(snapshot.window_end),
        snapshot.hour_of_week,
        snapshot.report_count,
        snapshot.confirmation_count,
        snapshot.actor_count,
        snapshot.journey_point_count,
        snapshot.attested_actor_count,
        snapshot.agreeing_confirmation_count,
        snapshot.disagreeing_confirmation_count,
        snapshot.top_journey_actor_count,
        snapshot.top_journey_point_id,
        snapshot.repeated_pair_journey_max,
        snapshot.reciprocal_pair_count,
        snapshot.official_known_events,
        snapshot.official_incorrect_events,
        snapshot.official_incorrect_share,
        snapshot.apple_risk_actor_count,
        snapshot.apple_risk_p90,
        snapshot.apple_risk_maximum,
        snapshot.group_fingerprint,
        snapshot.baseline_samples,
        json.dumps(snapshot.signals, separators=(",", ":")),
        snapshot.status,
        MONITOR_VERSION,
        _iso(snapshot.evaluated_at),
    )


def _snapshot_from_row(row: sqlite3.Row) -> CoordinationSnapshot:
    return CoordinationSnapshot(
        window_start=_parse_iso(row["window_start"]),
        window_end=_parse_iso(row["window_end"]),
        hour_of_week=row["hour_of_week"],
        report_count=row["report_count"],
        confirmation_count=row["confirmation_count"],
        actor_count=row["actor_count"],
        journey_point_count=row["journey_point_count"],
        attested_actor_count=row["attested_actor_count"],
        agreeing_confirmation_count=row["agreeing_confirmation_count"],
        disagreeing_confirmation_count=row["disagreeing_confirmation_count"],
        top_journey_actor_count=row["top_journey_actor_count"],
        top_journey_point_id=row["top_journey_point_id"],
        repeated_pair_journey_max=row["repeated_pair_journey_max"],
        reciprocal_pair_count=row["reciprocal_pair_count"],
        official_known_events=row["official_known_events"],
        official_incorrect_events=row["official_incorrect_events"],
        official_incorrect_share=row["official_incorrect_share"],
        apple_risk_actor_count=row["apple_risk_actor_count"],
        apple_risk_p90=row["apple_risk_p90"],
        apple_risk_maximum=row["apple_risk_maximum"],
        group_fingerprint=row["group_fingerprint"],
        baseline_samples=row["baseline_samples"],
        signals=tuple(json.loads(row["signals_json"])),
        status=row["status"],
        evaluated_at=_parse_iso(row["evaluated_at"]),
    )


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("Timestamp must include a timezone")
    return value.astimezone(UTC)


def _iso(value: datetime) -> str:
    return _aware_utc(value).isoformat()


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value).astimezone(UTC)
