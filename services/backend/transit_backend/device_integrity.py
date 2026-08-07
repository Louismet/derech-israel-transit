import base64
import hashlib
import hmac
import sqlite3
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from secrets import token_urlsafe
from typing import Any, Literal
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet, InvalidToken
from google.auth.transport.requests import Request as GoogleAuthRequest
from google.oauth2 import service_account

from .apple_app_attest import (
    AppleAppAttestVerificationError,
    AppleAppAttestVerifier,
    VerifiedAppAttestRegistration,
)
from .models import (
    AndroidDeviceIntegrityProof,
    DeviceIntegrityAction,
    DeviceIntegrityProof,
    IosDeviceIntegrityProof,
    ReportConfirmationSubmission,
    ReportSubmission,
)

PLAY_INTEGRITY_SCOPE = "https://www.googleapis.com/auth/playintegrity"


class DeviceIntegrityError(RuntimeError):
    pass


class DeviceIntegrityRequiredError(DeviceIntegrityError):
    pass


class DeviceIntegrityNotConfiguredError(DeviceIntegrityError):
    pass


class DeviceIntegrityChallengeError(DeviceIntegrityError):
    pass


class DeviceIntegrityRateLimitError(DeviceIntegrityError):
    pass


class DeviceIntegrityVerificationError(DeviceIntegrityError):
    pass


@dataclass(frozen=True)
class IntegrityChallenge:
    id: str
    actor_hash: str
    action: str
    request_binding: str
    challenge: str
    expires_at: datetime


@dataclass(frozen=True)
class PlayIntegrityVerdict:
    app_recognition: str
    device_recognition: tuple[str, ...]
    licensing: str | None
    token_requested_at: datetime


@dataclass(frozen=True)
class IosAppAttestKey:
    key_id_hash: str
    actor_hash: str
    public_key_spki: bytes
    environment: str
    assertion_counter: int
    registered_at: datetime


@dataclass(frozen=True)
class IosAppAttestRegistrationReceipt:
    environment: Literal["development", "production"]
    registered_at: datetime


@dataclass(frozen=True)
class DueIosRiskAssessment:
    key_id_hash: str
    public_key_spki: bytes
    receipt: bytes
    client_data_hash: bytes
    environment: Literal["development", "production"]
    attempt_count: int
    receipt_expires_at: datetime


