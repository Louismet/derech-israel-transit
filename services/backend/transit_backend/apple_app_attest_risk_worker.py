import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from .apple_app_attest_receipt import AppleAppAttestReceiptVerifier
from .apple_app_attest_risk import AppleAppAttestRiskClient, AppleAppAttestRiskError
from .config import get_settings
from .device_integrity import DeviceIntegrityStore, DueIosRiskAssessment

LOGGER = logging.getLogger("derech.app-attest-risk")


@dataclass(frozen=True)
class AppAttestRiskRun:
    requested: int
    succeeded: int
    failed: int
    maximum_metric: int | None


def run_once(
    store: DeviceIntegrityStore,
    client: AppleAppAttestRiskClient,
    *,
    now: datetime | None = None,
    batch_size: int = 50,
    lease_seconds: int = 300,
) -> AppAttestRiskRun:
    instant = _aware_utc(now or datetime.now(UTC))
    candidates = store.claim_due_ios_risk_assessments(
        now=instant,
        environment=client.environment,
        limit=batch_size,
        lease_seconds=lease_seconds,
    )
    succeeded = failed = 0
    metrics: list[int] = []
    for candidate in candidates:
        try:
            assessment = client.assess(
                candidate.receipt,
                expected_public_key_spki=candidate.public_key_spki,
                expected_client_hash=candidate.client_data_hash,
                now=instant,
            )
        except AppleAppAttestRiskError as error:
            store.record_ios_risk_failure(
                key_id_hash=candidate.key_id_hash,
                error_code=error.code,
                next_attempt_at=_retry_at(candidate, error, now=instant),
                now=instant,
            )
            failed += 1
            continue
        store.record_ios_risk_success(
            key_id_hash=candidate.key_id_hash,
            receipt=assessment.receipt,
            metric=assessment.metric,
            receipt_created_at=assessment.created_at,
            receipt_not_before=assessment.not_before,
            receipt_expires_at=assessment.expires_at,
            now=instant,
        )
        succeeded += 1
        metrics.append(assessment.metric)
    return AppAttestRiskRun(
        requested=len(candidates),
        succeeded=succeeded,
        failed=failed,
        maximum_metric=max(metrics) if metrics else None,
    )


def main() -> None:  # pragma: no cover - long-running operations entry point
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = get_settings()
    if not settings.apple_app_attest_risk_configured:
        raise SystemExit(
            "App Attest risk monitoring and its DeviceCheck credentials are required"
        )
    receipt_verifier = AppleAppAttestReceiptVerifier(
        app_id=settings.apple_app_attest_app_id or "",
        environment=settings.apple_app_attest_environment,
        root_certificate_path=settings.apple_app_attest_receipt_root_certificate_path,
    )
    client = AppleAppAttestRiskClient(
        team_id=settings.apple_app_attest_team_id or "",
        key_id=settings.apple_app_attest_key_id or "",
        private_key_path=settings.apple_app_attest_private_key_path or "",
        environment=settings.apple_app_attest_environment,
        receipt_verifier=receipt_verifier,
        timeout_seconds=settings.apple_app_attest_risk_timeout_seconds,
    )
    store = DeviceIntegrityStore(
        settings.device_integrity_store_path,
        actor_hash_key=settings.report_actor_hash_key or "",
        challenge_ttl_seconds=settings.device_integrity_challenge_ttl_seconds,
        maximum_challenges=settings.report_maximum_attempts,
    )
    while True:
        try:
            run = run_once(
                store,
                client,
                batch_size=settings.apple_app_attest_risk_batch_size,
                lease_seconds=settings.apple_app_attest_risk_lease_seconds,
            )
            if run.requested:
                LOGGER.info(
                    "app_attest_risk_batch requested=%s succeeded=%s failed=%s max_metric=%s",
                    run.requested,
                    run.succeeded,
                    run.failed,
                    run.maximum_metric,
                )
        except Exception:
            LOGGER.exception("app_attest_risk_batch_failed")
        time.sleep(settings.apple_app_attest_risk_interval_seconds)


def _retry_at(
    candidate: DueIosRiskAssessment,
    error: AppleAppAttestRiskError,
    *,
    now: datetime,
) -> datetime:
    if error.code == "AppleRiskNotModified":
        delay = timedelta(hours=1)
    elif error.retryable:
        exponent = min(max(candidate.attempt_count - 1, 0), 6)
        delay = timedelta(minutes=min(24 * 60, 15 * (2**exponent)))
    else:
        delay = timedelta(hours=24)
    retry_at = now + delay
    if retry_at >= candidate.receipt_expires_at:
        return max(now + timedelta(minutes=1), candidate.receipt_expires_at)
    return retry_at


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("Timestamp must include a timezone")
    return value.astimezone(UTC)


if __name__ == "__main__":  # pragma: no cover
    main()
