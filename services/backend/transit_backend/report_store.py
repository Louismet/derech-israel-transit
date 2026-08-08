import hashlib
import hmac
import json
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
from .outcomes import JourneyResolution, PassengerReportEvidence
from .reporting import ReportDecision
from .schedule_index import JourneyPointContext
from .sqlite_runtime import sqlite_connection


class ReportStoreError(RuntimeError):
    pass


MINIMUM_REPUTATION_EVENTS = 20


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
    direction_id: int | None = None
    direction_label: str | None = None

    @property
    def independently_corroborated(self) -> bool:
        return self.agreeing_confirmations >= 2 and self.disagreeing_confirmations == 0


@dataclass(frozen=True)
class ActivePassengerReport:
    report_id: str
    journey_point_id: str
    report_type: str
    occurred_at: datetime
    expires_at: datetime
    independent_confirmations: int
    agreement_status: str


@dataclass(frozen=True)
class PassengerEvidenceSummary:
    journey_point_id: str
    report_type: str
    report_count: int
    supporter_count: int
    disagreement_count: int
    occurred_at: datetime
    expires_at: datetime
    agreement_status: str


@dataclass(frozen=True)
class ContributorReputation:
    active_contributions: int
    verified_events: int
    correct_events: int
    incorrect_events: int
    verified_accuracy_percent: float | None
    status: str
    status_label: str
    history_eligible: bool


@dataclass(frozen=True)
class ReportMaintenance:
    attempts_removed: int
    reputation_events_removed: int
    report_actors_unlinked: int
    confirmation_actors_unlinked: int

    @property
    def changed_count(self) -> int:
        return (
            self.attempts_removed
            + self.reputation_events_removed
            + self.report_actors_unlinked
            + self.confirmation_actors_unlinked
        )


