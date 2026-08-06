from datetime import UTC, date, datetime, timedelta

import pytest

from transit_backend.outcomes import JourneyResolution, ResolvedOutcome
from transit_backend.prediction_shadow import (
    HierarchicalOperationModel,
    PredictionAuditStore,
    generate_shadow_predictions,
    time_split_backtest,
)
from transit_backend.schedule_index import ScheduledJourneyOccurrence

START = datetime(2026, 1, 1, 6, tzinfo=UTC)


def _record(
    index: int,
    scheduled_at: datetime,
    outcome: ResolvedOutcome,
    *,
    route_id: str = "route-18",
) -> JourneyResolution:
    return JourneyResolution(
        journey_key=f"jp:{scheduled_at.date().isoformat()}:trip-{index}",
        scheduled_at=scheduled_at,
        route_id=route_id,
        route_label="18" if route_id == "route-18" else "19",
        operator_id="operator-1",
        operator_name="מפעיל",
        mode="bus",
        outcome=outcome,
        confidence=1,
        actual_delay_seconds=0 if outcome == ResolvedOutcome.OPERATED else None,
        reason_code="test",
        evidence_summary={},
        evidence_references={},
        direction_id=0,
    )


def test_one_miss_in_the_same_weekly_slot_remains_a_weak_learning_signal() -> None:
    cutoff = START + timedelta(weeks=9)
    records = [
        _record(
            index,
            START + timedelta(weeks=index),
            ResolvedOutcome.LIKELY_NOT_OPERATED if index == 7 else ResolvedOutcome.OPERATED,
        )
        for index in range(8)
    ]
    records.extend(
        _record(
            100 + index,
            START + timedelta(days=index, hours=2),
            ResolvedOutcome.OPERATED,
        )
        for index in range(30)
    )
    target = _record(999, cutoff, ResolvedOutcome.INSUFFICIENT_EVIDENCE)

    prediction = HierarchicalOperationModel().fit(records, cutoff=cutoff).predict(target)

    assert prediction.probability_not_operated < 0.10
    assert prediction.exact_evidence_count == 8
    assert prediction.route_evidence_count == 38
    assert prediction.status == "eligible"
    assert prediction.features["weekday"] == target.scheduled_at.astimezone().weekday()
    model = HierarchicalOperationModel().fit(records, cutoff=cutoff)
    first_fit = model.predict(target)
    model.fit(records, cutoff=cutoff)
    assert model.predict(target) == first_fit


def test_model_requires_fit_and_valid_half_life() -> None:
    target = _record(1, START, ResolvedOutcome.OPERATED)
    with pytest.raises(RuntimeError, match="fitted"):
        HierarchicalOperationModel().predict(target)
    with pytest.raises(ValueError, match="half-life"):
        HierarchicalOperationModel(half_life_days=0)


def test_strict_future_week_backtest_can_recognize_a_repeated_route_pattern() -> None:
    records = []
    index = 0
    for day in range(140):
        instant = START + timedelta(days=day)
        for _ in range(10):
            records.append(
                _record(index, instant, ResolvedOutcome.LIKELY_NOT_OPERATED)
            )
            index += 1
            records.append(
                _record(index, instant, ResolvedOutcome.OPERATED, route_id="route-19")
            )
            index += 1

    result = time_split_backtest(tuple(records))

    assert len(result.folds) >= 4
    assert result.labeled_count >= 500
    assert result.metrics["labelCoverage"] == 1
    assert result.metrics["noShowPrecision"] == 1
    assert result.metrics["falsePositiveRate"] == 0
    assert result.metrics["brierScore"] < result.metrics["baseBrierScore"]
    assert result.metrics["activationEligibleRoutes"] == ["route-18"]
    assert result.metrics["routeEvaluations"]["route-19"]["activationEligible"] is False
    assert result.status == "shadow_candidate"


def test_unknown_labels_stay_in_coverage_denominator_and_short_history_abstains() -> None:
    records = tuple(
        _record(
            index,
            START + timedelta(days=index),
            ResolvedOutcome.INSUFFICIENT_EVIDENCE,
        )
        for index in range(70)
    )
    result = time_split_backtest(records)
    assert result.status == "insufficient_data"
    assert result.metrics["labelCoverage"] == 0
    assert result.metrics["sourceScheduledCount"] == 70
    assert result.metrics["brierScore"] is None
    assert time_split_backtest(()).status == "insufficient_data"
    with pytest.raises(ValueError, match="windows"):
        time_split_backtest(records, minimum_training_days=1)
    with pytest.raises(ValueError, match="threshold"):
        time_split_backtest(records, risk_threshold=1)


def test_backtest_audit_is_versioned_and_reproducible(tmp_path) -> None:
    result = time_split_backtest(())
    store = PredictionAuditStore(tmp_path / "prediction.sqlite3")
    assert store.latest() is None

    audit_id = store.save(result, created_at=START)
    latest = store.latest()

    assert latest["id"] == audit_id
    assert latest["modelVersion"] == "1.0.0"
    assert latest["modelConfig"]["recencyHalfLifeDays"] == 56
    assert latest["status"] == "insufficient_data"
    exported = store.export_rows()
    assert exported[0]["id"] == audit_id
    assert exported[0]["folds"] == []
    assert exported[0]["model_config"]["timeBucketMinutes"] == 30
    with pytest.raises(ValueError, match="limit"):
        store.export_rows(limit=0)


def test_future_predictions_save_feature_snapshots_idempotently(tmp_path) -> None:
    cutoff = START + timedelta(weeks=9)
    history = tuple(
        _record(index, START + timedelta(weeks=index), ResolvedOutcome.OPERATED)
        for index in range(8)
    )
    occurrence = ScheduledJourneyOccurrence(
        journey_key="jp:2026-03-05:future-trip",
        trip_id="future-trip",
        service_date=date(2026, 3, 5),
        route_id="route-18",
        route_label="18",
        operator_id="operator-1",
        operator_name="מפעיל",
        mode="bus",
        direction_id=0,
        headsign="מרכז",
        first_stop_id="stop-1",
        first_monitoring_ref="100",
        scheduled_at=cutoff,
    )

    predictions = generate_shadow_predictions(history, (occurrence,), cutoff=cutoff)
    store = PredictionAuditStore(tmp_path / "prediction.sqlite3")

    assert predictions[0].risk.status == "learning"
    assert predictions[0].risk.features["routeId"] == "route-18"
    assert store.save_predictions(predictions, created_at=cutoff) == 1
    assert store.save_predictions(predictions, created_at=cutoff) == 0
    exported = store.export_prediction_rows()
    assert exported[0]["journey_key"] == occurrence.journey_key
    assert exported[0]["source_cutoff_at"] == cutoff.isoformat()
    assert exported[0]["features"]["timeBucket"] == 16
    with pytest.raises(ValueError, match="limit"):
        store.export_prediction_rows(limit=0)
