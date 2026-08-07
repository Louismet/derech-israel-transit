import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from transit_backend.device_integrity import (
    DeviceIntegrityChallengeError,
    DeviceIntegrityRateLimitError,
    DeviceIntegrityRequiredError,
    DeviceIntegrityService,
    DeviceIntegrityStore,
    DeviceIntegrityVerificationError,
    GooglePlayIntegrityVerifier,
    report_confirmation_body_hash,
    report_submission_body_hash,
    validate_play_integrity_payload,
)
from transit_backend.models import (
    Coordinate,
    DeviceIntegrityAction,
    DeviceIntegrityProof,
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
    proof = DeviceIntegrityProof(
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
