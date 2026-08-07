import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from .config import get_settings
from .coordination_monitoring import (
    CoordinationMonitor,
    CoordinationMonitoringStore,
)

LOGGER = logging.getLogger("derech.coordination-monitoring")


@dataclass(frozen=True)
class CoordinationMonitoringRun:
    evaluated: int
    learning: int
    normal: int
    observe: int
    review: int
    snapshots_removed: int
    fingerprints_removed: int


def run_once(
    monitor: CoordinationMonitor,
    store: CoordinationMonitoringStore,
    *,
    now: datetime | None = None,
    revisit_hours: int = 24,
) -> CoordinationMonitoringRun:
    if not 1 <= revisit_hours <= 168:
        raise ValueError("Coordination revisit window must be between 1 and 168 hours")
    instant = _aware_utc(now or datetime.now(UTC))
    closed_end = instant.replace(minute=0, second=0, microsecond=0)
    counts = {"learning": 0, "normal": 0, "observe": 0, "review": 0}
    for offset in range(revisit_hours, 0, -1):
        start = closed_end - timedelta(hours=offset)
        snapshot = monitor.evaluate(start, start + timedelta(hours=1), evaluated_at=instant)
        counts[snapshot.status] += 1
    maintenance = store.maintain(now=instant)
    return CoordinationMonitoringRun(
        evaluated=revisit_hours,
        learning=counts["learning"],
        normal=counts["normal"],
        observe=counts["observe"],
        review=counts["review"],
        snapshots_removed=maintenance.snapshots_removed,
        fingerprints_removed=maintenance.fingerprints_removed,
    )


def main() -> None:  # pragma: no cover - long-running operations entry point
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = get_settings()
    if not settings.coordination_monitoring_configured:
        raise SystemExit(
            "Coordination monitoring, report history, and its backend key are required"
        )
    store = CoordinationMonitoringStore(
        settings.coordination_monitoring_path,
        retention_days=settings.coordination_monitoring_retention_days,
        fingerprint_retention_days=(
            settings.coordination_fingerprint_retention_days
        ),
    )
    monitor = CoordinationMonitor(
        report_store_path=settings.report_store_path,
        device_integrity_store_path=settings.device_integrity_store_path,
        output_store=store,
        fingerprint_key=settings.report_actor_hash_key or "",
        minimum_baseline_samples=(
            settings.coordination_monitoring_minimum_baseline_samples
        ),
    )
    while True:
        try:
            run = run_once(
                monitor,
                store,
                revisit_hours=settings.coordination_monitoring_revisit_hours,
            )
            LOGGER.info(
                "coordination_monitoring evaluated=%s learning=%s normal=%s "
                "observe=%s review=%s snapshots_removed=%s fingerprints_removed=%s",
                run.evaluated,
                run.learning,
                run.normal,
                run.observe,
                run.review,
                run.snapshots_removed,
                run.fingerprints_removed,
            )
        except Exception:
            LOGGER.exception("coordination_monitoring_failed")
        time.sleep(settings.coordination_monitoring_interval_seconds)


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("Timestamp must include a timezone")
    return value.astimezone(UTC)


if __name__ == "__main__":  # pragma: no cover
    main()