class ReportStore:
    def __init__(
        self,
        path: str | Path,
        *,
        actor_hash_key: str,
        maximum_attempts: int = 12,
        rate_window_minutes: int = 10,
        reputation_retention_days: int = 365,
    ) -> None:
        if len(actor_hash_key) < 32:
            raise ValueError("Report actor hash key must contain at least 32 characters")
        if not 30 <= reputation_retention_days <= 730:
            raise ValueError("Reputation retention must be between 30 and 730 days")
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.actor_hash_key = actor_hash_key.encode()
        self.maximum_attempts = maximum_attempts
        self.rate_window_minutes = rate_window_minutes
        self.reputation_retention_days = reputation_retention_days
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
        direction_id = (
            context.direction_id
            if context is not None and context.direction_id in (0, 1)
            else None
        )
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
                  stop_latitude, stop_longitude, direction_id, direction_label
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    direction_id,
                    context.headsign if context and direction_id is not None else None,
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

    def active_reports_for_actor(
        self,
        journey_point_id: str,
        *,
        actor_token: str,
        now: datetime,
        limit: int = 20,
    ) -> tuple[ActivePassengerReport, ...]:
        actor_hash = self.hash_actor_token(actor_token)
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT r.id, r.journey_point_id, r.report_type, r.occurred_at, r.expires_at,
                       COALESCE(SUM(CASE WHEN c.agrees = 1 THEN 1 ELSE 0 END), 0),
                       COALESCE(SUM(CASE WHEN c.agrees = 0 THEN 1 ELSE 0 END), 0)
                FROM reports r
                LEFT JOIN confirmations c ON c.report_id = r.id
                WHERE r.journey_point_id = ?
                  AND r.expires_at > ?
                  AND r.superseded_at IS NULL
                  AND r.eligibility_strength IN ('eligible', 'strong')
                  AND r.actor_hash <> ?
                  AND NOT EXISTS (
                    SELECT 1 FROM confirmations mine
                    WHERE mine.report_id = r.id AND mine.actor_hash = ?
                  )
                GROUP BY r.id
                ORDER BY r.occurred_at DESC
                LIMIT ?
                """,
                (journey_point_id, _iso(now), actor_hash, actor_hash, limit),
            ).fetchall()
        return tuple(_active_passenger_report(row) for row in rows)

    def active_report_candidates_for_actor(
        self,
        journey_point_ids: Iterable[str],
        *,
        actor_token: str,
        now: datetime,
        limit: int = 32,
    ) -> tuple[ActivePassengerReport, ...]:
        """Return at most one personalized confirmation candidate per journey."""
        if not 1 <= limit <= 32:
            raise ValueError("Active report candidate limit must be between 1 and 32")
        point_ids = tuple(dict.fromkeys(journey_point_ids))
        if not point_ids:
            return ()
        actor_hash = self.hash_actor_token(actor_token)
        rows: list[sqlite3.Row] = []
        with self._connect() as connection:
            for chunk in _chunks(point_ids):
                placeholders = ",".join("?" for _ in chunk)
                rows.extend(
                    connection.execute(
                        f"""
                        WITH visible_reports AS (
                          SELECT r.id, r.journey_point_id, r.report_type,
                                 r.occurred_at, r.expires_at,
                                 COALESCE(SUM(CASE WHEN c.agrees = 1 THEN 1 ELSE 0 END), 0)
                                   AS agreeing_confirmations,
                                 COALESCE(SUM(CASE WHEN c.agrees = 0 THEN 1 ELSE 0 END), 0)
                                   AS disagreeing_confirmations,
                                 ROW_NUMBER() OVER (
                                   PARTITION BY r.journey_point_id
                                   ORDER BY r.occurred_at DESC, r.id DESC
                                 ) AS candidate_rank
                          FROM reports r
                          LEFT JOIN confirmations c ON c.report_id = r.id
                          WHERE r.journey_point_id IN ({placeholders})
                            AND r.expires_at > ?
                            AND r.superseded_at IS NULL
                            AND r.eligibility_strength IN ('eligible', 'strong')
                            AND r.actor_hash <> ?
                            AND NOT EXISTS (
                              SELECT 1 FROM confirmations mine
                              WHERE mine.report_id = r.id AND mine.actor_hash = ?
                            )
                          GROUP BY r.id
                        )
                        SELECT id, journey_point_id, report_type, occurred_at, expires_at,
                               agreeing_confirmations, disagreeing_confirmations
                        FROM visible_reports
                        WHERE candidate_rank = 1
                        ORDER BY occurred_at DESC, id DESC
                        LIMIT ?
                        """,
                        (*chunk, _iso(now), actor_hash, actor_hash, limit),
                    ).fetchall()
                )
        return tuple(
            _active_passenger_report(row)
            for row in sorted(rows, key=lambda row: (row[3], row[0]), reverse=True)[:limit]
        )

    def active_evidence_for_journey_points(
        self,
        journey_point_ids: Iterable[str],
        *,
        now: datetime,
    ) -> dict[str, tuple[PassengerEvidenceSummary, ...]]:
        """Aggregate current reports without returning actor or location identifiers."""
        point_ids = tuple(dict.fromkeys(journey_point_ids))
        grouped: dict[str, tuple[PassengerEvidenceSummary, ...]] = {
            point_id: () for point_id in point_ids
        }
        if not point_ids:
            return grouped
        aggregates: dict[tuple[str, str], dict[str, object]] = {}
        with self._connect() as connection:
            for chunk in _chunks(point_ids):
                placeholders = ",".join("?" for _ in chunk)
                rows = connection.execute(
                    f"""
                    SELECT r.journey_point_id, r.id, r.report_type, r.occurred_at,
                           r.expires_at, r.actor_hash, c.actor_hash, c.agrees
                    FROM reports r
                    LEFT JOIN confirmations c ON c.report_id = r.id
                    WHERE r.journey_point_id IN ({placeholders})
                      AND r.expires_at > ?
                      AND r.superseded_at IS NULL
                      AND r.eligibility_strength IN ('eligible', 'strong')
                    ORDER BY r.occurred_at DESC
                    """,
                    (*chunk, _iso(now)),
                ).fetchall()
                for row in rows:
                    key = (row[0], row[2])
                    aggregate = aggregates.setdefault(
                        key,
                        {
                            "report_ids": set(),
                            "supporters": set(),
                            "disagreements": set(),
                            "occurred_at": _parse_iso(row[3]),
                            "expires_at": _parse_iso(row[4]),
                        },
                    )
                    report_ids = aggregate["report_ids"]
                    supporters = aggregate["supporters"]
                    disagreements = aggregate["disagreements"]
                    assert isinstance(report_ids, set)
                    assert isinstance(supporters, set)
                    assert isinstance(disagreements, set)
                    report_ids.add(row[1])
                    supporters.add(row[5])
                    if row[6] is not None:
                        (supporters if row[7] else disagreements).add(row[6])
                    occurred_at = _parse_iso(row[3])
                    expires_at = _parse_iso(row[4])
                    aggregate["occurred_at"] = max(
                        aggregate["occurred_at"], occurred_at
                    )
                    aggregate["expires_at"] = max(
                        aggregate["expires_at"], expires_at
                    )
        mutable_grouped: dict[str, list[PassengerEvidenceSummary]] = {
            point_id: [] for point_id in point_ids
        }
        for (point_id, report_type), aggregate in aggregates.items():
            report_ids = aggregate["report_ids"]
            supporters = aggregate["supporters"]
            disagreements = aggregate["disagreements"]
            occurred_at = aggregate["occurred_at"]
            expires_at = aggregate["expires_at"]
            assert isinstance(report_ids, set)
            assert isinstance(supporters, set)
            assert isinstance(disagreements, set)
            assert isinstance(occurred_at, datetime)
            assert isinstance(expires_at, datetime)
            disagreement_count = len(disagreements)
            agreement_status = (
                "disputed"
                if disagreement_count
                else "supported"
                if len(supporters) >= 3
                else "awaiting"
            )
            mutable_grouped[point_id].append(
                PassengerEvidenceSummary(
                    journey_point_id=point_id,
                    report_type=report_type,
                    report_count=len(report_ids),
                    supporter_count=len(supporters),
                    disagreement_count=disagreement_count,
                    occurred_at=occurred_at,
                    expires_at=expires_at,
                    agreement_status=agreement_status,
                )
            )
        return {
            point_id: tuple(
                sorted(items, key=lambda item: (-item.supporter_count, item.report_type))
            )
            for point_id, items in mutable_grouped.items()
        }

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
                    WITH reputation AS (
                      SELECT actor_hash,
                             SUM(CASE WHEN verdict = 'correct' THEN 1 ELSE 0 END) AS correct,
                             SUM(CASE WHEN verdict = 'incorrect' THEN 1 ELSE 0 END) AS incorrect
                      FROM contributor_reputation_events GROUP BY actor_hash
                    )
                    SELECT r.journey_key, r.id, r.report_type,
                           COALESCE(SUM(CASE WHEN c.agrees = 1 THEN 1 ELSE 0 END), 0),
                           COALESCE(SUM(CASE WHEN c.agrees = 0 THEN 1 ELSE 0 END), 0),
                           r.device_attested,
                           COALESCE(SUM(
                             CASE WHEN c.agrees = 1 AND c.device_attested = 1 THEN 1 ELSE 0 END
                           ), 0),
                           COALESCE(SUM(CASE
                             WHEN c.agrees = 1 AND c.device_attested = 1
                              AND COALESCE(cr.correct, 0) + COALESCE(cr.incorrect, 0) >= 20
                              AND 100 * (COALESCE(cr.correct, 0) + 2) >=
                                  85 * (COALESCE(cr.correct, 0) + COALESCE(cr.incorrect, 0) + 4)
                              AND 100 * COALESCE(cr.incorrect, 0) <=
                                  10 * (COALESCE(cr.correct, 0) + COALESCE(cr.incorrect, 0))
                             THEN 1 ELSE 0 END), 0),
                           COALESCE(rr.correct, 0),
                           COALESCE(rr.incorrect, 0)
                    FROM reports r
                    LEFT JOIN confirmations c ON c.report_id = r.id
                    LEFT JOIN reputation cr ON cr.actor_hash = c.actor_hash
                    LEFT JOIN reputation rr ON rr.actor_hash = r.actor_hash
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
                            reporter_device_attested=bool(row[5]),
                            attested_agreeing_confirmations=row[6],
                            trusted_agreeing_confirmations=row[7],
                            reporter_history_eligible=_history_is_eligible(row[8], row[9]),
                        )
                    )
        return {key: tuple(values) for key, values in grouped.items()}

    def issue_evidence(
        self,
        start: datetime,
        end: datetime,
        *,
        route_id: str | None = None,
        direction_id: int | None = None,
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
        direction_filter = ""
        if direction_id is not None:
            direction_filter = "AND r.direction_id = ?"
            parameters.append(direction_id)
        with self._connect() as connection:
            rows = connection.execute(
                f"""
                SELECT r.id, r.journey_point_id, r.journey_key, r.report_type,
                       r.occurred_at, r.stop_id, r.stop_name, r.route_id, r.route_label,
                       r.operator_id, r.operator_name, r.mode,
                       r.stop_latitude, r.stop_longitude, r.direction_id, r.direction_label,
                       COALESCE(SUM(CASE WHEN c.agrees = 1 THEN 1 ELSE 0 END), 0),
                       COALESCE(SUM(CASE WHEN c.agrees = 0 THEN 1 ELSE 0 END), 0)
                FROM reports r LEFT JOIN confirmations c ON c.report_id = r.id
                WHERE r.report_type IN ({placeholders})
                  AND r.occurred_at >= ? AND r.occurred_at < ?
                  AND r.superseded_at IS NULL
                  AND r.eligibility_strength IN ('eligible', 'strong')
                  AND r.stop_id IS NOT NULL AND r.route_id IS NOT NULL
                  {route_filter}
                  {direction_filter}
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
                direction_id=row[14],
                direction_label=row[15],
                agreeing_confirmations=row[16],
                disagreeing_confirmations=row[17],
            )
            for row in rows
        )

    def participating_stop_call_counts(
        self,
        start: datetime,
        end: datetime,
        scopes: Iterable[tuple[str, str, int]],
    ) -> dict[tuple[str, str, int], int]:
        """Count distinct official journey-points with any eligible passenger report."""
        requested = tuple(dict.fromkeys(scopes))
        if not requested:
            return {}
        if len(requested) > 100:
            raise ValueError("Passenger participation counts are limited to 100 scopes")
        if any(
            not route_id or not stop_id or direction_id not in (0, 1)
            for route_id, stop_id, direction_id in requested
        ):
            raise ValueError("Participation scopes require route, stop, and GTFS direction")
        route_ids = tuple(sorted({scope[0] for scope in requested}))
        stop_ids = tuple(sorted({scope[1] for scope in requested}))
        direction_ids = tuple(sorted({scope[2] for scope in requested}))
        route_placeholders = ",".join("?" for _ in route_ids)
        stop_placeholders = ",".join("?" for _ in stop_ids)
        direction_placeholders = ",".join("?" for _ in direction_ids)
        requested_set = set(requested)
        counts = {scope: 0 for scope in requested}
        with self._connect() as connection:
            rows = connection.execute(
                f"""
                SELECT route_id, stop_id, direction_id,
                       COUNT(DISTINCT journey_point_id)
                FROM reports
                WHERE occurred_at >= ? AND occurred_at < ?
                  AND superseded_at IS NULL
                  AND eligibility_strength IN ('eligible', 'strong')
                  AND route_id IN ({route_placeholders})
                  AND stop_id IN ({stop_placeholders})
                  AND direction_id IN ({direction_placeholders})
                GROUP BY route_id, stop_id, direction_id
                """,
                (
                    _iso(start),
                    _iso(end),
                    *route_ids,
                    *stop_ids,
                    *direction_ids,
                ),
            ).fetchall()
        for row in rows:
            scope = (row[0], row[1], row[2])
            if scope in requested_set:
                counts[scope] = row[3]
        return counts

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
            report_strength = (
                "strong" if self._report_is_strong(connection, report_id) else "eligible"
            )
        return ReportConfirmationReceipt(
            id=confirmation_id,
            accepted=True,
            message="האישור נשמר כראיה עצמאית נוספת",
            independentConfirmations=count,
            reportStrength=report_strength,
        )

    def _report_is_strong(self, connection: sqlite3.Connection, report_id: str) -> bool:
        row = connection.execute(
            """
            WITH reputation AS (
              SELECT actor_hash,
                     SUM(CASE WHEN verdict = 'correct' THEN 1 ELSE 0 END) AS correct,
                     SUM(CASE WHEN verdict = 'incorrect' THEN 1 ELSE 0 END) AS incorrect
              FROM contributor_reputation_events GROUP BY actor_hash
            )
            SELECT r.device_attested,
                   COALESCE(SUM(
                     CASE WHEN c.agrees = 1 AND c.device_attested = 1 THEN 1 ELSE 0 END
                   ), 0),
                   COALESCE(SUM(CASE WHEN c.agrees = 0 THEN 1 ELSE 0 END), 0),
                   COALESCE(SUM(CASE
                     WHEN c.agrees = 1 AND c.device_attested = 1
                      AND COALESCE(cr.correct, 0) + COALESCE(cr.incorrect, 0) >= 20
                      AND 100 * (COALESCE(cr.correct, 0) + 2) >=
                          85 * (COALESCE(cr.correct, 0) + COALESCE(cr.incorrect, 0) + 4)
                      AND 100 * COALESCE(cr.incorrect, 0) <=
                          10 * (COALESCE(cr.correct, 0) + COALESCE(cr.incorrect, 0))
                     THEN 1 ELSE 0 END), 0),
                   COALESCE(rr.correct, 0),
                   COALESCE(rr.incorrect, 0)
            FROM reports r LEFT JOIN confirmations c ON c.report_id = r.id
            LEFT JOIN reputation cr ON cr.actor_hash = c.actor_hash
            LEFT JOIN reputation rr ON rr.actor_hash = r.actor_hash
            WHERE r.id = ? GROUP BY r.id
            """,
            (report_id,),
        ).fetchone()
        return bool(
            row
            and row[0]
            and row[1] >= 2
            and row[2] == 0
            and row[3] >= 2
            and _history_is_eligible(row[4], row[5])
        )

    def hash_actor_token(self, actor_token: str) -> str:
        if not 32 <= len(actor_token) <= 256:
            raise ValueError("Report actor token must contain 32 to 256 characters")
        return hmac.new(self.actor_hash_key, actor_token.encode(), hashlib.sha256).hexdigest()

    def contributor_reputation(
        self,
        actor_token: str,
        *,
        now: datetime | None = None,
    ) -> ContributorReputation:
        actor_hash = self.hash_actor_token(actor_token)
        instant = _aware_utc(now or datetime.now(UTC))
        with self._connect() as connection:
            correct, incorrect = connection.execute(
                """
                SELECT
                  COALESCE(SUM(CASE WHEN verdict = 'correct' THEN 1 ELSE 0 END), 0),
                  COALESCE(SUM(CASE WHEN verdict = 'incorrect' THEN 1 ELSE 0 END), 0)
                FROM contributor_reputation_events WHERE actor_hash = ?
                """,
                (actor_hash,),
            ).fetchone()
            active_contributions = connection.execute(
                """
                SELECT COUNT(*) FROM (
                  SELECT COALESCE(journey_key, journey_point_id) AS contribution_key
                  FROM reports
                  WHERE actor_hash = ? AND expires_at > ? AND superseded_at IS NULL
                  UNION
                  SELECT COALESCE(r.journey_key, r.journey_point_id) AS contribution_key
                  FROM confirmations c JOIN reports r ON r.id = c.report_id
                  WHERE c.actor_hash = ? AND r.expires_at > ? AND r.superseded_at IS NULL
                )
                """,
                (actor_hash, _iso(instant), actor_hash, _iso(instant)),
            ).fetchone()[0]
        total = correct + incorrect
        accuracy = round(correct / total * 100, 1) if total else None
        posterior_accuracy = (correct + 2) / (total + 4)
        history_eligible = _history_is_eligible(correct, incorrect)
        if total < 10:
            status, label = "learning", "היסטוריה בבנייה"
        elif posterior_accuracy >= 0.80:
            status, label = "reliable", "התאמה גבוהה לראיות רשמיות"
        else:
            status, label = "mixed", "היסטוריה מעורבת"
        return ContributorReputation(
            active_contributions=active_contributions,
            verified_events=total,
            correct_events=correct,
            incorrect_events=incorrect,
            verified_accuracy_percent=accuracy,
            status=status,
            status_label=label,
            history_eligible=history_eligible,
        )

    def maintain(self, *, now: datetime) -> ReportMaintenance:
        """Remove short-lived abuse data and unlink actors after the reputation window."""
        instant = _aware_utc(now)
        actor_link_cutoff = _iso(
            instant - timedelta(days=self.reputation_retention_days)
        )
        attempt_cutoff = _iso(instant - timedelta(days=1))
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            attempts = connection.execute(
                "DELETE FROM actor_attempts WHERE attempted_at < ?",
                (attempt_cutoff,),
            ).rowcount
            reputation = connection.execute(
                "DELETE FROM contributor_reputation_events WHERE resolved_at < ?",
                (actor_link_cutoff,),
            ).rowcount
            reports = connection.execute(
                """
                UPDATE reports SET actor_hash = 'retired:report:' || id
                WHERE received_at < ? AND actor_hash NOT LIKE 'retired:%'
                """,
                (actor_link_cutoff,),
            ).rowcount
            confirmations = connection.execute(
                """
                UPDATE confirmations SET actor_hash = 'retired:confirmation:' || id
                WHERE confirmed_at < ? AND actor_hash NOT LIKE 'retired:%'
                """,
                (actor_link_cutoff,),
            ).rowcount
        return ReportMaintenance(
            attempts_removed=attempts,
            reputation_events_removed=reputation,
            report_actors_unlinked=reports,
            confirmation_actors_unlinked=confirmations,
        )

    def reconcile_official_reputation(
        self,
        resolutions: Iterable[JourneyResolution],
        *,
        resolved_at: datetime,
    ) -> None:
        instant = _aware_utc(resolved_at)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                "DELETE FROM contributor_reputation_events WHERE resolved_at < ?",
                (_iso(instant - timedelta(days=self.reputation_retention_days)),),
            )
            for resolution in resolutions:
                if resolution.reason_code == "official_conflict":
                    connection.execute(
                        "DELETE FROM contributor_reputation_events WHERE journey_key = ?",
                        (resolution.journey_key,),
                    )
                    continue
                truth = _official_report_truth(resolution)
                if truth is None:
                    continue
                verdicts: dict[str, list[bool]] = {}
                references: dict[str, set[str]] = {}
                reports = connection.execute(
                    """
                    SELECT id, actor_hash, report_type FROM reports
                    WHERE journey_key = ? AND report_type IN ('arrived','did_not_arrive')
                      AND superseded_at IS NULL
                    """,
                    (resolution.journey_key,),
                ).fetchall()
                report_truth: dict[str, bool] = {}
                for report_id, actor_hash, report_type in reports:
                    correct = report_type == truth
                    report_truth[report_id] = correct
                    verdicts.setdefault(actor_hash, []).append(correct)
                    references.setdefault(actor_hash, set()).add(f"report:{report_id}")
                confirmations = connection.execute(
                    """
                    SELECT c.id, c.actor_hash, c.agrees, c.report_id
                    FROM confirmations c JOIN reports r ON r.id = c.report_id
                    WHERE r.journey_key = ? AND r.report_type IN ('arrived','did_not_arrive')
                      AND r.superseded_at IS NULL
                    """,
                    (resolution.journey_key,),
                ).fetchall()
                for confirmation_id, actor_hash, agrees, report_id in confirmations:
                    report_correct = report_truth[report_id]
                    correct = report_correct if agrees else not report_correct
                    verdicts.setdefault(actor_hash, []).append(correct)
                    references.setdefault(actor_hash, set()).add(
                        f"confirmation:{confirmation_id}"
                    )
                for actor_hash, results in verdicts.items():
                    verdict = "correct" if all(results) else "incorrect"
                    subject_refs = json.dumps(
                        sorted(references[actor_hash]),
                        ensure_ascii=False,
                        separators=(",", ":"),
                    )
                    connection.execute(
                        """
                        INSERT INTO contributor_reputation_events(
                          actor_hash, journey_key, verdict, source_reason_code,
                          subject_refs_json, resolved_at
                        ) VALUES (?, ?, ?, ?, ?, ?)
                        ON CONFLICT(actor_hash, journey_key) DO UPDATE SET
                          verdict = excluded.verdict,
                          source_reason_code = excluded.source_reason_code,
                          subject_refs_json = excluded.subject_refs_json,
                          resolved_at = excluded.resolved_at
                        """,
                        (
                            actor_hash,
                            resolution.journey_key,
                            verdict,
                            resolution.reason_code,
                            subject_refs,
                            _iso(instant),
                        ),
                    )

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
                  direction_id INTEGER CHECK(direction_id IN (0,1)),
                  direction_label TEXT,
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
                CREATE TABLE IF NOT EXISTS contributor_reputation_events(
                  actor_hash TEXT NOT NULL,
                  journey_key TEXT NOT NULL,
                  verdict TEXT NOT NULL CHECK(verdict IN ('correct','incorrect')),
                  source_reason_code TEXT NOT NULL CHECK(source_reason_code IN (
                    'official_observation','explicit_official_cancellation'
                  )),
                  subject_refs_json TEXT NOT NULL,
                  resolved_at TEXT NOT NULL,
                  PRIMARY KEY(actor_hash, journey_key)
                );
                CREATE INDEX IF NOT EXISTS contributor_reputation_actor_idx
                  ON contributor_reputation_events(actor_hash, resolved_at DESC);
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
                "direction_id": "INTEGER",
                "direction_label": "TEXT",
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
            connection.execute(
                "CREATE INDEX IF NOT EXISTS reports_issue_direction_idx "
                "ON reports(route_id, direction_id, report_type, occurred_at)"
            )

    def _connect(self):
        return sqlite_connection(
            self.path,
            timeout=10,
            pragmas=("PRAGMA foreign_keys=ON",),
        )


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _iso(value: datetime) -> str:
    return _aware_utc(value).isoformat()


