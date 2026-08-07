from datetime import UTC, datetime

from transit_backend.prediction_activation import ActivationReview
from transit_backend.prediction_activation_worker import (
    review_active_predictions,
    summarize_reviews,
)

NOW = datetime(2026, 8, 7, 12, tzinfo=UTC)


def test_activation_worker_scopes_outcomes_and_summarizes_rollbacks() -> None:
    class Outcomes:
        def latest(self, start, end, *, route_id):
            assert start == datetime(2026, 8, 1, tzinfo=UTC)
            assert end == NOW
            assert route_id == "route-18"
            return ("resolved",)

    class Activations:
        def active_activations(self):
            return (
                {
                    "id": "activation-1",
                    "routeId": "route-18",
                    "activatedAt": "2026-08-01T00:00:00+00:00",
                },
            )

        def review(self, activation_id, outcomes, *, reviewed_at):
            assert activation_id == "activation-1"
            assert outcomes == ("resolved",)
            assert reviewed_at == NOW
            return ActivationReview(
                activation_id=activation_id,
                status="rolled_back",
                metrics={},
                quality_gates={},
                reason_code="emergency_false_positive_circuit_breaker",
                reviewed_at=reviewed_at,
            )

    reviews = review_active_predictions(Activations(), Outcomes(), now=NOW)
    summary = summarize_reviews(reviews)

    assert summary.reviewed == 1
    assert summary.rolled_back == 1
    assert summary.healthy == 0
    assert summary.insufficient_data == 0
