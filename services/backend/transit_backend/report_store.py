import hashlib
import hmac
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from .models import (
    ReportConfirmationReceipt,
    ReportConfirmationSubmission,
    ReportReceipt,
    ReportSubmission,
)
from .outcomes import PassengerReportEvidence
from .reporting import ReportDecision
from .schedule_index import JourneyPointContext


class ReportStoreError(RuntimeError):
    pass


class DuplicateReportError(ReportStoreError):
    pass


class ReportRateLimitError(ReportStoreError):
    pass


class ReportNotFoundError(ReportStoreError):
    pass


class OwnReportConfirmationError(ReportStoreError):
    pass


class DuplicateConfirmationError(ReportStoreError):
    pass


class ExpiredReportError(ReportStoreError):
    pass


@dataclass(frozen=True)
class ReportIssueEvidence:
    report_id: str
    journey_point_id: str
    journey_key: str
    report_type: str
    occurred_at: datetime
    stop_id: str
    stop_name: str
    route_id: str
    route_label: str
    operator_id: str
    operator_name: str
    mode: str
    latitude: float
    longitude: float
    agreeing_confirmations: int
    disagreeing_confirmations: int

    @property
    def independently_corroborated(self) -> bool:
        return self.agreeing_confirmations >= 2 and self.disagreeing_confirmations == 0


