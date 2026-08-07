import json
import logging
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from .accountability import OutcomeStore
from .config import get_settings
from .prediction_activation import ActivationPolicy, ActivationReview, PredictionActivationStore

LOGGER = logging.getLogger("derech.prediction-activation")


@dataclass(frozen=True)
class ActivationMonitoringRun:
    reviewed: int
    healthy: int
    insufficient_data: int
    rolled_back: int


def review_active_predictions(
    store: PredictionActivationStore,
    outcome_store: OutcomeStore,
    *,
    now: datetime | None = None,
) -> tuple[ActivationReview, ...]:
    instant = _aware_utc(now or datetime.now(UTC))
    reviews = []
    for activation in store.active_activations():
        activated_at = _aware_utc(datetime.fromisoformat(activation["activatedAt"]))
        outcomes = outcome_store.latest(
            activated_at,
            instant,
            route_id=activation["routeId"],
        )
        reviews.append(
            store.review(
                activation["id"],
                outcomes,
                reviewed_at=instant,
            )
        )
    return tuple(reviews)


def summarize_reviews(reviews: tuple[ActivationReview, ...]) -> ActivationMonitoringRun:
    return ActivationMonitoringRun(
        reviewed=len(reviews),
        healthy=sum(item.status == "healthy" for item in reviews),
        insufficient_data=sum(item.status == "insufficient_data" for item in reviews),
        rolled_back=sum(item.status == "rolled_back" for item in reviews),
    )


def main() -> None:  # pragma: no cover - long-running operations entry point
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = get_settings()
    if not settings.prediction_activation_configured:
        raise SystemExit(
            "Prediction activation requires its explicit flag and existing audit/outcome stores"
        )
    activation_store = PredictionActivationStore(
        settings.prediction_audit_path,
        policy=ActivationPolicy(
            maximum_forecast_age_hours=settings.prediction_maximum_forecast_age_hours
        ),
    )
    outcome_store = OutcomeStore(settings.outcome_store_path)
    while True:
        try:
            reviews = review_active_predictions(activation_store, outcome_store)
            run = summarize_reviews(reviews)
            LOGGER.info(
                "prediction_activation_review %s",
                json.dumps(asdict(run), sort_keys=True),
            )
            for review in reviews:
                if review.status == "rolled_back":
                    LOGGER.error(
                        "prediction_activation_rolled_back activation_id=%s reason=%s",
                        review.activation_id,
                        review.reason_code,
                    )
        except Exception:
            LOGGER.exception("prediction_activation_review_failed")
        time.sleep(settings.prediction_activation_review_interval_seconds)


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


if __name__ == "__main__":  # pragma: no cover
    main()
