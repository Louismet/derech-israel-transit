from datetime import UTC, date, datetime, timedelta

import pytest

from transit_backend import prediction_forecast_cli, prediction_forecast_worker
from transit_backend.outcomes import JourneyResolution, ResolvedOutcome
from transit_backend.prediction_forecast import (
    aligned_forecast_cutoff,
    run_recurring_prediction_forecast,
    seconds_until_next_forecast,
)
from transit_backend.prediction_shadow import PredictionAuditStore
from transit_backend.schedule_index import ScheduledJourneyOccurrence


def _occurrence(
    journey: str,
    route: str,
    scheduled_at: datetime,
    *,
    mode: str = "bus",
):
    return ScheduledJourneyOccurrence(
        journey_key=journey,
        trip_id=journey,
        service_date=date(2026, 8, 7),
        route_id=route,
        route_label=route,
        operator_id="operator-1",
        operator_name="מפעיל",
        mode=mode,
        direction_id=0,
        headsign="מרכז",
        first_stop_id="stop-1",
        first_monitoring_ref="100",
        scheduled_at=scheduled_at,
    )


def _history(scheduled_at: datetime):
    return JourneyResolution(
        journey_key=f"history:{scheduled_at.isoformat()}",
        scheduled_at=scheduled_at,
        route_id="route-active",
        route_label="18",
        operator_id="operator-1",
        operator_name="מפעיל",
        mode="bus",
        outcome=ResolvedOutcome.OPERATED,
        confidence=1,
        actual_delay_seconds=0,
        reason_code="test",
        evidence_summary={},
        evidence_references={},
        direction_id=0,
    )


def test_recurring_forecast_refreshes_active_routes_and_samples_shadow_once(tmp_path) -> None:
    now = datetime(2026, 8, 7, 10, 37, tzinfo=UTC)
    cutoff = datetime(2026, 8, 7, 9, tzinfo=UTC)
    occurrences = (
        _occurrence("active-near", "route-active", cutoff + timedelta(hours=1)),
        _occurrence("active-late", "route-active", cutoff + timedelta(hours=20)),
        _occurrence(
            "same-route-other-mode",
            "route-active",
            cutoff + timedelta(hours=1),
            mode="light_rail",
        ),
        _occurrence("shadow-near", "route-shadow", cutoff + timedelta(hours=1)),
        _occurrence("shadow-late", "route-shadow", cutoff + timedelta(hours=22)),
    )

    class Outcomes:
        def latest(self, start, end):
            assert start == cutoff - timedelta(days=180)
            assert end == cutoff
            return tuple(
                _history(cutoff - timedelta(days=day)) for day in range(1, 70)
            )

    class Schedule:
        def journey_occurrences(self, start, end, *, limit):
            assert (start, end) == (cutoff, cutoff + timedelta(hours=24))
            assert limit == 250_000
            return occurrences

    class Activations:
        def active_activations(self):
            return ({"routeId": "route-active", "mode": "bus"},)

    store = PredictionAuditStore(tmp_path / "predictions.sqlite3")
    first = run_recurring_prediction_forecast(
        Outcomes(), Schedule(), store, Activations(), now=now
    )
    repeated = run_recurring_prediction_forecast(
        Outcomes(), Schedule(), store, Activations(), now=now + timedelta(minutes=30)
    )

    assert first.cutoff_at == cutoff
    assert first.scheduled_count == 5
    assert first.target_count == 3
    assert first.active_target_count == 2
    assert first.shadow_target_count == 1
    assert first.saved_count == 3
    assert first.publication_status == "controlled_activation_only"
    assert repeated.saved_count == 0
    assert {row["journey_key"] for row in store.export_prediction_rows()} == {
        "active-near",
        "active-late",
        "shadow-late",
    }


def test_forecast_cutoff_is_utc_aligned_and_shadow_only_without_activations(tmp_path) -> None:
    now = datetime(2026, 8, 7, 10, 37, tzinfo=UTC)
    cutoff = aligned_forecast_cutoff(now, 10_800)

    class Outcomes:
        def latest(self, start, end):
            return ()

    class Schedule:
        def journey_occurrences(self, start, end, *, limit):
            return (
                _occurrence("too-soon", "route-1", cutoff + timedelta(hours=1)),
                _occurrence("shadow", "route-1", cutoff + timedelta(hours=23)),
            )

    class Activations:
        def active_activations(self):
            return ()

    run = run_recurring_prediction_forecast(
        Outcomes(),
        Schedule(),
        PredictionAuditStore(tmp_path / "shadow.sqlite3"),
        Activations(),
        now=now,
    )

    assert cutoff == datetime(2026, 8, 7, 9, tzinfo=UTC)
    assert seconds_until_next_forecast(now, 10_800) == 4_980
    assert run.target_count == 1
    assert run.active_route_count == 0
    assert run.publication_status == "shadow_only"
    assert prediction_forecast_cli.__name__.endswith("prediction_forecast_cli")
    assert prediction_forecast_worker.__name__.endswith("prediction_forecast_worker")


@pytest.mark.parametrize(
    ("overrides", "message"),
    (
        ({"interval_seconds": 60}, "interval"),
        ({"horizon_hours": 25}, "horizon"),
        ({"history_days": 30}, "history"),
        ({"maximum_occurrences": 10}, "occurrences"),
    ),
)
def test_recurring_forecast_rejects_unsafe_runtime_bounds(tmp_path, overrides, message) -> None:
    class Empty:
        def active_activations(self):
            return ()

    with pytest.raises(ValueError, match=message):
        run_recurring_prediction_forecast(
            Empty(),
            Empty(),
            PredictionAuditStore(tmp_path / f"{message}.sqlite3"),
            Empty(),
            **overrides,
        )

    naive = datetime(2026, 8, 7, 10, 37, tzinfo=UTC).replace(tzinfo=None)
    assert aligned_forecast_cutoff(naive, 10_800).tzinfo == UTC


def test_recurring_forecast_refuses_a_truncated_national_window(tmp_path) -> None:
    class Outcomes:
        pass

    class Schedule:
        def journey_occurrences(self, start, end, *, limit):
            item = _occurrence("journey", "route", start + timedelta(hours=1))
            return (item,) * limit

    class Activations:
        def active_activations(self):
            return ()

    with pytest.raises(RuntimeError, match="partial forecast"):
        run_recurring_prediction_forecast(
            Outcomes(),
            Schedule(),
            PredictionAuditStore(tmp_path / "truncated.sqlite3"),
            Activations(),
            maximum_occurrences=1_000,
        )