class ReportStore:
    def __init__(
        self,
        path: str | Path,
        *,
        actor_hash_key: str,
        maximum_attempts: int = 12,
        rate_window_minutes: int = 10,
    ) -> None:
        if len(actor_hash_key) < 32:
            raise ValueError("Report actor hash key must contain at least 32 characters")
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.actor_hash_key = actor_hash_key.encode()
        self.maximum_attempts = maximum_attempts
        self.rate_window_minutes = rate_window_minutes
        self._initialize()

    def submit(
        self,
        submission: ReportSubmission,
        decision: ReportDecision,
        *,
        actor_token: str,
        received_at: datetime,
        device_attested: bool = False,
        context: JourneyPointContext | None = None,
    ) -> ReportReceipt:
        actor_hash = self.hash_actor_token(actor_token)
        report_id = str(uuid4())
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._record_attempt(connection, actor_hash, received_at)
            if (
                not decision.accepted
                or decision.expires_at is None
                or not decision.proximity_bucket
            ):
                return ReportReceipt(
                    id=report_id,
                    accepted=False,
                    strength=decision.strength,
                    message=decision.message,
                )
            existing = connection.execute(
                "SELECT id FROM reports WHERE journey_point_id = ? AND actor_hash = ?",
                (submission.journeyPointId, actor_hash),
            ).fetchone()
            if existing:
                raise DuplicateReportError("A device may report a journey point only once")
            connection.execute(
                """
                INSERT INTO reports(
                  id, journey_point_id, journey_key, actor_hash, report_type, occurred_at, received_at,
                  expected_at, horizontal_accuracy_meters, proximity_bucket,
                  eligibility_strength, expires_at, device_attested, stop_id, stop_name,
                  route_id, route_label, operator_id, operator_name, mode,
                  stop_latitude, stop_longitude
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report_id,
                    submission.journeyPointId,
                    _journey_key(submission.journeyPointId),
                    actor_hash,
                    submission.type.value,
                    _iso(submission.occurredAt),
                    _iso(received_at),
                    _iso(decision.expected_at),
                    submission.horizontalAccuracyMeters,
                    decision.proximity_bucket,
                    decision.strength,
                    _iso(decision.expires_at),
                    int(device_attested),
                    context.stop_id if context else None,
                    context.stop_name if context else None,
                    context.route_id if context else None,
                    context.route_label if context else None,
                    context.operator_id if context else None,
                    context.operator_name if context else None,
                    context.mode if context else None,
                    context.latitude if context else None,
                    context.longitude if context else None,
                ),
            )
        return ReportReceipt(
            id=report_id,
            accepted=True,
            strength=decision.strength,
            message=decision.message,
            expiresAt=decision.expires_at,
            proximityBucket=decision.proximity_bucket,
        )

    def target_for_confirmation(self, report_id: str) -> dict[str, str]:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT journey_point_id, expires_at FROM reports WHERE id = ?", (report_id,)
            ).fetchone()
        if row is None:
            raise ReportNotFoundError("Passenger report was not found")
        return {"journeyPointId": row[0], "expiresAt": row[1]}

    def evidence_for_journey(self, journey_key: str) -> tuple[PassengerReportEvidence, ...]:
        return self.evidence_for_journeys((journey_key,)).get(journey_key, ())

    def evidence_for_journeys(
        self, journey_keys: Iterable[str]
    ) -> dict[str, tuple[PassengerReportEvidence, ...]]:
        keys = tuple(dict.fromkeys(journey_keys))
        grouped: dict[str, list[PassengerReportEvidence]] = {key: [] for key in keys}
        if not keys:
            return {}
        with self._connect() as connection:
            for chunk in _chunks(keys):
                placeholders = ",".join("?" for _ in chunk)
                rows = connection.execute(
                    f"""
                    SELECT r.journey_key, r.id, r.report_type,
                           COALESCE(SUM(CASE WHEN c.agrees = 1 THEN 1 ELSE 0 END), 0),
                           COALESCE(SUM(CASE WHEN c.agrees = 0 THEN 1 ELSE 0 END), 0)
                    FROM reports r
                    LEFT JOIN confirmations c ON c.report_id = r.id
                    WHERE r.journey_key IN ({placeholders})
                      AND r.superseded_at IS NULL
                      AND r.eligibility_strength IN ('eligible', 'strong')
                    GROUP BY r.journey_key, r.id, r.report_type ORDER BY r.occurred_at
                    """,
                    chunk,
                ).fetchall()
                for row in rows:
                    grouped[row[0]].append(
                        PassengerReportEvidence(
                            report_id=row[1],
                            report_type=row[2],
                            agreeing_confirmations=row[3],
                            disagreeing_confirmations=row[4],
                        )
                    )
        return {key: tuple(values) for key, values in grouped.items()}

    def issue_evidence(
        self,
        start: datetime,
        end: datetime,
        *,
        route_id: str | None = None,
    ) -> tuple[ReportIssueEvidence, ...]:
        issue_types = (
            "passed_without_stopping",
            "completely_full",
            "wrong_prediction",
            "wrong_stop_or_platform",
            "route_changed",
            "accessibility_problem",
        )
        placeholders = ",".join("?" for _ in issue_types)
        route_filter = ""
        parameters: list[object] = [*issue_types, _iso(start), _iso(end)]
        if route_id is not None:
            route_filter = "AND r.route_id = ?"
            parameters.append(route_id)
        with self._connect() as connection:
            rows = connection.execute(
                f"""
                SELECT r.id, r.journey_point_id, r.journey_key, r.report_type,
                       r.occurred_at, r.stop_id, r.stop_name, r.route_id, r.route_label,
                       r.operator_id, r.operator_name, r.mode,
                       r.stop_latitude, r.stop_longitude,
                       COALESCE(SUM(CASE WHEN c.agrees = 1 THEN 1 ELSE 0 END), 0),
                       COALESCE(SUM(CASE WHEN c.agrees = 0 THEN 1 ELSE 0 END), 0)
                FROM reports r LEFT JOIN confirmations c ON c.report_id = r.id
                WHERE r.report_type IN ({placeholders})
                  AND r.occurred_at >= ? AND r.occurred_at < ?
                  AND r.superseded_at IS NULL
                  AND r.eligibility_strength IN ('eligible', 'strong')
                  AND r.stop_id IS NOT NULL AND r.route_id IS NOT NULL
                  {route_filter}
                GROUP BY r.id ORDER BY r.occurred_at
                """,
                parameters,
            ).fetchall()
        return tuple(
            ReportIssueEvidence(
                report_id=row[0],
                journey_point_id=row[1],
                journey_key=row[2],
                report_type=row[3],
                occurred_at=_parse_iso(row[4]),
                stop_id=row[5],
                stop_name=row[6] or row[5],
                route_id=row[7],
                route_label=row[8] or "—",
                operator_id=row[9] or "unknown",
                operator_name=row[10] or "unknown",
                mode=row[11] or "bus",
                latitude=row[12],
                longitude=row[13],
                agreeing_confirmations=row[14],
                disagreeing_confirmations=row[15],
            )
            for row in rows
        )

    def confirm(
        self,
        report_id: str,
        submission: ReportConfirmationSubmission,
        *,
        actor_token: str,
        proximity_bucket: str,
        received_at: datetime,
        device_attested: bool = False,
    ) -> ReportConfirmationReceipt:
        actor_hash = self.hash_actor_token(actor_token)
        confirmation_id = str(uuid4())
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._record_attempt(connection, actor_hash, received_at)
            report = connection.execute(
                "SELECT actor_hash, expires_at FROM reports WHERE id = ?", (report_id,)
            ).fetchone()
            if report is None:
                raise ReportNotFoundError("Passenger report was not found")
            if hmac.compare_digest(report[0], actor_hash):
                raise OwnReportConfirmationError("A reporter cannot confirm their own report")
            if _parse_iso(report[1]) <= _aware_utc(received_at):
                raise ExpiredReportError("Passenger report has expired")
            try:
                connection.execute(
                    """
                    INSERT INTO confirmations(
                      id, report_id, actor_hash, agrees, confirmed_at,
                      horizontal_accuracy_meters, proximity_bucket, device_attested
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        confirmation_id,
                        report_id,
                        actor_hash,
                        int(submission.agrees),
                        _iso(received_at),
                        submission.horizontalAccuracyMeters,
                        proximity_bucket,
                        int(device_attested),
                    ),
                )
            except sqlite3.IntegrityError as error:
                raise DuplicateConfirmationError("A device may confirm a report only once") from error
            count = connection.execute(
                "SELECT COUNT(*) FROM confirmations WHERE report_id = ? AND agrees = 1",
                (report_id,),
            ).fetchone()[0]
        return ReportConfirmationReceipt(
            id=confirmation_id,
            accepted=True,
            message="האישור נשמר כראיה עצמאית נוספת",
            independentConfirmations=count,
            reportStrength="eligible",
        )

    def hash_actor_token(self, actor_token: str) -> str:
        if not 32 <= len(actor_token) <= 256:
            raise ValueError("Report actor token must contain 32 to 256 characters")
        return hmac.new(self.actor_hash_key, actor_token.encode(), hashlib.sha256).hexdigest()

    def _record_attempt(
        self, connection: sqlite3.Connection, actor_hash: str, received_at: datetime
    ) -> None:
        cutoff = _aware_utc(received_at) - timedelta(minutes=self.rate_window_minutes)
        attempts = connection.execute(
            "SELECT COUNT(*) FROM actor_attempts WHERE actor_hash = ? AND attempted_at >= ?",
            (actor_hash, _iso(cutoff)),
        ).fetchone()[0]
        if attempts >= self.maximum_attempts:
            raise ReportRateLimitError("Too many passenger report attempts")
        connection.execute(
            "INSERT INTO actor_attempts(actor_hash, attempted_at) VALUES (?, ?)",
            (actor_hash, _iso(received_at)),
        )
        connection.execute(
            "DELETE FROM actor_attempts WHERE attempted_at < ?",
            (_iso(_aware_utc(received_at) - timedelta(days=1)),),
        )

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                PRAGMA journal_mode=WAL;
                PRAGMA synchronous=NORMAL;
                CREATE TABLE IF NOT EXISTS reports(
                  id TEXT PRIMARY KEY,
                  journey_point_id TEXT NOT NULL,
                  journey_key TEXT,
                  actor_hash TEXT NOT NULL,
                  report_type TEXT NOT NULL,
                  occurred_at TEXT NOT NULL,
                  received_at TEXT NOT NULL,
                  expected_at TEXT NOT NULL,
                  horizontal_accuracy_meters REAL NOT NULL,
                  proximity_bucket TEXT NOT NULL CHECK(proximity_bucket IN ('0-50','51-100','101-250')),
                  eligibility_strength TEXT NOT NULL CHECK(eligibility_strength IN ('weak','eligible','strong')),
                  expires_at TEXT NOT NULL,
                  device_attested INTEGER NOT NULL DEFAULT 0,
                  stop_id TEXT,
                  stop_name TEXT,
                  route_id TEXT,
                  route_label TEXT,
                  operator_id TEXT,
                  operator_name TEXT,
                  mode TEXT,
                  stop_latitude REAL,
                  stop_longitude REAL,
                  superseded_at TEXT,
                  UNIQUE(journey_point_id, actor_hash)
                );
                CREATE INDEX IF NOT EXISTS reports_journey_time_idx
                  ON reports(journey_point_id, occurred_at DESC);
                CREATE TABLE IF NOT EXISTS confirmations(
                  id TEXT PRIMARY KEY,
                  report_id TEXT NOT NULL REFERENCES reports(id) ON DELETE CASCADE,
                  actor_hash TEXT NOT NULL,
                  agrees INTEGER NOT NULL CHECK(agrees IN (0,1)),
                  confirmed_at TEXT NOT NULL,
                  horizontal_accuracy_meters REAL NOT NULL,
                  proximity_bucket TEXT NOT NULL CHECK(proximity_bucket IN ('0-50','51-100','101-250')),
                  device_attested INTEGER NOT NULL DEFAULT 0,
                  UNIQUE(report_id, actor_hash)
                );
                CREATE TABLE IF NOT EXISTS actor_attempts(
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  actor_hash TEXT NOT NULL,
                  attempted_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS actor_attempts_actor_time_idx
                  ON actor_attempts(actor_hash, attempted_at DESC);
                """
            )
            columns = {row[1] for row in connection.execute("PRAGMA table_info(reports)")}
            if "journey_key" not in columns:
                connection.execute("ALTER TABLE reports ADD COLUMN journey_key TEXT")
            context_columns = {
                "stop_id": "TEXT",
                "stop_name": "TEXT",
                "route_id": "TEXT",
                "route_label": "TEXT",
                "operator_id": "TEXT",
                "operator_name": "TEXT",
                "mode": "TEXT",
                "stop_latitude": "REAL",
                "stop_longitude": "REAL",
            }
            for name, column_type in context_columns.items():
                if name not in columns:
                    connection.execute(f"ALTER TABLE reports ADD COLUMN {name} {column_type}")
            rows = connection.execute(
                "SELECT id, journey_point_id FROM reports WHERE journey_key IS NULL"
            ).fetchall()
            connection.executemany(
                "UPDATE reports SET journey_key = ? WHERE id = ?",
                ((_journey_key(point_id), report_id) for report_id, point_id in rows),
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS reports_journey_key_idx ON reports(journey_key)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS reports_issue_time_idx "
                "ON reports(report_type, occurred_at, route_id, stop_id)"
            )

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.execute("PRAGMA foreign_keys=ON")
        return connection


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _iso(value: datetime) -> str:
    return _aware_utc(value).isoformat()


def _parse_iso(value: str) -> datetime:
    return _aware_utc(datetime.fromisoformat(value))


def _journey_key(journey_point_id: str) -> str:
    try:
        journey_key, sequence = journey_point_id.rsplit(":", 1)
        int(sequence)
    except (ValueError, TypeError) as error:
        raise ValueError("Invalid scheduled journey-point identifier") from error
    if not journey_key.startswith("jp:"):
        raise ValueError("Invalid scheduled journey-point identifier")
    return journey_key


def _chunks(values: tuple[str, ...], size: int = 500) -> Iterable[tuple[str, ...]]:
    for start in range(0, len(values), size):
        yield values[start : start + size]
