import base64
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from transit_backend.apple_app_attest import (
    AppleAppAttestVerificationError,
    VerifiedAppAttestAssertion,
    VerifiedAppAttestRegistration,
)
from transit_backend.device_integrity import (
    DeviceIntegrityChallengeError,
    DeviceIntegrityNotConfiguredError,
    DeviceIntegrityRateLimitError,
    DeviceIntegrityRequiredError,
    DeviceIntegrityService,
    DeviceIntegrityStore,
    DeviceIntegrityVerificationError,
    GooglePlayIntegrityVerifier,
    ios_registration_body_hash,
    report_confirmation_body_hash,
    report_submission_body_hash,
    validate_play_integrity_payload,
)
from transit_backend.models import (
    AndroidDeviceIntegrityProof,
    Coordinate,
    DeviceIntegrityAction,
    IosDeviceIntegrityProof,
    ReportConfirmationSubmission,
    ReportSubmission,
    ReportType,
)

NOW = datetime(2026, 8, 7, 5, 30, tzinfo=UTC)
ACTOR_A = "a" * 64
ACTOR_B = "b" * 64


def _report() -> ReportSubmission:
    return ReportSubmission.model_construct(
        journeyPointId="jp:2026-08-07:trip-18:1",
        type=ReportType.DID_NOT_ARRIVE,
        occurredAt=NOW,
        expectedAt=NOW,
        location=Coordinate(latitude=32.0801234, longitude=34.7809876),
        horizontalAccuracyMeters=20,
        integrityProof=None,
    )


def _confirmation() -> ReportConfirmationSubmission:
    return ReportConfirmationSubmission.model_construct(
        agrees=True,
        occurredAt=NOW,
        location=Coordinate(latitude=32.0801234, longitude=34.7809876),
        horizontalAccuracyMeters=20,
        integrityProof=None,
    )


def _payload(request_hash: str, **overrides) -> dict:
    values = {
        "requestDetails": {
            "requestPackageName": "il.derech.transit",
            "requestHash": request_hash,
            "timestampMillis": str(round(NOW.timestamp() * 1000)),
        },
        "appIntegrity": {
            "appRecognitionVerdict": "PLAY_RECOGNIZED",
            "packageName": "il.derech.transit",
        },
        "deviceIntegrity": {
            "deviceRecognitionVerdict": ["MEETS_DEVICE_INTEGRITY"],
        },
        "accountDetails": {"appLicensingVerdict": "LICENSED"},
    }
    values.update(overrides)
    return values


def test_request_body_hash_contract_is_stable_across_mobile_and_server() -> None:
    assert report_submission_body_hash(_report()) == (
        "ea134329459dc2e62be4116b97ec842900629c07cc350861bc59cfbc1daa0bd6"
    )
    assert report_confirmation_body_hash("report-123", _confirmation()) == (
        "1249c6054977355bfe016d4e86833b4f3dbc5bc81af9107961918dea4de981df"
    )
    assert ios_registration_body_hash("test-key") == (
        "014fd8376bfde2b90aba5b783bf39beefcbcab8e31532bc2b5b3f26e98688314"
    )


def test_challenge_is_actor_bound_request_bound_single_use_and_expires(tmp_path) -> None:
    store = DeviceIntegrityStore(
        tmp_path / "integrity.sqlite3",
        actor_hash_key="server-secret-" * 4,
        challenge_ttl_seconds=60,
    )
    challenge = store.issue(
        actor_token=ACTOR_A,
        action=DeviceIntegrityAction.REPORT_SUBMIT,
        body_hash="a" * 64,
        now=NOW,
    )
    assert len(challenge.challenge) == 43
    with sqlite3.connect(store.path) as connection:
        persisted_binding = connection.execute(
            "SELECT body_hash FROM integrity_challenges WHERE id = ?",
            (challenge.id,),
        ).fetchone()[0]
    assert persisted_binding != "a" * 64
    assert persisted_binding == store.bind_request(
        DeviceIntegrityAction.REPORT_SUBMIT,
        "a" * 64,
    )
    with pytest.raises(DeviceIntegrityChallengeError):
        store.consume(
            challenge.id,
            actor_token=ACTOR_B,
            action=DeviceIntegrityAction.REPORT_SUBMIT,
            body_hash="a" * 64,
            now=NOW,
        )
    consumed = store.consume(
        challenge.id,
        actor_token=ACTOR_A,
        action=DeviceIntegrityAction.REPORT_SUBMIT,
        body_hash="a" * 64,
        now=NOW,
    )
    assert consumed.challenge == challenge.challenge
    with pytest.raises(DeviceIntegrityChallengeError):
        store.consume(
            challenge.id,
            actor_token=ACTOR_A,
            action=DeviceIntegrityAction.REPORT_SUBMIT,
            body_hash="a" * 64,
            now=NOW,
        )

    expired = store.issue(
        actor_token=ACTOR_A,
        action=DeviceIntegrityAction.REPORT_CONFIRM,
        body_hash="b" * 64,
        now=NOW,
    )
    with pytest.raises(DeviceIntegrityChallengeError):
        store.consume(
            expired.id,
            actor_token=ACTOR_A,
            action=DeviceIntegrityAction.REPORT_CONFIRM,
            body_hash="b" * 64,
            now=NOW + timedelta(seconds=61),
        )


