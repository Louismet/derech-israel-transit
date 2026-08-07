import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from transit_backend.outcomes import JourneyResolution, ResolvedOutcome
from transit_backend.prediction_activation import (
    ActivationPolicy,
    PredictionActivationError,
    PredictionActivationStore,
)
from transit_backend.prediction_shadow import (
    OperationBacktest,
    OperationRiskPrediction,
    PredictionAuditStore,
    ShadowJourneyPrediction,
)
from transit_backend.sqlite_runtime import sqlite_connection

NOW = datetime(2026, 8, 7, 8, tzinfo=UTC)


def _candidate_audit(path, *, eligible: bool = True) -> str:
    gates = {
        "minimumResolvedOccurrences": True,
        "minimumTimeFolds": True,
        "minimumLabelCoverage": True,
        "minimumNoShowPrecision": True,
        "maximumFalsePositiveRate": True,
        "betterThanBaseBrier": True,
        "maximumCalibrationError": True,
        "atLeastOneSafeRoute": True,
    }
    result = OperationBacktest(
        model_name="hierarchical-operation-risk",
        model_version="1.0.0",
        feature_schema_version="operation-risk-v1",
        model_config={"riskThreshold": 0.20},
        training_start="2026-01-01T00:00:00+00:00",
        training_end="2026-06-01T00:00:00+00:00",
        test_start="2026-06-01T00:00:00+00:00",
        test_end="2026-08-01T00:00:00+00:00",
        scheduled_count=1000,
        labeled_count=950,
        folds=(),
        metrics={
            "routeEvaluations": {
                "route-18": {
                    "mode": "bus",
                    "activationEligible": eligible,
                    "noShowPrecision": 0.98,
                    "falsePositiveRate": 0.001,
                }
            },
            "activationEligibleRoutes": ["route-18"] if eligible else [],
        },
        quality_gates=gates,
        status="shadow_candidate",
    )
    return PredictionAuditStore(path).save(result, created_at=NOW - timedelta(hours=1))


def _prediction(
    index: int,
    *,
    probability: float,
    uncertainty: float = 0.02,
    cutoff: datetime = NOW - timedelta(minutes=5),
) -> ShadowJourneyPrediction:
    scheduled = NOW + timedelta(minutes=60 + index)
    return ShadowJourneyPrediction(
        journey_key=f"jp:2026-08-07:trip-{index}",
        scheduled_at=scheduled,
        route_id="route-18",
        route_label="18",
        operator_id="operator-1",
        operator_name="מפעיל",
        mode="bus",
        direction_id=0,
        source_cutoff_at=cutoff,
        risk=OperationRiskPrediction(
            probability_not_operated=probability,
            probability_operated=1 - probability,
            uncertainty=uncertainty,
            status="eligible",
            exact_evidence_count=20,
            route_evidence_count=300,
            base_risk=0.05,
            features={"routeId": "route-18", "mode": "bus"},
        ),
    )


