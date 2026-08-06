import hashlib
import hmac
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from cryptography.fernet import Fernet

from .models import JourneyAlertReceipt, JourneyAlertSubmission
from .schedule_index import JourneyPointContext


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


class AlertStore:
    def __init__(
        self,
        path: str | Path,
        *,
        actor_hash_key: str,
        push_token_encryption_key: str,
        maximum_active_alerts: int = 20,
    ) -> None:
        if len(actor_hash_key) < 32:
            raise ValueError("Alert actor hash key must contain at least 32 characters")
        self.actor_hash_key = actor_hash_key.encode()
        self.fernet = Fernet(push_token_encryption_key.encode())
        self.maximum_active_alerts = maximum_active_alerts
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
                  status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
                ON CONFLICT(actor_hash, journey_point_id) DO UPDATE SET
                  route_label = excluded.route_label,
                  stop_name = excluded.stop_name,
                  headsign = excluded.headsign,
                  scheduled_at = excluded.scheduled_at,
                  send_at = excluded.send_at,
                  lead_minutes = excluded.lead_minutes,
                  push_token_ciphertext = excluded.push_token_ciphertext,
                  status = 'pending',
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
                       stop_name, headsign, scheduled_at
                FROM journey_alerts
                WHERE status = 'pending' AND send_at <= ? AND scheduled_at > ?
                ORDER BY send_at LIMIT ?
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
            )
            for row in rows
        )

    def mark_sent(self, alert_id: str, *, sent_at: datetime) -> None:
        self._mark(alert_id, "sent", sent_at, None)

    def mark_failed(self, alert_id: str, *, failed_at: datetime, failure_code: str) -> None:
        sanitized = "".join(
            character if character.isalnum() or character in "_.-" else "_"
            for character in failure_code
        )[:80]
        self._mark(alert_id, "failed", failed_at, sanitized or "UnknownError")

    def _mark(
        self, alert_id: str, status: str, instant: datetime, failure_code: str | None
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE journey_alerts SET status = ?, failure_code = ?, updated_at = ?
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
                  status TEXT NOT NULL CHECK(status IN ('pending', 'sent', 'failed')),
                  failure_code TEXT,
                  created_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL,
                  UNIQUE(actor_hash, journey_point_id)
                );
                CREATE INDEX IF NOT EXISTS journey_alerts_due_idx
                  ON journey_alerts(status, send_at);
                """
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10)


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _iso(value: datetime) -> str:
    return _aware_utc(value).isoformat()


def _parse_iso(value: str) -> datetime:
    return _aware_utc(datetime.fromisoformat(value))
