import json
import logging
import time
from dataclasses import asdict
from datetime import UTC, datetime

from .accountability import OutcomeStore
from .config import get_settings
from .prediction_activation import ActivationPolicy, PredictionActivationStore
from .prediction_forecast import (
    run_recurring_prediction_forecast,
    seconds_until_next_forecast,
)
from .prediction_shadow import PredictionAuditStore
from .schedule_index import INDEX_FILE, ScheduleIndex

LOGGER = logging.getLogger("derech.prediction-forecast")


def main() -> None:  # pragma: no cover - long-running operations entry point
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = get_settings()
    index_path = settings.gtfs_data_dir / INDEX_FILE
    if not settings.prediction_forecast_configured or not index_path.exists():
        raise SystemExit(
            "Recurring prediction forecasts require the explicit flag, accountability, "
            "an outcome store, and the national schedule index"
        )
    outcome_store = OutcomeStore(settings.outcome_store_path)
    prediction_store = PredictionAuditStore(settings.prediction_audit_path)
    activation_store = PredictionActivationStore(
        settings.prediction_audit_path,
        policy=ActivationPolicy(
            maximum_forecast_age_hours=settings.prediction_maximum_forecast_age_hours
        ),
    )
    schedule_index = ScheduleIndex(index_path)
    while True:
        try:
            run = run_recurring_prediction_forecast(
                outcome_store,
                schedule_index,
                prediction_store,
                activation_store,
                interval_seconds=settings.prediction_forecast_interval_seconds,
                horizon_hours=settings.prediction_forecast_horizon_hours,
                history_days=settings.prediction_history_days,
                maximum_occurrences=settings.prediction_forecast_maximum_occurrences,
            )
            LOGGER.info(
                "prediction_forecast_run %s",
                json.dumps(asdict(run), sort_keys=True, default=str),
            )
        except Exception:
            LOGGER.exception("prediction_forecast_run_failed")
        time.sleep(
            seconds_until_next_forecast(
                datetime.now(UTC),
                settings.prediction_forecast_interval_seconds,
            )
        )


if __name__ == "__main__":  # pragma: no cover
    main()