def _parse_iso(value: str) -> datetime:
    return _aware_utc(datetime.fromisoformat(value))


def _active_passenger_report(row: sqlite3.Row) -> ActivePassengerReport:
    agreeing_confirmations = row[5]
    disagreeing_confirmations = row[6]
    return ActivePassengerReport(
        report_id=row[0],
        journey_point_id=row[1],
        report_type=row[2],
        occurred_at=_parse_iso(row[3]),
        expires_at=_parse_iso(row[4]),
        independent_confirmations=agreeing_confirmations,
        agreement_status=(
            "disputed"
            if disagreeing_confirmations
            else "supported"
            if agreeing_confirmations >= 2
            else "awaiting"
        ),
    )


def _journey_key(journey_point_id: str) -> str:
    try:
        journey_key, sequence = journey_point_id.rsplit(":", 1)
        int(sequence)
    except (ValueError, TypeError) as error:
        raise ValueError("Invalid scheduled journey-point identifier") from error
    if not journey_key.startswith("jp:"):
        raise ValueError("Invalid scheduled journey-point identifier")
    return journey_key


def _history_is_eligible(correct: int, incorrect: int) -> bool:
    total = correct + incorrect
    if total < MINIMUM_REPUTATION_EVENTS:
        return False
    posterior_accuracy = (correct + 2) / (total + 4)
    return posterior_accuracy >= 0.85 and incorrect / total <= 0.10


def _official_report_truth(resolution: JourneyResolution) -> str | None:
    if resolution.reason_code == "official_observation":
        return "arrived"
    if resolution.reason_code == "explicit_official_cancellation":
        return "did_not_arrive"
    return None


def _chunks(values: tuple[str, ...], size: int = 500) -> Iterable[tuple[str, ...]]:
    for start in range(0, len(values), size):
        yield values[start : start + size]