class DeviceIntegrityStore:
    def __init__(
        self,
        path: str | Path,
        *,
        actor_hash_key: str,
        challenge_ttl_seconds: int = 120,
        maximum_challenges: int = 12,
        rate_window_minutes: int = 10,
    ) -> None:
        if len(actor_hash_key) < 32:
            raise ValueError("Device integrity actor hash key must contain at least 32 characters")
        if not 30 <= challenge_ttl_seconds <= 300:
            raise ValueError("Device integrity challenge TTL must be between 30 and 300 seconds")
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.actor_hash_key = actor_hash_key.encode()
        receipt_key = hmac.new(
            self.actor_hash_key,
            b"app-attest-receipt-encryption-v1",
            hashlib.sha256,
        ).digest()
        self.receipt_cipher = Fernet(base64.urlsafe_b64encode(receipt_key))
        self.challenge_ttl_seconds = challenge_ttl_seconds
        self.maximum_challenges = maximum_challenges
        self.rate_window_minutes = rate_window_minutes
        self._initialize()

    def issue(
        self,
        *,
        actor_token: str,
        action: DeviceIntegrityAction,
        body_hash: str,
        now: datetime,
    ) -> IntegrityChallenge:
        instant = _aware_utc(now)
        actor_hash = self.hash_actor_token(actor_token)
        request_binding = self.bind_request(action, body_hash)
        challenge_id = str(uuid4())
        nonce = token_urlsafe(32)
        challenge = _digest_base64url(f"{action.value}\n{body_hash}\n{nonce}")
        expires_at = instant + timedelta(seconds=self.challenge_ttl_seconds)
        rate_cutoff = instant - timedelta(minutes=self.rate_window_minutes)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                "DELETE FROM integrity_challenges WHERE expires_at < ?",
                (_iso(instant - timedelta(days=1)),),
            )
            recent = connection.execute(
                """
                SELECT COUNT(*) FROM integrity_challenges
                WHERE actor_hash = ? AND created_at >= ?
                """,
                (actor_hash, _iso(rate_cutoff)),
            ).fetchone()[0]
            if recent >= self.maximum_challenges:
                raise DeviceIntegrityRateLimitError("Too many device integrity challenges")
            connection.execute(
                """
                INSERT INTO integrity_challenges(
                  id, actor_hash, action, body_hash, challenge, created_at, expires_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    challenge_id,
                    actor_hash,
                    action.value,
                    request_binding,
                    challenge,
                    _iso(instant),
                    _iso(expires_at),
                ),
            )
        return IntegrityChallenge(
            id=challenge_id,
            actor_hash=actor_hash,
            action=action.value,
            request_binding=request_binding,
            challenge=challenge,
            expires_at=expires_at,
        )

    def consume(
        self,
        challenge_id: str,
        *,
        actor_token: str,
        action: DeviceIntegrityAction,
        body_hash: str,
        now: datetime,
    ) -> IntegrityChallenge:
        instant = _aware_utc(now)
        actor_hash = self.hash_actor_token(actor_token)
        request_binding = self.bind_request(action, body_hash)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                """
                SELECT id, actor_hash, action, body_hash, challenge, expires_at, consumed_at
                FROM integrity_challenges WHERE id = ?
                """,
                (challenge_id,),
            ).fetchone()
            if row is None:
                raise DeviceIntegrityChallengeError("Device integrity challenge was not found")
            if row[6] is not None:
                raise DeviceIntegrityChallengeError("Device integrity challenge was already used")
            if _parse_iso(row[5]) <= instant:
                raise DeviceIntegrityChallengeError("Device integrity challenge expired")
            if not hmac.compare_digest(row[1], actor_hash):
                raise DeviceIntegrityChallengeError("Device integrity challenge actor mismatch")
            if row[2] != action.value or not hmac.compare_digest(
                row[3], request_binding
            ):
                raise DeviceIntegrityChallengeError("Device integrity challenge request mismatch")
            changed = connection.execute(
                """
                UPDATE integrity_challenges SET consumed_at = ?
                WHERE id = ? AND consumed_at IS NULL
                """,
                (_iso(instant), challenge_id),
            ).rowcount
            if changed != 1:
                raise DeviceIntegrityChallengeError("Device integrity challenge was already used")
        return IntegrityChallenge(
            id=row[0],
            actor_hash=row[1],
            action=row[2],
            request_binding=row[3],
            challenge=row[4],
            expires_at=_parse_iso(row[5]),
        )

    def hash_actor_token(self, actor_token: str) -> str:
        if not 32 <= len(actor_token) <= 256:
            raise ValueError("Report actor token must contain 32 to 256 characters")
        return hmac.new(self.actor_hash_key, actor_token.encode(), hashlib.sha256).hexdigest()

    def bind_request(self, action: DeviceIntegrityAction, body_hash: str) -> str:
        value = f"integrity-request\n{action.value}\n{body_hash}"
        return hmac.new(self.actor_hash_key, value.encode(), hashlib.sha256).hexdigest()

    def hash_ios_key_id(self, key_id: str) -> str:
        value = f"ios-app-attest-key\n{key_id}"
        return hmac.new(self.actor_hash_key, value.encode(), hashlib.sha256).hexdigest()

    def register_ios_key(
        self,
        *,
        actor_token: str,
        key_id: str,
        registration: VerifiedAppAttestRegistration,
        now: datetime,
    ) -> IosAppAttestRegistrationReceipt:
        instant = _aware_utc(now)
        actor_hash = self.hash_actor_token(actor_token)
        key_id_hash = self.hash_ios_key_id(key_id)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute(
                """
                SELECT actor_hash, public_key_spki, environment, registered_at, revoked_at
                FROM ios_app_attest_keys WHERE key_id_hash = ?
                """,
                (key_id_hash,),
            ).fetchone()
            if existing is not None:
                if (
                    not hmac.compare_digest(existing[0], actor_hash)
                    or not hmac.compare_digest(existing[1], registration.public_key_spki)
                    or existing[2] != registration.environment
                    or existing[4] is not None
                ):
                    raise DeviceIntegrityVerificationError(
                        "Apple App Attest key was already associated or revoked"
                    )
                return IosAppAttestRegistrationReceipt(
                    environment=registration.environment,
                    registered_at=_parse_iso(existing[3]),
                )
            connection.execute(
                """
                UPDATE ios_app_attest_keys
                SET revoked_at = ?, receipt_encrypted = ?,
                    client_data_hash = NULL, receipt_created_at = NULL,
                    receipt_not_before = NULL, receipt_expires_at = NULL,
                    risk_metric = NULL, risk_last_assessed_at = NULL,
                    risk_next_assessment_at = NULL, risk_attempt_count = 0,
                    risk_last_error = NULL
                WHERE actor_hash = ? AND revoked_at IS NULL
                """,
                (_iso(instant), self.receipt_cipher.encrypt(b""), actor_hash),
            )
            connection.execute(
                """
                INSERT INTO ios_app_attest_keys(
                  key_id_hash, actor_hash, public_key_spki, receipt_encrypted,
                  environment, assertion_counter, registered_at,
                  client_data_hash, receipt_created_at, receipt_expires_at,
                  risk_next_assessment_at
                ) VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?)
                """,
                (
                    key_id_hash,
                    actor_hash,
                    registration.public_key_spki,
                    self.receipt_cipher.encrypt(registration.receipt),
                    registration.environment,
                    _iso(instant),
                    registration.client_data_hash or None,
                    (
                        _iso(registration.receipt_created_at)
                        if registration.receipt_created_at
                        else None
                    ),
                    (
                        _iso(registration.receipt_expires_at)
                        if registration.receipt_expires_at
                        else None
                    ),
                    _iso(instant) if registration.client_data_hash else None,
                ),
            )
        return IosAppAttestRegistrationReceipt(
            environment=registration.environment,
            registered_at=instant,
        )

    def ios_key(self, *, actor_token: str, key_id: str) -> IosAppAttestKey:
        actor_hash = self.hash_actor_token(actor_token)
        key_id_hash = self.hash_ios_key_id(key_id)
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT key_id_hash, actor_hash, public_key_spki, environment,
                       assertion_counter, registered_at
                FROM ios_app_attest_keys
                WHERE key_id_hash = ? AND actor_hash = ? AND revoked_at IS NULL
                """,
                (key_id_hash, actor_hash),
            ).fetchone()
        if row is None:
            raise DeviceIntegrityVerificationError("Apple App Attest key was not registered")
        return IosAppAttestKey(
            key_id_hash=row[0],
            actor_hash=row[1],
            public_key_spki=row[2],
            environment=row[3],
            assertion_counter=row[4],
            registered_at=_parse_iso(row[5]),
        )

    def advance_ios_counter(
        self,
        key: IosAppAttestKey,
        *,
        next_counter: int,
        now: datetime,
    ) -> None:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            changed = connection.execute(
                """
                UPDATE ios_app_attest_keys
                SET assertion_counter = ?, last_asserted_at = ?
                WHERE key_id_hash = ? AND actor_hash = ?
                  AND assertion_counter = ? AND revoked_at IS NULL
                """,
                (
                    next_counter,
                    _iso(now),
                    key.key_id_hash,
                    key.actor_hash,
                    key.assertion_counter,
                ),
            ).rowcount
            if changed != 1:
                raise DeviceIntegrityVerificationError(
                    "Apple App Attest assertion counter changed concurrently"
                )

    def claim_due_ios_risk_assessments(
        self,
        *,
        now: datetime,
        environment: Literal["development", "production"],
        limit: int = 50,
        lease_seconds: int = 300,
    ) -> tuple[DueIosRiskAssessment, ...]:
        if not 1 <= limit <= 500:
            raise ValueError("Apple risk batch size must be between 1 and 500")
        if not 60 <= lease_seconds <= 3600:
            raise ValueError("Apple risk lease must be between 60 and 3600 seconds")
        instant = _aware_utc(now)
        lease_until = instant + timedelta(seconds=lease_seconds)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            rows = connection.execute(
                """
                SELECT key_id_hash, public_key_spki, receipt_encrypted,
                       client_data_hash, environment, risk_attempt_count,
                       receipt_expires_at
                FROM ios_app_attest_keys
                WHERE revoked_at IS NULL
                  AND environment = ?
                  AND client_data_hash IS NOT NULL
                  AND receipt_expires_at > ?
                  AND risk_next_assessment_at IS NOT NULL
                  AND risk_next_assessment_at <= ?
                ORDER BY risk_next_assessment_at, registered_at
                LIMIT ?
                """,
                (environment, _iso(instant), _iso(instant), limit),
            ).fetchall()
            for row in rows:
                changed = connection.execute(
                    """
                    UPDATE ios_app_attest_keys
                    SET risk_next_assessment_at = ?,
                        risk_attempt_count = risk_attempt_count + 1
                    WHERE key_id_hash = ? AND revoked_at IS NULL
                      AND risk_next_assessment_at <= ?
                    """,
                    (_iso(lease_until), row[0], _iso(instant)),
                ).rowcount
                if changed != 1:
                    raise DeviceIntegrityVerificationError(
                        "Apple risk assessment lease changed concurrently"
                    )
        assessments = []
        for row in rows:
            try:
                receipt = self.receipt_cipher.decrypt(row[2])
            except InvalidToken as error:
                raise DeviceIntegrityVerificationError(
                    "Apple risk receipt could not be decrypted"
                ) from error
            assessments.append(
                DueIosRiskAssessment(
                    key_id_hash=row[0],
                    public_key_spki=row[1],
                    receipt=receipt,
                    client_data_hash=row[3],
                    environment=row[4],
                    attempt_count=row[5] + 1,
                    receipt_expires_at=_parse_iso(row[6]),
                )
            )
        return tuple(assessments)

    def record_ios_risk_success(
        self,
        *,
        key_id_hash: str,
        receipt: bytes,
        metric: int,
        receipt_created_at: datetime,
        receipt_not_before: datetime,
        receipt_expires_at: datetime,
        now: datetime,
    ) -> None:
        if not 0 <= metric <= 1_000_000:
            raise ValueError("Apple risk metric was out of range")
        instant = _aware_utc(now)
        next_assessment_at = max(receipt_not_before, instant + timedelta(minutes=5))
        changed = 0
        with self._connect() as connection:
            changed = connection.execute(
                """
                UPDATE ios_app_attest_keys
                SET receipt_encrypted = ?, risk_metric = ?,
                    receipt_created_at = ?, receipt_not_before = ?,
                    receipt_expires_at = ?, risk_last_assessed_at = ?,
                    risk_next_assessment_at = ?, risk_attempt_count = 0,
                    risk_last_error = NULL
                WHERE key_id_hash = ? AND revoked_at IS NULL
                """,
                (
                    self.receipt_cipher.encrypt(receipt),
                    metric,
                    _iso(receipt_created_at),
                    _iso(receipt_not_before),
                    _iso(receipt_expires_at),
                    _iso(instant),
                    _iso(next_assessment_at),
                    key_id_hash,
                ),
            ).rowcount
        if changed != 1:
            raise DeviceIntegrityVerificationError(
                "Apple risk assessment key was not active"
            )

    def record_ios_risk_failure(
        self,
        *,
        key_id_hash: str,
        error_code: str,
        next_attempt_at: datetime,
        now: datetime,
    ) -> None:
        if not 1 <= len(error_code) <= 64 or not error_code.isascii():
            raise ValueError("Apple risk error code was invalid")
        instant = _aware_utc(now)
        retry_at = _aware_utc(next_attempt_at)
        if retry_at <= instant:
            raise ValueError("Apple risk retry must be in the future")
        with self._connect() as connection:
            changed = connection.execute(
                """
                UPDATE ios_app_attest_keys
                SET risk_last_assessed_at = ?, risk_next_assessment_at = ?,
                    risk_last_error = ?
                WHERE key_id_hash = ? AND revoked_at IS NULL
                """,
                (_iso(instant), _iso(retry_at), error_code, key_id_hash),
            ).rowcount
        if changed != 1:
            raise DeviceIntegrityVerificationError(
                "Apple risk assessment key was not active"
            )

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=30)
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA foreign_keys=ON")
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS integrity_challenges (
                  id TEXT PRIMARY KEY,
                  actor_hash TEXT NOT NULL,
                  action TEXT NOT NULL CHECK(action IN (
                    'ios.register','report.submit','report.confirm'
                  )),
                  body_hash TEXT NOT NULL,
                  challenge TEXT NOT NULL,
                  created_at TEXT NOT NULL,
                  expires_at TEXT NOT NULL,
                  consumed_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_integrity_challenges_actor_created
                  ON integrity_challenges(actor_hash, created_at);
                CREATE INDEX IF NOT EXISTS idx_integrity_challenges_expiry
                  ON integrity_challenges(expires_at);
                CREATE TABLE IF NOT EXISTS ios_app_attest_keys (
                  key_id_hash TEXT PRIMARY KEY,
                  actor_hash TEXT NOT NULL,
                  public_key_spki BLOB NOT NULL,
                  receipt_encrypted BLOB NOT NULL,
                  environment TEXT NOT NULL CHECK(environment IN ('development','production')),
                  assertion_counter INTEGER NOT NULL DEFAULT 0 CHECK(assertion_counter >= 0),
                  registered_at TEXT NOT NULL,
                  last_asserted_at TEXT,
                  revoked_at TEXT,
                  client_data_hash BLOB,
                  receipt_created_at TEXT,
                  receipt_not_before TEXT,
                  receipt_expires_at TEXT,
                  risk_metric INTEGER CHECK(risk_metric IS NULL OR risk_metric >= 0),
                  risk_last_assessed_at TEXT,
                  risk_next_assessment_at TEXT,
                  risk_attempt_count INTEGER NOT NULL DEFAULT 0,
                  risk_last_error TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_ios_app_attest_actor
                  ON ios_app_attest_keys(actor_hash, registered_at DESC);
                """
            )
            schema = connection.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'integrity_challenges'"
            ).fetchone()[0]
            if "ios.register" not in schema:
                connection.executescript(
                    """
                    DROP INDEX IF EXISTS idx_integrity_challenges_actor_created;
                    DROP INDEX IF EXISTS idx_integrity_challenges_expiry;
                    ALTER TABLE integrity_challenges RENAME TO integrity_challenges_legacy;
                    CREATE TABLE integrity_challenges (
                      id TEXT PRIMARY KEY,
                      actor_hash TEXT NOT NULL,
                      action TEXT NOT NULL CHECK(action IN (
                        'ios.register','report.submit','report.confirm'
                      )),
                      body_hash TEXT NOT NULL,
                      challenge TEXT NOT NULL,
                      created_at TEXT NOT NULL,
                      expires_at TEXT NOT NULL,
                      consumed_at TEXT
                    );
                    INSERT INTO integrity_challenges
                      SELECT * FROM integrity_challenges_legacy;
                    DROP TABLE integrity_challenges_legacy;
                    CREATE INDEX idx_integrity_challenges_actor_created
                      ON integrity_challenges(actor_hash, created_at);
                    CREATE INDEX idx_integrity_challenges_expiry
                      ON integrity_challenges(expires_at);
                    """
                )
            ios_columns = {
                row[1]
                for row in connection.execute("PRAGMA table_info(ios_app_attest_keys)")
            }
            additions = {
                "client_data_hash": "BLOB",
                "receipt_created_at": "TEXT",
                "receipt_not_before": "TEXT",
                "receipt_expires_at": "TEXT",
                "risk_metric": "INTEGER",
                "risk_last_assessed_at": "TEXT",
                "risk_next_assessment_at": "TEXT",
                "risk_attempt_count": "INTEGER NOT NULL DEFAULT 0",
                "risk_last_error": "TEXT",
            }
            for column, definition in additions.items():
                if column not in ios_columns:
                    connection.execute(
                        f"ALTER TABLE ios_app_attest_keys ADD COLUMN {column} {definition}"
                    )


class GooglePlayIntegrityVerifier:
    def __init__(
        self,
        *,
        package_name: str,
        service_account_file: str | Path,
        timeout_seconds: float = 12,
        maximum_token_age_seconds: int = 120,
        require_licensed: bool = True,
        decoder: Callable[[str], dict[str, Any]] | None = None,
    ) -> None:
        self.package_name = package_name
        self.service_account_file = Path(service_account_file)
        self.timeout_seconds = timeout_seconds
        self.maximum_token_age_seconds = maximum_token_age_seconds
        self.require_licensed = require_licensed
        self._decoder = decoder
        self._credentials: Any = None
        self._credential_lock = threading.Lock()

    def verify(
        self,
        token: str,
        *,
        expected_request_hash: str,
        now: datetime,
    ) -> PlayIntegrityVerdict:
        try:
            decoded = self._decoder(token) if self._decoder else self._decode_token(token)
        except DeviceIntegrityVerificationError:
            raise
        except Exception as error:
            raise DeviceIntegrityVerificationError(
                "Play Integrity could not decode the token"
            ) from error
        payload = decoded.get("tokenPayloadExternal", decoded)
        return validate_play_integrity_payload(
            payload,
            expected_package_name=self.package_name,
            expected_request_hash=expected_request_hash,
            now=now,
            maximum_token_age_seconds=self.maximum_token_age_seconds,
            require_licensed=self.require_licensed,
        )

    def _decode_token(self, token: str) -> dict[str, Any]:
        access_token = self._access_token()
        endpoint = (
            "https://playintegrity.googleapis.com/v1/"
            f"{self.package_name}:decodeIntegrityToken"
        )
        try:
            response = httpx.post(
                endpoint,
                headers={"Authorization": f"Bearer {access_token}"},
                json={"integrity_token": token},
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            body = response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise DeviceIntegrityVerificationError(
                "Play Integrity verification service was unavailable"
            ) from error
        if not isinstance(body, dict):
            raise DeviceIntegrityVerificationError("Play Integrity returned an invalid response")
        return body

    def _access_token(self) -> str:
        with self._credential_lock:
            if self._credentials is None:
                self._credentials = service_account.Credentials.from_service_account_file(
                    str(self.service_account_file),
                    scopes=[PLAY_INTEGRITY_SCOPE],
                )
            if not self._credentials.valid:
                self._credentials.refresh(GoogleAuthRequest())
            if not self._credentials.token:
                raise DeviceIntegrityVerificationError(
                    "Play Integrity service account did not return an access token"
                )
            return str(self._credentials.token)


class DeviceIntegrityService:
    def __init__(
        self,
        *,
        mode: Literal["shadow", "enforced"],
        store: DeviceIntegrityStore,
        play_verifier: GooglePlayIntegrityVerifier | None = None,
        apple_verifier: AppleAppAttestVerifier | None = None,
    ) -> None:
        self.mode = mode
        self.store = store
        self.play_verifier = play_verifier
        self.apple_verifier = apple_verifier

    def issue_challenge(
        self,
        *,
        actor_token: str,
        action: DeviceIntegrityAction,
        body_hash: str,
        now: datetime,
    ) -> IntegrityChallenge:
        return self.store.issue(
            actor_token=actor_token,
            action=action,
            body_hash=body_hash,
            now=now,
        )

    def verify_action(
        self,
        *,
        actor_token: str,
        action: DeviceIntegrityAction,
        body_hash: str,
        proof: DeviceIntegrityProof | None,
        now: datetime,
    ) -> bool:
        if proof is None:
            if self.mode == "enforced":
                raise DeviceIntegrityRequiredError("Device integrity proof is required")
            return False
        challenge = self.store.consume(
            proof.challengeId,
            actor_token=actor_token,
            action=action,
            body_hash=body_hash,
            now=now,
        )
        if isinstance(proof, AndroidDeviceIntegrityProof):
            if self.play_verifier is None:
                raise DeviceIntegrityNotConfiguredError(
                    "Google Play Integrity verifier was not configured"
                )
            self.play_verifier.verify(
                proof.token,
                expected_request_hash=challenge.challenge,
                now=now,
            )
        elif isinstance(proof, IosDeviceIntegrityProof):
            if self.apple_verifier is None:
                raise DeviceIntegrityNotConfiguredError(
                    "Apple App Attest verifier was not configured"
                )
            key = self.store.ios_key(actor_token=actor_token, key_id=proof.keyId)
            try:
                assertion = self.apple_verifier.verify_assertion(
                    proof.assertion,
                    public_key_spki=key.public_key_spki,
                    challenge=challenge.challenge,
                    previous_counter=key.assertion_counter,
                )
            except AppleAppAttestVerificationError as error:
                raise DeviceIntegrityVerificationError(
                    "Apple App Attest assertion did not verify"
                ) from error
            self.store.advance_ios_counter(
                key,
                next_counter=assertion.counter,
                now=now,
            )
        else:
            raise DeviceIntegrityVerificationError("Unsupported device integrity platform")
        return True

    def register_ios_key(
        self,
        *,
        actor_token: str,
        challenge_id: str,
        key_id: str,
        attestation_object: str,
        now: datetime,
    ) -> IosAppAttestRegistrationReceipt:
        if self.apple_verifier is None:
            raise DeviceIntegrityNotConfiguredError(
                "Apple App Attest verifier was not configured"
            )
        challenge = self.store.consume(
            challenge_id,
            actor_token=actor_token,
            action=DeviceIntegrityAction.IOS_REGISTER,
            body_hash=ios_registration_body_hash(key_id),
            now=now,
        )
        try:
            registration = self.apple_verifier.verify_attestation(
                attestation_object,
                key_id=key_id,
                challenge=challenge.challenge,
                now=now,
            )
        except AppleAppAttestVerificationError as error:
            raise DeviceIntegrityVerificationError(
                "Apple App Attest registration did not verify"
            ) from error
        return self.store.register_ios_key(
            actor_token=actor_token,
            key_id=key_id,
            registration=registration,
            now=now,
        )


def ios_registration_body_hash(key_id: str) -> str:
    canonical = f"{DeviceIntegrityAction.IOS_REGISTER.value}\n{key_id}"
    return hashlib.sha256(canonical.encode()).hexdigest()


def report_submission_body_hash(submission: ReportSubmission) -> str:
    canonical = "\n".join(
        (
            DeviceIntegrityAction.REPORT_SUBMIT.value,
            submission.journeyPointId,
            submission.type.value,
            _canonical_timestamp(submission.occurredAt),
            f"{submission.location.latitude:.6f}",
            f"{submission.location.longitude:.6f}",
            f"{submission.horizontalAccuracyMeters:.1f}",
            _canonical_timestamp(submission.expectedAt) if submission.expectedAt else "",
        )
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def report_confirmation_body_hash(
    report_id: str,
    submission: ReportConfirmationSubmission,
) -> str:
    canonical = "\n".join(
        (
            DeviceIntegrityAction.REPORT_CONFIRM.value,
            report_id,
            "1" if submission.agrees else "0",
            _canonical_timestamp(submission.occurredAt),
            f"{submission.location.latitude:.6f}",
            f"{submission.location.longitude:.6f}",
            f"{submission.horizontalAccuracyMeters:.1f}",
        )
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def validate_play_integrity_payload(
    payload: dict[str, Any],
    *,
    expected_package_name: str,
    expected_request_hash: str,
    now: datetime,
    maximum_token_age_seconds: int = 120,
    require_licensed: bool = True,
) -> PlayIntegrityVerdict:
    request_details = payload.get("requestDetails")
    app_integrity = payload.get("appIntegrity")
    device_integrity = payload.get("deviceIntegrity")
    account_details = payload.get("accountDetails")
    if not all(isinstance(value, dict) for value in (request_details, app_integrity, device_integrity)):
        raise DeviceIntegrityVerificationError("Play Integrity verdict fields are missing")

    package_name = request_details.get("requestPackageName")
    request_hash = request_details.get("requestHash")
    if package_name != expected_package_name:
        raise DeviceIntegrityVerificationError("Play Integrity package mismatch")
    if not isinstance(request_hash, str) or not hmac.compare_digest(
        request_hash, expected_request_hash
    ):
        raise DeviceIntegrityVerificationError("Play Integrity request hash mismatch")

    try:
        requested_at = datetime.fromtimestamp(
            int(request_details.get("timestampMillis")) / 1000,
            tz=UTC,
        )
    except (TypeError, ValueError, OSError) as error:
        raise DeviceIntegrityVerificationError(
            "Play Integrity timestamp is invalid"
        ) from error
    age_seconds = (_aware_utc(now) - requested_at).total_seconds()
    if age_seconds < -30 or age_seconds > maximum_token_age_seconds:
        raise DeviceIntegrityVerificationError("Play Integrity token is stale")

    app_recognition = app_integrity.get("appRecognitionVerdict")
    if app_recognition != "PLAY_RECOGNIZED":
        raise DeviceIntegrityVerificationError("Play Integrity did not recognize the app")
    verdict_package = app_integrity.get("packageName")
    if verdict_package is not None and verdict_package != expected_package_name:
        raise DeviceIntegrityVerificationError("Play Integrity app verdict package mismatch")

    recognition = device_integrity.get("deviceRecognitionVerdict")
    if not isinstance(recognition, list) or "MEETS_DEVICE_INTEGRITY" not in recognition:
        raise DeviceIntegrityVerificationError("Play Integrity did not recognize the device")
    recognition_labels = tuple(str(value) for value in recognition)

    licensing = account_details.get("appLicensingVerdict") if isinstance(account_details, dict) else None
    if require_licensed and licensing != "LICENSED":
        raise DeviceIntegrityVerificationError("Play Integrity did not confirm app licensing")
    return PlayIntegrityVerdict(
        app_recognition=app_recognition,
        device_recognition=recognition_labels,
        licensing=licensing if isinstance(licensing, str) else None,
        token_requested_at=requested_at,
    )


def _digest_base64url(value: str) -> str:
    digest = hashlib.sha256(value.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def _canonical_timestamp(value: datetime) -> str:
    return _aware_utc(value).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("Timestamp must include a timezone")
    return value.astimezone(UTC)


def _iso(value: datetime) -> str:
    return _aware_utc(value).isoformat()


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value).astimezone(UTC)
