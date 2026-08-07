import hashlib
import hmac
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from cryptography.fernet import Fernet

from .models import JourneyAlertReceipt, JourneyAlertSubmission
from .schedule_index import JourneyPointContext
from .sqlite_runtime import sqlite_connection


class AlertStoreError(RuntimeError):
    pass


class AlertLimitError(AlertStoreError):
    pass


@dataclass(frozen=True)
class DueJourneyAlert:
    id: str
    push_token: str
    journey_point_id: str
    route_label: str
    stop_name: str
    headsign: str | None
    scheduled_at: datetime
    delivery_attempt_count: int = 0


@dataclass(frozen=True)
class DuePushReceipt:
    ticket_id: str
    alert_id: str
    receipt_expires_at: datetime
    attempt_count: int


class AlertStore:
    def __init__(
        self,
        path: str | Path,
        *,
        actor_hash_key: str,
        push_token_encryption_key: str,
        maximum_active_alerts: int = 20,
        record_retention_days: int = 7,
    ) -> None:
        if len(actor_hash_key) < 32:
            raise ValueError("Alert actor hash key must contain at least 32 characters")
        self.actor_hash_key = actor_hash_key.encode()
        self.fernet = Fernet(push_token_encryption_key.encode())
        self.maximum_active_alerts = maximum_active_alerts
        if record_retention_days not in range(1, 31):
            raise ValueError("Alert record retention must be between one and 30 days")
        self.record_retention_days = record_retention_days
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def subscribe(
        self,
        submission: JourneyAlertSubmission,
        context: JourneyPointContext,
        *,
        actor_token: str,
        received_at: datetime,
    ) -> JourneyAlertReceipt:
        actor_hash = self._hash_actor(actor_token)
        scheduled = _aware_utc(context.scheduled_at)
        now = _aware_utc(received_at)
        if scheduled <= now:
            raise AlertStoreError("Journey alert must target a future scheduled stop")
        if scheduled > now + timedelta(days=7):
            raise AlertStoreError("Journey alerts may be scheduled at most seven days ahead")
        send_at = max(now, scheduled - timedelta(minutes=submission.leadMinutes))
        encrypted_token = self.fernet.encrypt(submission.pushToken.encode())
        token_hash = hmac.new(
            self.actor_hash_key,
            submission.pushToken.encode(),
            hashlib.sha256,
        ).hexdigest()
        alert_id = str(uuid4())
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute(
                """
                SELECT id FROM journey_alerts
                WHERE actor_hash = ? AND journey_point_id = ?
                """,
                (actor_hash, submission.journeyPointId),
            ).fetchone()
            if existing is None:
                active_count = connection.execute(
                    """
                    SELECT COUNT(*) FROM journey_alerts
                    WHERE actor_hash = ? AND status = 'pending' AND scheduled_at > ?
                    """,
                    (actor_hash, _iso(now)),
                ).fetchone()[0]
                if active_count >= self.maximum_active_alerts:
                    raise AlertLimitError("Too many active journey alerts")
            connection.execute(
                """
                INSERT INTO journey_alerts(
                  id, actor_hash, journey_point_id, route_label, stop_name, headsign,
                  scheduled_at, send_at, lead_minutes, push_token_ciphertext,
                  push_token_hash, status, delivery_attempt_count, next_attempt_at,
                  created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', 0, NULL, ?, ?)
                ON CONFLICT(actor_hash, journey_point_id) DO UPDATE SET
                  route_label = excluded.route_label,
                  stop_name = excluded.stop_name,
                  headsign = excluded.headsign,
                  scheduled_at = excluded.scheduled_at,
                  send_at = excluded.send_at,
                  lead_minutes = excluded.lead_minutes,
                  push_token_ciphertext = excluded.push_token_ciphertext,
                  push_token_hash = excluded.push_token_hash,
                  status = 'pending',
                  delivery_attempt_count = 0,
                  next_attempt_at = NULL,
                  failure_code = NULL,
                  updated_at = excluded.updated_at
                """,
                (
                    alert_id,
                    actor_hash,
                    submission.journeyPointId,
                    context.route_label or "—",
                    context.stop_name or context.stop_id,
                    context.headsign,
                    _iso(scheduled),
                    _iso(send_at),
                    submission.leadMinutes,
                    encrypted_token,
                    token_hash,
                    _iso(now),
                    _iso(now),
                ),
            )
            row = connection.execute(
                "SELECT id FROM journey_alerts WHERE actor_hash = ? AND journey_point_id = ?",
                (actor_hash, submission.journeyPointId),
            ).fetchone()
        return JourneyAlertReceipt(
            id=row[0],
            accepted=True,
            scheduledFor=send_at,
            message="ההתראה נשמרה ותישלח לפני ההגעה המתוכננת",
        )

    def due(self, *, now: datetime, limit: int = 100) -> tuple[DueJourneyAlert, ...]:
        instant = _aware_utc(now)
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT id, push_token_ciphertext, journey_point_id, route_label,
                       stop_name, headsign, scheduled_at, delivery_attempt_count
                FROM journey_alerts
                WHERE status = 'pending'
                  AND COALESCE(next_attempt_at, send_at) <= ?
                  AND scheduled_at > ?
                ORDER BY COALESCE(next_attempt_at, send_at) LIMIT ?
                """,
                (_iso(instant), _iso(instant - timedelta(minutes=30)), limit),
            ).fetchall()
        return tuple(
            DueJourneyAlert(
                id=row[0],
                push_token=self.fernet.decrypt(row[1]).decode(),
                journey_point_id=row[2],
                route_label=row[3],
                stop_name=row[4],
                headsign=row[5],
                scheduled_at=_parse_iso(row[6]),
                delivery_attempt_count=row[7],
            )
            for row in rows
        )

    def mark_sent(self, alert_id: str, *, sent_at: datetime) -> None:
        self._mark(alert_id, "sent", sent_at, None)

    def record_push_accepted(
        self,
        alert_id: str,
        ticket_id: str,
        *,
        accepted_at: datetime,
    ) -> None:
        ticket = ticket_id.strip()
        if not ticket or len(ticket) > 200:
            raise ValueError("Expo push ticket identifier is invalid")
        instant = _aware_utc(accepted_at)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            updated = connection.execute(
                """
                UPDATE journey_alerts SET status = 'sent', failure_code = NULL,
                                          next_attempt_at = NULL,
                                          push_token_ciphertext = X'', updated_at = ?
                WHERE id = ? AND status = 'pending'
                """,
                (_iso(instant), alert_id),
            )
            if updated.rowcount != 1:
                raise AlertStoreError("Journey alert is no longer pending")
            connection.execute(
                """
                INSERT INTO push_delivery_receipts(
                  ticket_id, alert_id, status, accepted_at, receipt_due_at,
                  receipt_expires_at, attempt_count, updated_at
                ) VALUES (?, ?, 'pending', ?, ?, ?, 0, ?)
                ON CONFLICT(ticket_id) DO NOTHING
                """,
                (
                    ticket,
                    alert_id,
                    _iso(instant),
                    _iso(instant + timedelta(minutes=15)),
                    _iso(instant + timedelta(hours=23)),
                    _iso(instant),
                ),
            )

    def due_push_receipts(
        self,
        *,
        now: datetime,
        limit: int = 1000,
    ) -> tuple[DuePushReceipt, ...]:
        if limit not in range(1, 1001):
            raise ValueError("Expo receipt batches must contain between one and 1000 tickets")
        instant = _aware_utc(now)
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT ticket_id, alert_id, receipt_expires_at, attempt_count
                FROM push_delivery_receipts
                WHERE status = 'pending' AND receipt_due_at <= ?
                ORDER BY receipt_due_at LIMIT ?
                """,
                (_iso(instant), limit),
            ).fetchall()
        return tuple(
            DuePushReceipt(
                ticket_id=row[0],
                alert_id=row[1],
                receipt_expires_at=_parse_iso(row[2]),
                attempt_count=row[3],
            )
            for row in rows
        )

    def resolve_push_receipt(
        self,
        ticket_id: str,
        *,
        status: str,
        checked_at: datetime,
        error_code: str | None = None,
    ) -> int:
        if status not in {"provider_accepted", "provider_rejected", "missing"}:
            raise ValueError("Unknown Expo receipt resolution status")
        instant = _aware_utc(checked_at)
        code = _sanitize_code(error_code) if error_code else None
        invalidated = 0
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT alert_id FROM push_delivery_receipts WHERE ticket_id = ?",
                (ticket_id,),
            ).fetchone()
            if row is None:
                return 0
            connection.execute(
                """
                UPDATE push_delivery_receipts SET
                  status = ?, attempt_count = attempt_count + 1,
                  last_checked_at = ?, error_code = ?, resolved_at = ?, updated_at = ?
                WHERE ticket_id = ? AND status = 'pending'
                """,
                (
                    status,
                    _iso(instant),
                    code,
                    _iso(instant),
                    _iso(instant),
                    ticket_id,
                ),
            )
            if code == "DeviceNotRegistered":
                token_row = connection.execute(
                    "SELECT push_token_hash FROM journey_alerts WHERE id = ?",
                    (row[0],),
                ).fetchone()
                if token_row is not None and token_row[0]:
                    cursor = connection.execute(
                        """
                        UPDATE journey_alerts SET status = 'failed', failure_code = ?,
                                                  push_token_ciphertext = X'', updated_at = ?
                        WHERE push_token_hash = ? AND status = 'pending'
                        """,
                        (code, _iso(instant), token_row[0]),
                    )
                    invalidated = cursor.rowcount
        return invalidated

    def defer_push_receipt(
        self,
        ticket_id: str,
        *,
        checked_at: datetime,
        next_check_at: datetime,
        error_code: str | None = None,
    ) -> None:
        instant = _aware_utc(checked_at)
        next_check = _aware_utc(next_check_at)
        if next_check <= instant:
            raise ValueError("The next Expo receipt check must be in the future")
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE push_delivery_receipts SET
                  attempt_count = attempt_count + 1, last_checked_at = ?,
                  receipt_due_at = ?, error_code = ?, updated_at = ?
                WHERE ticket_id = ? AND status = 'pending'
                """,
                (
                    _iso(instant),
                    _iso(next_check),
                    _sanitize_code(error_code) if error_code else None,
                    _iso(instant),
                    ticket_id,
                ),
            )

    def purge_expired(self, *, now: datetime) -> tuple[int, int]:
        instant = _aware_utc(now)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            alerts = connection.execute(
                "DELETE FROM journey_alerts WHERE scheduled_at < ?",
                (_iso(instant - timedelta(days=self.record_retention_days)),),
            ).rowcount
            receipts = connection.execute(
                """
                DELETE FROM push_delivery_receipts
                WHERE resolved_at IS NOT NULL AND resolved_at < ?
                """,
                (_iso(instant - timedelta(days=30)),),
            ).rowcount
        return alerts, receipts

    def defer_delivery(
        self,
        alert_id: str,
        *,
        attempted_at: datetime,
        next_attempt_at: datetime,
        failure_code: str,
    ) -> None:
        instant = _aware_utc(attempted_at)
        next_attempt = _aware_utc(next_attempt_at)
        if next_attempt <= instant:
            raise ValueError("The next push delivery attempt must be in the future")
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE journey_alerts SET
                  delivery_attempt_count = delivery_attempt_count + 1,
                  next_attempt_at = ?, failure_code = ?, updated_at = ?
                WHERE id = ? AND status = 'pending'
                """,
                (
                    _iso(next_attempt),
                    _sanitize_code(failure_code),
                    _iso(instant),
                    alert_id,
                ),
            )

    def expire_delivery_windows(self, *, now: datetime) -> int:
        instant = _aware_utc(now)
        with self._connect() as connection:
            return connection.execute(
                """
                UPDATE journey_alerts SET status = 'failed',
                  failure_code = 'DeliveryWindowExpired', push_token_ciphertext = X'',
                  next_attempt_at = NULL, updated_at = ?
                WHERE status = 'pending' AND scheduled_at <= ?
                """,
                (_iso(instant), _iso(instant - timedelta(minutes=30))),
            ).rowcount

    def mark_failed(
        self,
        alert_id: str,
        *,
        failed_at: datetime,
        failure_code: str,
    ) -> int:
        instant = _aware_utc(failed_at)
        code = _sanitize_code(failure_code)
        invalidated = 0
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT push_token_hash FROM journey_alerts WHERE id = ?",
                (alert_id,),
            ).fetchone()
            connection.execute(
                """
                UPDATE journey_alerts SET status = 'failed', failure_code = ?,
                                          next_attempt_at = NULL,
                                          push_token_ciphertext = X'', updated_at = ?
                WHERE id = ? AND status = 'pending'
                """,
                (code, _iso(instant), alert_id),
            )
            if code == "DeviceNotRegistered" and row is not None and row[0]:
                cursor = connection.execute(
                    """
                    UPDATE journey_alerts SET status = 'failed', failure_code = ?,
                                              next_attempt_at = NULL,
                                              push_token_ciphertext = X'', updated_at = ?
                    WHERE push_token_hash = ? AND status = 'pending'
                    """,
                    (code, _iso(instant), row[0]),
                )
                invalidated = cursor.rowcount
        return invalidated

    def _mark(
        self, alert_id: str, status: str, instant: datetime, failure_code: str | None
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE journey_alerts SET status = ?, failure_code = ?,
                                          next_attempt_at = NULL,
                                          push_token_ciphertext = X'', updated_at = ?
                WHERE id = ? AND status = 'pending'
                """,
                (status, failure_code, _iso(instant), alert_id),
            )

    def _hash_actor(self, actor_token: str) -> str:
        if not 32 <= len(actor_token) <= 256:
            raise ValueError("Alert actor token must contain 32 to 256 characters")
        return hmac.new(self.actor_hash_key, actor_token.encode(), hashlib.sha256).hexdigest()

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS journey_alerts(
                  id TEXT PRIMARY KEY,
                  actor_hash TEXT NOT NULL,
                  journey_point_id TEXT NOT NULL,
                  route_label TEXT NOT NULL,
                  stop_name TEXT NOT NULL,
                  headsign TEXT,
                  scheduled_at TEXT NOT NULL,
                  send_at TEXT NOT NULL,
                  lead_minutes INTEGER NOT NULL,
                  push_token_ciphertext BLOB NOT NULL,
                  push_token_hash TEXT,
                  status TEXT NOT NULL CHECK(status IN ('pending', 'sent', 'failed')),
                  delivery_attempt_count INTEGER NOT NULL DEFAULT 0,
                  next_attempt_at TEXT,
                  failure_code TEXT,
                  created_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL,
                  UNIQUE(actor_hash, journey_point_id)
                );
                CREATE INDEX IF NOT EXISTS journey_alerts_due_idx
                  ON journey_alerts(status, send_at);
                CREATE TABLE IF NOT EXISTS push_delivery_receipts(
                  ticket_id TEXT PRIMARY KEY,
                  alert_id TEXT NOT NULL,
                  status TEXT NOT NULL CHECK(status IN (
                    'pending','provider_accepted','provider_rejected','missing'
                  )),
                  accepted_at TEXT NOT NULL,
                  receipt_due_at TEXT NOT NULL,
                  receipt_expires_at TEXT NOT NULL,
                  attempt_count INTEGER NOT NULL DEFAULT 0,
                  last_checked_at TEXT,
                  error_code TEXT,
                  resolved_at TEXT,
                  updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS push_delivery_receipts_due_idx
                  ON push_delivery_receipts(status, receipt_due_at);
                """
            )
            columns = {
                row[1] for row in connection.execute("PRAGMA table_info(journey_alerts)")
            }
            if "push_token_hash" not in columns:
                connection.execute("ALTER TABLE journey_alerts ADD COLUMN push_token_hash TEXT")
            if "delivery_attempt_count" not in columns:
                connection.execute(
                    "ALTER TABLE journey_alerts ADD COLUMN "
                    "delivery_attempt_count INTEGER NOT NULL DEFAULT 0"
                )
            if "next_attempt_at" not in columns:
                connection.execute("ALTER TABLE journey_alerts ADD COLUMN next_attempt_at TEXT")
            connection.execute(
                "CREATE INDEX IF NOT EXISTS journey_alerts_push_token_idx "
                "ON journey_alerts(push_token_hash, status)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS journey_alerts_retry_idx "
                "ON journey_alerts(status, next_attempt_at, send_at)"
            )

    def _connect(self):
        return sqlite_connection(self.path, timeout=10)


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _iso(value: datetime) -> str:
    return _aware_utc(value).isoformat()


def _parse_iso(value: str) -> datetime:
    return _aware_utc(datetime.fromisoformat(value))


def _sanitize_code(value: str) -> str:
    sanitized = "".join(
        character if character.isalnum() or character in "_.-" else "_"
        for character in value
    )[:80]
    return sanitized or "UnknownError"