def test_challenge_store_rejects_weak_keys_and_unsafe_expiry(tmp_path) -> None:
    with pytest.raises(ValueError):
        DeviceIntegrityStore(tmp_path / "weak.sqlite3", actor_hash_key="too-short")
    with pytest.raises(ValueError):
        DeviceIntegrityStore(
            tmp_path / "ttl.sqlite3",
            actor_hash_key="server-secret-" * 4,
            challenge_ttl_seconds=10,
        )


def test_challenge_issuance_is_rate_limited_per_actor(tmp_path) -> None:
    store = DeviceIntegrityStore(
        tmp_path / "integrity.sqlite3",
        actor_hash_key="server-secret-" * 4,
        maximum_challenges=1,
    )
    store.issue(
        actor_token=ACTOR_A,
        action=DeviceIntegrityAction.REPORT_SUBMIT,
        body_hash="a" * 64,
        now=NOW,
    )
    with pytest.raises(DeviceIntegrityRateLimitError):
        store.issue(
            actor_token=ACTOR_A,
            action=DeviceIntegrityAction.REPORT_SUBMIT,
            body_hash="b" * 64,
            now=NOW,
        )


def test_play_integrity_requires_request_app_device_license_and_freshness() -> None:
    verdict = validate_play_integrity_payload(
        _payload("request-hash"),
        expected_package_name="il.derech.transit",
        expected_request_hash="request-hash",
        now=NOW,
    )
    assert verdict.app_recognition == "PLAY_RECOGNIZED"
    assert verdict.device_recognition == ("MEETS_DEVICE_INTEGRITY",)
    assert verdict.licensing == "LICENSED"

    invalid_payloads = (
        {},
        _payload("wrong"),
        _payload(
            "request-hash",
            requestDetails={
                "requestPackageName": "il.fake.transit",
                "requestHash": "request-hash",
                "timestampMillis": str(round(NOW.timestamp() * 1000)),
            },
        ),
        _payload(
            "request-hash",
            requestDetails={
                "requestPackageName": "il.derech.transit",
                "requestHash": "request-hash",
                "timestampMillis": "invalid",
            },
        ),
        _payload(
            "request-hash",
            appIntegrity={"appRecognitionVerdict": "UNRECOGNIZED_VERSION"},
        ),
        _payload(
            "request-hash",
            appIntegrity={
                "appRecognitionVerdict": "PLAY_RECOGNIZED",
                "packageName": "il.fake.transit",
            },
        ),
        _payload("request-hash", deviceIntegrity={"deviceRecognitionVerdict": []}),
        _payload("request-hash", accountDetails={"appLicensingVerdict": "UNLICENSED"}),
        _payload(
            "request-hash",
            requestDetails={
                "requestPackageName": "il.derech.transit",
                "requestHash": "request-hash",
                "timestampMillis": str(round((NOW - timedelta(minutes=3)).timestamp() * 1000)),
            },
        ),
        _payload(
            "request-hash",
            requestDetails={
                "requestPackageName": "il.derech.transit",
                "requestHash": "request-hash",
                "timestampMillis": str(round((NOW + timedelta(minutes=1)).timestamp() * 1000)),
            },
        ),
    )
    for payload in invalid_payloads:
        with pytest.raises(DeviceIntegrityVerificationError):
            validate_play_integrity_payload(
                payload,
                expected_package_name="il.derech.transit",
                expected_request_hash="request-hash",
                now=NOW,
            )

    unlicensed = validate_play_integrity_payload(
        _payload("request-hash", accountDetails={}),
        expected_package_name="il.derech.transit",
        expected_request_hash="request-hash",
        now=NOW,
        require_licensed=False,
    )
    assert unlicensed.licensing is None


