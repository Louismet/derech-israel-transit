from datetime import UTC, datetime, timedelta

from transit_backend.apple_app_attest import VerifiedAppAttestRegistration
from transit_backend.apple_app_attest_risk import (
    AppleAppAttestRiskAssessment,
    AppleAppAttestRiskError,
    AppleAppAttestRiskNotModified,
)
from transit_backend.apple_app_attest_risk_worker import _retry_at, run_once
from transit_backend.device_integrity import DeviceIntegrityStore, DueIosRiskAssessment
from transit_backend.sqlite_runtime import sqlite_connection

NOW = datetime(2026, 8, 7, 5, 30, tzinfo=UTC)
ACTOR_A = "a" * 64
ACTOR_B = "b" * 64


class _RiskClient:
    environment = "development"

    def __init__(self) -> None:
        self.error: AppleAppAttestRiskError | None = None

    def assess(self, receipt, **kwargs):
        assert receipt.startswith(b"receipt")
        assert kwargs["expected_public_key_spki"].startswith(b"public-key")
        assert kwargs["expected_client_hash"].startswith(b"client-hash")
        assert kwargs["now"] == NOW
        if self.error:
            raise self.error
        return AppleAppAttestRiskAssessment(
            receipt=b"refreshed-receipt",
            metric=3,
            created_at=NOW,
            not_before=NOW + timedelta(days=1),
            expires_at=NOW + timedelta(days=60),
        )


def _registration(suffix: bytes) -> VerifiedAppAttestRegistration:
    return VerifiedAppAttestRegistration(
        public_key_spki=b"public-key-" + suffix,
        receipt=b"receipt-" + suffix,
        environment="development",
        client_data_hash=b"client-hash-" + suffix,
        receipt_created_at=NOW,
        receipt_expires_at=NOW + timedelta(days=60),
    )


def test_worker_records_metrics_and_keeps_failures_out_of_report_strength(tmp_path) -> None:
    store = DeviceIntegrityStore(
        tmp_path / "integrity.sqlite3",
        actor_hash_key="server-secret-" * 4,
    )
    store.register_ios_key(
        actor_token=ACTOR_A,
        key_id="risk-key-a",
        registration=_registration(b"a"),
        now=NOW,
    )
    client = _RiskClient()
    successful = run_once(store, client, now=NOW)
    assert successful.requested == successful.succeeded == 1
    assert successful.failed == 0
    assert successful.maximum_metric == 3

    store.register_ios_key(
        actor_token=ACTOR_B,
        key_id="risk-key-b",
        registration=_registration(b"b"),
        now=NOW,
    )
    client.error = AppleAppAttestRiskError("AppleRiskRateLimited", retryable=True)
    failed = run_once(store, client, now=NOW)
    assert failed.requested == failed.failed == 1
    assert failed.succeeded == 0
    assert failed.maximum_metric is None
    with sqlite_connection(store.path) as connection:
        rows = connection.execute(
            """
            SELECT risk_metric, risk_last_error, assertion_counter
            FROM ios_app_attest_keys ORDER BY registered_at, key_id_hash
            """
        ).fetchall()
    assert sorted(row[0] for row in rows if row[0] is not None) == [3]
    assert any(row[1] == "AppleRiskRateLimited" for row in rows)
    assert all(row[2] == 0 for row in rows)


def test_worker_retry_policy_is_bounded_by_receipt_expiry() -> None:
    candidate = DueIosRiskAssessment(
        key_id_hash="hash",
        public_key_spki=b"key",
        receipt=b"receipt",
        client_data_hash=b"client",
        environment="development",
        attempt_count=3,
        receipt_expires_at=NOW + timedelta(hours=2),
    )
    assert _retry_at(
        candidate,
        AppleAppAttestRiskError("network", retryable=True),
        now=NOW,
    ) == NOW + timedelta(hours=1)
    assert _retry_at(candidate, AppleAppAttestRiskNotModified(), now=NOW) == (
        NOW + timedelta(hours=1)
    )
    assert _retry_at(
        candidate,
        AppleAppAttestRiskError("invalid", retryable=False),
        now=NOW,
    ) == candidate.receipt_expires_at


def test_worker_rejects_naive_runtime_clock(tmp_path) -> None:
    store = DeviceIntegrityStore(
        tmp_path / "integrity.sqlite3",
        actor_hash_key="server-secret-" * 4,
    )
    try:
        run_once(store, _RiskClient(), now=NOW.replace(tzinfo=None))
    except ValueError as error:
        assert "timezone" in str(error)
    else:  # pragma: no cover - defensive assertion
        raise AssertionError("naive worker clock was accepted")