def _outcome(index: int, outcome: ResolvedOutcome) -> JourneyResolution:
    return JourneyResolution(
        journey_key=f"jp:2026-08-07:trip-{index}",
        scheduled_at=NOW + timedelta(minutes=60 + index),
        route_id="route-18",
        route_label="18",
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


def _activated_store(path) -> PredictionActivationStore:
    audit_id = _candidate_audit(path)
    store = PredictionActivationStore(path)
    activation = store.activate(
        "route-18",
        "bus",
        audit_id=audit_id,
        activated_at=NOW - timedelta(minutes=1),
    )
    assert activation["state"] == "active"
    return store


def test_activation_requires_global_route_and_mode_quality_gates(tmp_path) -> None:
    path = tmp_path / "prediction.sqlite3"
    audit_id = _candidate_audit(path, eligible=False)
    store = PredictionActivationStore(path)

    with pytest.raises(PredictionActivationError, match="route-level"):
        store.activate("route-18", "bus", audit_id=audit_id)
    with pytest.raises(ValueError, match="mode"):
        store.activate("route-18", "walk", audit_id=audit_id)
    with pytest.raises(PredictionActivationError, match="No matching"):
        store.activate("route-18", "bus", audit_id="missing")

    incompatible = PredictionActivationStore(
        path,
        policy=ActivationPolicy(risk_threshold=0.25),
    )
    eligible_audit = _candidate_audit(path)
    with pytest.raises(PredictionActivationError, match="risk threshold"):
        incompatible.activate("route-18", "bus", audit_id=eligible_audit)


def test_activation_rejects_invalid_inputs_failed_global_gate_and_parallel_model(
    tmp_path,
) -> None:
    path = tmp_path / "prediction.sqlite3"
    first_audit = _candidate_audit(path)
    store = PredictionActivationStore(path)
    with pytest.raises(ValueError, match="route identifier"):
        store.activate(" ", "bus", audit_id=first_audit)
    with pytest.raises(PredictionActivationError, match="mode does not match"):
        store.activate("route-18", "rail", audit_id=first_audit)

    with sqlite_connection(path) as connection:
        connection.execute(
            "UPDATE operation_backtests SET gates_json = ? WHERE id = ?",
            (json.dumps({"minimumResolvedOccurrences": False}), first_audit),
        )
    with pytest.raises(PredictionActivationError, match="global quality"):
        store.activate("route-18", "bus", audit_id=first_audit)

    second_audit = _candidate_audit(path)
    active = store.activate(
        "route-18",
        "bus",
        audit_id=second_audit,
        activated_at=NOW.replace(tzinfo=None),
    )
    assert store.activate("route-18", "bus", audit_id=second_audit)["id"] == active["id"]
    third_audit = _candidate_audit(path)
    with pytest.raises(PredictionActivationError, match="already active"):
        store.activate("route-18", "bus", audit_id=third_audit)


def test_advisory_is_separate_conservative_fresh_and_suppressed_by_live_evidence(
    tmp_path,
) -> None:
    path = tmp_path / "prediction.sqlite3"
    store = _activated_store(path)
    PredictionAuditStore(path).save_predictions(
        (
            _prediction(1, probability=0.35, uncertainty=0.05),
            _prediction(2, probability=0.35, uncertainty=0.20),
            _prediction(
                3,
                probability=0.35,
                uncertainty=0.05,
                cutoff=NOW - timedelta(hours=7),
            ),
        ),
        created_at=NOW,
    )

    advisory = store.advisory_for_journey_point(
        "jp:2026-08-07:trip-1:4",
        now=NOW,
        channel="nearby",
    )
    assert advisory is not None
    assert advisory.status == "higher_risk"
    assert "אינה הודעת ביטול" in advisory.message
    assert advisory.as_api()["riskLevel"] == "elevated"
    assert (
        store.advisory_for_journey_point(
            "jp:2026-08-07:trip-1:4",
            now=NOW,
            channel="api",
            current_status="live",
        )
        is None
    )
    assert store.advisory_for_journey_point("jp:2026-08-07:trip-2:1", now=NOW) is None
    assert store.advisory_for_journey_point("jp:2026-08-07:trip-3:1", now=NOW) is None
    with pytest.raises(ValueError, match="journey-point"):
        store.advisory_for_journey_point("invalid", now=NOW)
    with pytest.raises(ValueError, match="journey-point"):
        store.advisory_for_journey_point("jp:2026-08-07:trip:stop", now=NOW)
    with pytest.raises(ValueError, match="channel"):
        store.advisory_for_journey_point(
            "jp:2026-08-07:trip-1:4",
            now=NOW,
            channel="email",
        )


def test_learning_and_closed_window_decisions_are_recorded_without_warning(tmp_path) -> None:
    path = tmp_path / "prediction.sqlite3"
    store = _activated_store(path)
    eligible = _prediction(20, probability=0.35, cutoff=NOW + timedelta(hours=3, minutes=55))
    learning = replace(
        _prediction(21, probability=0.90),
        risk=replace(_prediction(21, probability=0.90).risk, status="learning"),
    )
    PredictionAuditStore(path).save_predictions((eligible, learning), created_at=NOW)

    assert store.advisory_for_journey_point(
        "jp:2026-08-07:trip-20:1",
        now=NOW + timedelta(hours=4),
    ) is None
    assert store.advisory_for_journey_point(
        "jp:2026-08-07:trip-21:1",
        now=NOW,
    ) is None
    reasons = {item["reason_code"] for item in store.export_decision_rows()}
    assert {"journey_window_closed", "model_learning"} <= reasons


def test_monitoring_keeps_a_precise_calibrated_activation_active(tmp_path) -> None:
    path = tmp_path / "prediction.sqlite3"
    store = _activated_store(path)
    predictions = tuple(
        _prediction(index, probability=0.90 if index < 5 else 0.001)
        for index in range(100)
    )
    PredictionAuditStore(path).save_predictions(predictions, created_at=NOW)
    for index in range(100):
        store.advisory_for_journey_point(
            f"jp:2026-08-07:trip-{index}:1",
            now=NOW,
            channel="nearby",
        )
    outcomes = tuple(
        _outcome(
            index,
            ResolvedOutcome.LIKELY_NOT_OPERATED
            if index < 5
            else ResolvedOutcome.OPERATED,
        )
        for index in range(100)
    )

    review = store.review(
        store.active_activations()[0]["id"],
        outcomes,
        reviewed_at=NOW + timedelta(hours=4),
    )

    assert review.status == "healthy"
    assert review.metrics["warningPrecision"] == 1
    assert review.metrics["publishedWarnings"] == 5
    assert review.metrics["brierScore"] < review.metrics["baseBrierScore"]
    assert store.active_activations()[0]["state"] == "active"
    assert len(store.export_activation_rows()) == 1
    assert sum(item["warning_issued"] for item in store.export_decision_rows()) == 5
    assert store.export_review_rows()[0]["status"] == "healthy"


def test_false_positive_circuit_breaker_rolls_the_route_back(tmp_path) -> None:
    path = tmp_path / "prediction.sqlite3"
    store = _activated_store(path)
    predictions = tuple(
        _prediction(index, probability=0.90 if index < 5 else 0.001)
        for index in range(100)
    )
    PredictionAuditStore(path).save_predictions(predictions, created_at=NOW)
    for index in range(100):
        store.advisory_for_journey_point(
            f"jp:2026-08-07:trip-{index}:1",
            now=NOW,
            channel="push",
        )
    outcomes = tuple(
        _outcome(
            index,
            ResolvedOutcome.OPERATED
            if index in {0, 1} or index >= 5
            else ResolvedOutcome.LIKELY_NOT_OPERATED,
        )
        for index in range(100)
    )
    activation_id = store.active_activations()[0]["id"]

    review = store.review(
        activation_id,
        outcomes,
        reviewed_at=NOW + timedelta(hours=4),
    )

    assert review.status == "rolled_back"
    assert review.reason_code == "emergency_false_positive_circuit_breaker"
    assert review.metrics["publishedFalsePositives"] == 2
    assert store.active_activations() == ()
    assert store.advisory_for_journey_point(
        "jp:2026-08-07:trip-2:1", now=NOW, channel="api"
    ) is None


def test_monitoring_rolls_back_on_a_normal_quality_gate_and_rejects_re_review(
    tmp_path,
) -> None:
    path = tmp_path / "prediction.sqlite3"
    store = _activated_store(path)
    PredictionAuditStore(path).save_predictions(
        tuple(
            _prediction(index, probability=0.90 if index < 5 else 0.001)
            for index in range(100)
        ),
        created_at=NOW,
    )
    for index in range(100):
        store.advisory_for_journey_point(
            f"jp:2026-08-07:trip-{index}:1",
            now=NOW,
            channel="nearby",
        )
    outcomes = tuple(
        _outcome(
            index,
            ResolvedOutcome.OPERATED
            if index == 0 or index >= 5
            else ResolvedOutcome.LIKELY_NOT_OPERATED,
        )
        for index in range(100)
    )
    activation_id = store.active_activations()[0]["id"]

    review = store.review(
        activation_id,
        outcomes,
        reviewed_at=NOW + timedelta(hours=4),
    )

    assert review.status == "rolled_back"
    assert review.reason_code == "monitoring_gate_failed_minimum_warning_precision"
    with pytest.raises(PredictionActivationError, match="active model"):
        store.review(activation_id, outcomes, reviewed_at=NOW + timedelta(hours=5))
    with pytest.raises(PredictionActivationError, match="does not exist"):
        store.review("missing", (), reviewed_at=NOW)


def test_monitoring_records_an_incomplete_unlabeled_sample(tmp_path) -> None:
    path = tmp_path / "prediction.sqlite3"
    store = _activated_store(path)
    PredictionAuditStore(path).save_predictions(
        (_prediction(1, probability=0.35),),
        created_at=NOW,
    )
    store.advisory_for_journey_point("jp:2026-08-07:trip-1:1", now=NOW)

    review = store.review(
        store.active_activations()[0]["id"],
        (),
        reviewed_at=NOW + timedelta(hours=4),
    )

    assert review.status == "insufficient_data"
    assert review.reason_code == "monitoring_sample_incomplete"
    assert review.metrics["labelCoverage"] == 0


def test_policy_and_export_limits_are_validated(tmp_path) -> None:
    with pytest.raises(ValueError, match="risk threshold"):
        ActivationPolicy(risk_threshold=1)
    with pytest.raises(ValueError, match="Forecast age"):
        ActivationPolicy(maximum_forecast_age_hours=25)
    with pytest.raises(ValueError, match="at least 20"):
        ActivationPolicy(minimum_matured_decisions=19)
    with pytest.raises(ValueError, match="signal counts"):
        ActivationPolicy(minimum_model_signals=0)
    with pytest.raises(ValueError, match="probabilities"):
        ActivationPolicy(minimum_label_coverage=1.1)
    store = PredictionActivationStore(tmp_path / "prediction.sqlite3")
    with pytest.raises(ValueError, match="limit"):
        store.export_activation_rows(limit=0)
    with pytest.raises(ValueError, match="limit"):
        store.export_review_rows(limit=0)
    with pytest.raises(ValueError, match="limit"):
        store.export_decision_rows(limit=0)