def test_verifier_normalizes_decoder_errors(tmp_path) -> None:
    verifier = GooglePlayIntegrityVerifier(
        package_name="il.derech.transit",
        service_account_file=tmp_path / "unused.json",
        decoder=lambda _token: (_ for _ in ()).throw(ValueError("bad token")),
    )
    with pytest.raises(DeviceIntegrityVerificationError, match="could not decode"):
        verifier.verify("t" * 64, expected_request_hash="hash", now=NOW)

    def known_failure(_token):
        raise DeviceIntegrityVerificationError("known failure")

    verifier = GooglePlayIntegrityVerifier(
        package_name="il.derech.transit",
        service_account_file=tmp_path / "unused.json",
        decoder=known_failure,
    )
    with pytest.raises(DeviceIntegrityVerificationError, match="known failure"):
        verifier.verify("t" * 64, expected_request_hash="hash", now=NOW)


def test_shadow_allows_missing_proof_but_enforced_mode_requires_it(tmp_path) -> None:
    store = DeviceIntegrityStore(
        tmp_path / "integrity.sqlite3",
        actor_hash_key="server-secret-" * 4,
    )
    verifier = GooglePlayIntegrityVerifier(
        package_name="il.derech.transit",
        service_account_file=tmp_path / "unused.json",
        decoder=lambda _token: {},
    )
    shadow = DeviceIntegrityService(mode="shadow", store=store, play_verifier=verifier)
    assert shadow.verify_action(
        actor_token=ACTOR_A,
        action=DeviceIntegrityAction.REPORT_SUBMIT,
        body_hash="a" * 64,
        proof=None,
        now=NOW,
    ) is False
    enforced = DeviceIntegrityService(mode="enforced", store=store, play_verifier=verifier)
    with pytest.raises(DeviceIntegrityRequiredError):
        enforced.verify_action(
            actor_token=ACTOR_A,
            action=DeviceIntegrityAction.REPORT_SUBMIT,
            body_hash="a" * 64,
            proof=None,
            now=NOW,
        )


def test_verified_token_consumes_the_exact_challenge(tmp_path) -> None:
    store = DeviceIntegrityStore(
        tmp_path / "integrity.sqlite3",
        actor_hash_key="server-secret-" * 4,
    )
    expected = {"challenge": ""}
    verifier = GooglePlayIntegrityVerifier(
        package_name="il.derech.transit",
        service_account_file=tmp_path / "unused.json",
        decoder=lambda _token: {"tokenPayloadExternal": _payload(expected["challenge"])},
    )
    service = DeviceIntegrityService(mode="enforced", store=store, play_verifier=verifier)
    challenge = service.issue_challenge(
        actor_token=ACTOR_A,
        action=DeviceIntegrityAction.REPORT_SUBMIT,
        body_hash="a" * 64,
        now=NOW,
    )
    expected["challenge"] = challenge.challenge
    proof = AndroidDeviceIntegrityProof(
        platform="android",
        challengeId=challenge.id,
        token="t" * 64,
    )
    assert service.verify_action(
        actor_token=ACTOR_A,
        action=DeviceIntegrityAction.REPORT_SUBMIT,
        body_hash="a" * 64,
        proof=proof,
        now=NOW,
    ) is True
    with pytest.raises(DeviceIntegrityChallengeError):
        service.verify_action(
            actor_token=ACTOR_A,
            action=DeviceIntegrityAction.REPORT_SUBMIT,
            body_hash="a" * 64,
            proof=proof,
            now=NOW,
        )


