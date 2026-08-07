import json
import logging
import time
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from .accountability import AccountabilityPipeline, AccountabilityRun
from .accountability_runtime import build_accountability_pipeline
from .config import get_settings
from .report_store import ReportMaintenance

ISRAEL_TIME = ZoneInfo("Asia/Jerusalem")
LOGGER = logging.getLogger("derech.accountability")


def resolution_window(now: datetime, revisit_hours: int) -> tuple[datetime, datetime]:
    local_now = _aware_utc(now).astimezone(ISRAEL_TIME)
    end = local_now.replace(minute=0, second=0, microsecond=0)
    return end - timedelta(hours=revisit_hours), end


def run_once(
    pipeline: AccountabilityPipeline,
    *,
    now: datetime | None = None,
    revisit_hours: int = 6,
) -> AccountabilityRun:
    instant = _aware_utc(now or datetime.now(UTC))
    start, end = resolution_window(instant, revisit_hours)
    return pipeline.resolve_window(start, end, now=instant)


def run_report_maintenance(
    pipeline: AccountabilityPipeline,
    *,
    now: datetime | None = None,
) -> ReportMaintenance | None:
    store = pipeline.report_store
    if store is None:
        return None
    return store.maintain(now=_aware_utc(now or datetime.now(UTC)))


def main() -> None:  # pragma: no cover - long-running operations entry point
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = get_settings()
    if not settings.accountability_enabled:
        raise SystemExit("ACCOUNTABILITY_ENABLED must be true before the worker can run")
    pipeline = build_accountability_pipeline(settings)
    while True:
        instant = datetime.now(UTC)
        try:
            run = run_once(
                pipeline,
                now=instant,
                revisit_hours=settings.accountability_revisit_hours,
            )
            LOGGER.info(
                "accountability_run %s",
                json.dumps(asdict(run), ensure_ascii=False, default=str),
            )
        except Exception:
            LOGGER.exception("accountability_run_failed")
        try:
            maintenance = run_report_maintenance(pipeline, now=instant)
            if maintenance and maintenance.changed_count:
                LOGGER.info(
                    "report_maintenance %s",
                    json.dumps(asdict(maintenance), ensure_ascii=False),
                )
        except Exception:
            LOGGER.exception("report_maintenance_failed")
        time.sleep(settings.accountability_worker_interval_seconds)


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


if __name__ == "__main__":  # pragma: no cover
    main()
