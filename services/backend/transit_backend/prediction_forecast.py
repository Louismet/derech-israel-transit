from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from .accountability import OutcomeStore
from .prediction_activation import PredictionActivationStore
from .prediction_shadow import PredictionAuditStore, generate_shadow_predictions
from .schedule_index import ScheduledJourneyOccurrence, ScheduleIndex


@dataclass(frozen=True)
class SavedPredictionForecast:
    target_count: int
    saved_count: int
    status_counts: dict[str, int]
    maximum_historical_risk: float | None


@dataclass(frozen=True)
class RecurringPredictionForecastRun:
    cutoff_at: datetime
    history_start: datetime
    target_start: datetime
    target_end: datetime
    scheduled_count: int
    target_count: int
    active_route_count: int
    active_target_count: int
    shadow_target_count: int
    saved_count: int
    status_counts: dict[str, int]
    maximum_historical_risk: float | None
    publication_status: str


def save_prediction_forecast(
    history,
    occurrences: Iterable[ScheduledJourneyOccurrence],
    store: PredictionAuditStore,
    *,
    cutoff: datetime,
) -> SavedPredictionForecast:
    targets = tuple(occurrences)
    predictions = generate_shadow_predictions(history, targets, cutoff=cutoff)
    saved = store.save_predictions(predictions)
    counts = Counter(item.risk.status for item in predictions)
    return SavedPredictionForecast(
        target_count=len(predictions),
        saved_count=saved,
        status_counts=dict(sorted(counts.items())),
        maximum_historical_risk=max(
            (item.risk.probability_not_operated for item in predictions),
            default=None,
        ),
    )


def run_recurring_prediction_forecast(
    outcome_store: OutcomeStore,
    schedule_index: ScheduleIndex,
    prediction_store: PredictionAuditStore,
    activation_store: PredictionActivationStore,
    *,
    now: datetime | None = None,
    interval_seconds: int = 10_800,
    horizon_hours: int = 24,
    history_days: int = 180,
    maximum_occurrences: int = 250_000,
) -> RecurringPredictionForecastRun:
    if interval_seconds not in range(900, 21_601):
        raise ValueError("Prediction interval must be between 15 minutes and six hours")
    if horizon_hours not in range(1, 25):
        raise ValueError("Prediction horizon must be between one and 24 hours")
    if history_days not in range(56, 731):
        raise ValueError("Prediction history must be between 56 and 730 days")
    if maximum_occurrences not in range(1_000, 500_001):
        raise ValueError("Maximum forecast occurrences must be between 1000 and 500000")

    cutoff = aligned_forecast_cutoff(now or datetime.now(UTC), interval_seconds)
    target_start = cutoff
    target_end = cutoff + timedelta(hours=horizon_hours)
    history_start = cutoff - timedelta(days=history_days)
    shadow_slice_start = max(
        target_start,
        target_end - timedelta(seconds=interval_seconds),
    )
    active_routes = {
        (activation["routeId"], activation["mode"])
        for activation in activation_store.active_activations()
    }
    scheduled = tuple(
        schedule_index.journey_occurrences(
            target_start,
            target_end,
            limit=maximum_occurrences,
        )
    )
    if len(scheduled) >= maximum_occurrences:
        raise RuntimeError(
            "National forecast occurrence limit was reached; refusing a partial forecast"
        )
    selected = tuple(
        occurrence
        for occurrence in scheduled
        if (occurrence.route_id, occurrence.mode) in active_routes
        or _aware_utc(occurrence.scheduled_at) >= shadow_slice_start
    )
    active_target_count = sum(
        (item.route_id, item.mode) in active_routes for item in selected
    )
    history = outcome_store.latest(history_start, cutoff)
    saved = save_prediction_forecast(
        history,
        selected,
        prediction_store,
        cutoff=cutoff,
    )
    return RecurringPredictionForecastRun(
        cutoff_at=cutoff,
        history_start=history_start,
        target_start=target_start,
        target_end=target_end,
        scheduled_count=len(scheduled),
        target_count=saved.target_count,
        active_route_count=len(active_routes),
        active_target_count=active_target_count,
        shadow_target_count=saved.target_count - active_target_count,
        saved_count=saved.saved_count,
        status_counts=saved.status_counts,
        maximum_historical_risk=saved.maximum_historical_risk,
        publication_status=(
            "controlled_activation_only" if active_routes else "shadow_only"
        ),
    )


def aligned_forecast_cutoff(value: datetime, interval_seconds: int) -> datetime:
    instant = _aware_utc(value)
    epoch_seconds = int(instant.timestamp())
    return datetime.fromtimestamp(
        epoch_seconds - (epoch_seconds % interval_seconds),
        tz=UTC,
    )


def seconds_until_next_forecast(value: datetime, interval_seconds: int) -> float:
    instant = _aware_utc(value)
    next_cutoff = aligned_forecast_cutoff(instant, interval_seconds) + timedelta(
        seconds=interval_seconds
    )
    return max(1.0, (next_cutoff - instant).total_seconds())


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