def test_ios_key_store_hashes_identifiers_encrypts_receipts_and_prevents_transfer(tmp_path) -> None:
    store = DeviceIntegrityStore(
        tmp_path / "integrity.sqlite3",
        actor_hash_key="server-secret-" * 4,
    )
    registration = VerifiedAppAttestRegistration(
        public_key_spki=b"public-key-one",
        receipt=b"private-apple-fraud-receipt",
        environment="development",
    )
    first = store.register_ios_key(
        actor_token=ACTOR_A,
        key_id="ios-key-one",
        registration=registration,
        now=NOW,
    )
    repeated = store.register_ios_key(
        actor_token=ACTOR_A,
        key_id="ios-key-one",
        registration=registration,
        now=NOW + timedelta(minutes=1),
    )
    assert repeated.registered_at == first.registered_at

    with sqlite3.connect(store.path) as connection:
        row = connection.execute(
            "SELECT key_id_hash, actor_hash, receipt_encrypted FROM ios_app_attest_keys"
        ).fetchone()
    assert row[0] != "ios-key-one"
    assert row[1] != ACTOR_A
    assert row[2] != registration.receipt
    assert store.receipt_cipher.decrypt(row[2]) == registration.receipt

    with pytest.raises(DeviceIntegrityVerificationError, match="associated"):
        store.register_ios_key(
            actor_token=ACTOR_B,
            key_id="ios-key-one",
            registration=registration,
            now=NOW,
        )

    replacement = VerifiedAppAttestRegistration(
        public_key_spki=b"public-key-two",
        receipt=b"receipt-two",
        environment="production",
    )
    store.register_ios_key(
        actor_token=ACTOR_A,
        key_id="ios-key-two",
        registration=replacement,
        now=NOW + timedelta(minutes=2),
    )
    with pytest.raises(DeviceIntegrityVerificationError, match="not registered"):
        store.ios_key(actor_token=ACTOR_A, key_id="ios-key-one")
    assert store.ios_key(actor_token=ACTOR_A, key_id="ios-key-two").environment == "production"


def test_ios_assertion_counter_update_is_atomic(tmp_path) -> None:
    store = DeviceIntegrityStore(
        tmp_path / "integrity.sqlite3",
        actor_hash_key="server-secret-" * 4,
    )
    store.register_ios_key(
        actor_token=ACTOR_A,
        key_id="ios-key",
        registration=VerifiedAppAttestRegistration(
            public_key_spki=b"public-key",
            receipt=b"receipt",
            environment="development",
        ),
        now=NOW,
    )
    stale_key = store.ios_key(actor_token=ACTOR_A, key_id="ios-key")
    store.advance_ios_counter(stale_key, next_counter=1, now=NOW)
    assert store.ios_key(actor_token=ACTOR_A, key_id="ios-key").assertion_counter == 1
    with pytest.raises(DeviceIntegrityVerificationError, match="concurrently"):
        store.advance_ios_counter(stale_key, next_counter=2, now=NOW)


class _FakeAppleVerifier:
    def __init__(self) -> None:
        self.registration_error = False
        self.assertion_error = False
        self.attestation_challenge = ""
        self.assertion_challenge = ""

    def verify_attestation(self, _object, *, key_id, challenge, now):
        del key_id, now
        self.attestation_challenge = challenge
        if self.registration_error:
            raise AppleAppAttestVerificationError("invalid registration")
        return VerifiedAppAttestRegistration(
            public_key_spki=b"verified-public-key",
            receipt=b"verified-receipt",
            environment="development",
        )

    def verify_assertion(
        self,
        _object,
        *,
        public_key_spki,
        challenge,
        previous_counter,
    ):
        assert public_key_spki == b"verified-public-key"
        self.assertion_challenge = challenge
        if self.assertion_error:
            raise AppleAppAttestVerificationError("invalid assertion")
        return VerifiedAppAttestAssertion(counter=previous_counter + 1)


def test_ios_service_binds_registration_and_every_assertion_to_fresh_challenges(tmp_path) -> None:
    store = DeviceIntegrityStore(
        tmp_path / "integrity.sqlite3",
        actor_hash_key="server-secret-" * 4,
    )
    verifier = _FakeAppleVerifier()
    service = DeviceIntegrityService(
        mode="enforced",
        store=store,
        apple_verifier=verifier,  # type: ignore[arg-type]
    )
    key_id = base64.b64encode(b"k" * 32).decode()
    registration_challenge = service.issue_challenge(
        actor_token=ACTOR_A,
        action=DeviceIntegrityAction.IOS_REGISTER,
        body_hash=ios_registration_body_hash(key_id),
        now=NOW,
    )
    receipt = service.register_ios_key(
        actor_token=ACTOR_A,
        challenge_id=registration_challenge.id,
        key_id=key_id,
        attestation_object="a" * 128,
        now=NOW,
    )
    assert receipt.environment == "development"
    assert verifier.attestation_challenge == registration_challenge.challenge

    action_challenge = service.issue_challenge(
        actor_token=ACTOR_A,
        action=DeviceIntegrityAction.REPORT_SUBMIT,
        body_hash="a" * 64,
        now=NOW,
    )
    proof = IosDeviceIntegrityProof(
        platform="ios",
        challengeId=action_challenge.id,
        keyId=key_id,
        assertion="a" * 64,
    )
    assert service.verify_action(
        actor_token=ACTOR_A,
        action=DeviceIntegrityAction.REPORT_SUBMIT,
        body_hash="a" * 64,
        proof=proof,
        now=NOW,
    ) is True
    assert verifier.assertion_challenge == action_challenge.challenge
    assert store.ios_key(actor_token=ACTOR_A, key_id=key_id).assertion_counter == 1

    with pytest.raises(DeviceIntegrityChallengeError, match="already used"):
        service.verify_action(
            actor_token=ACTOR_A,
            action=DeviceIntegrityAction.REPORT_SUBMIT,
            body_hash="a" * 64,
            proof=proof,
            now=NOW,
        )


def test_ios_service_normalizes_apple_errors_and_missing_configuration(tmp_path) -> None:
    store = DeviceIntegrityStore(
        tmp_path / "integrity.sqlite3",
        actor_hash_key="server-secret-" * 4,
    )
    missing = DeviceIntegrityService(mode="enforced", store=store)
    with pytest.raises(DeviceIntegrityNotConfiguredError, match="Apple"):
        missing.register_ios_key(
            actor_token=ACTOR_A,
            challenge_id="missing",
            key_id="key",
            attestation_object="object",
            now=NOW,
        )
    android_challenge = missing.issue_challenge(
        actor_token=ACTOR_A,
        action=DeviceIntegrityAction.REPORT_SUBMIT,
        body_hash="a" * 64,
        now=NOW,
    )
    with pytest.raises(DeviceIntegrityNotConfiguredError, match="Google"):
        missing.verify_action(
            actor_token=ACTOR_A,
            action=DeviceIntegrityAction.REPORT_SUBMIT,
            body_hash="a" * 64,
            proof=AndroidDeviceIntegrityProof(
                platform="android",
                challengeId=android_challenge.id,
                token="t" * 64,
            ),
            now=NOW,
        )

    verifier = _FakeAppleVerifier()
    verifier.registration_error = True
    service = DeviceIntegrityService(
        mode="enforced",
        store=store,
        apple_verifier=verifier,  # type: ignore[arg-type]
    )
    key_id = base64.b64encode(b"k" * 32).decode()
    challenge = service.issue_challenge(
        actor_token=ACTOR_B,
        action=DeviceIntegrityAction.IOS_REGISTER,
        body_hash=ios_registration_body_hash(key_id),
        now=NOW,
    )
    with pytest.raises(DeviceIntegrityVerificationError, match="registration"):
        service.register_ios_key(
            actor_token=ACTOR_B,
            challenge_id=challenge.id,
            key_id=key_id,
            attestation_object="a" * 128,
            now=NOW,
        )


def test_legacy_challenge_database_is_migrated_for_ios_registration(tmp_path) -> None:
    path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(path) as connection:
        connection.executescript(
            """
            CREATE TABLE integrity_challenges (
              id TEXT PRIMARY KEY,
              actor_hash TEXT NOT NULL,
              action TEXT NOT NULL CHECK(action IN ('report.submit','report.confirm')),
              body_hash TEXT NOT NULL,
              challenge TEXT NOT NULL,
              created_at TEXT NOT NULL,
              expires_at TEXT NOT NULL,
              consumed_at TEXT
            );
            CREATE INDEX idx_integrity_challenges_actor_created
              ON integrity_challenges(actor_hash, created_at);
            CREATE INDEX idx_integrity_challenges_expiry
              ON integrity_challenges(expires_at);
            """
        )
    store = DeviceIntegrityStore(path, actor_hash_key="server-secret-" * 4)
    challenge = store.issue(
        actor_token=ACTOR_A,
        action=DeviceIntegrityAction.IOS_REGISTER,
        body_hash="a" * 64,
        now=NOW,
    )
    assert challenge.action == "ios.register"
