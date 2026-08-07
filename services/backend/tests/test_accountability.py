from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from transit_backend.accountability import AccountabilityPipeline, OutcomeStore
from transit_backend.outcomes import (
    JourneyEvidence,
    OfficialJourneyEvidence,
    ResolvedOutcome,
    resolve_journey,
)
from transit_backend.schedule_index import ScheduledJourneyOccurrence

NOW = datetime(2026, 8, 7, 10, tzinfo=UTC)


def _occurrence(*, trip_id="trip-18", scheduled_at=NOW - timedelta(hours=1)):
    return ScheduledJourneyOccurrence(
        journey_key=f"jp:2026-08-07:{trip_id}",
        trip_id=trip_id,
        service_date=date(2026, 8, 7),
        route_id="route-18",
        route_label="18",
        operator_id="operator-1",
        operator_name="מפעיל",
        mode="bus",
        direction_id=0,
        headsign="מרכז",
        first_stop_id="stop-1",
        first_monitoring_ref="100",
        scheduled_at=scheduled_at,
    )


def _resolution(observation_count=1):
    occurrence = _occurrence()
    return resolve_journey(
        JourneyEvidence(
            journey_key=occurrence.journey_key,
            scheduled_at=occurrence.scheduled_at,
            route_id=occurrence.route_id,
            route_label=occurrence.route_label,
            operator_id=occurrence.operator_id,
            operator_name=occurrence.operator_name,
            mode=occurrence.mode,
            direction_id=1,
            official=OfficialJourneyEvidence(
                observation_count=observation_count,
                observation_refs=("visit-1",) if observation_count else (),
            ),
        )
    )


def test_outcome_store_is_idempotent_but_preserves_evidence_revisions(tmp_path) -> None:
    store = OutcomeStore(tmp_path / "outcomes.sqlite3")
    first = _resolution()
    assert store.save(first, resolved_at=NOW) is True
    assert store.save(first, resolved_at=NOW + timedelta(minutes=1)) is False

    revised = replace(
        first,
        evidence_summary={**first.evidence_summary, "officialObservations": 2},
        evidence_references={"officialObservations": ("visit-1", "visit-2")},
    )
    assert store.save(revised, resolved_at=NOW + timedelta(minutes=2)) is True
    assert store.revision_count(first.journey_key) == 2
    latest = store.latest(NOW - timedelta(days=1), NOW + timedelta(days=1))[0]
    assert latest.evidence_summary["officialObservations"] == 2
    assert latest.direction_id == 1
    assert latest.evidence_references["officialObservations"] == ("visit-1", "visit-2")
    assert store.latest(
        NOW - timedelta(days=1), NOW + timedelta(days=1), route_id="missing"
    ) == ()
    first_export = store.revisions_after(0, limit=1)
    assert first_export[0].local_id == 1
    assert first_export[0].direction_id == 1
    assert first_export[0].evidence_references["officialObservations"] == ("visit-1",)
    assert store.latest(
        NOW - timedelta(days=1), NOW + timedelta(days=1), through_local_id=1
    )[0].evidence_summary["officialObservations"] == 1
    with pytest.raises(ValueError, match="checkpoint"):
        store.latest(
            NOW - timedelta(days=1), NOW + timedelta(days=1), through_local_id=-1
        )
    with pytest.raises(ValueError, match="limit"):
        store.revisions_after(0, limit=0)

    assert store.checkpoint("supabase") == 0
    store.save_checkpoint("supabase", 2)
    assert store.checkpoint("supabase") == 2
    with pytest.raises(ValueError, match="negative"):
        store.save_checkpoint("supabase", -1)


def test_operator_reliability_uses_latest_revision_and_fixed_denominators(tmp_path) -> None:
    store = OutcomeStore(tmp_path / "outcomes.sqlite3")
    base = _resolution()
    operated = replace(
        base,
        journey_key="operator-1-operated",
        operator_name="מפעיל ראשון - שם קודם",
        actual_delay_seconds=120,
    )
    cancelled = replace(
        base,
        journey_key="operator-1-cancelled",
        outcome=ResolvedOutcome.OFFICIAL_CANCELLED,
        actual_delay_seconds=None,
    )
    initially_unknown = replace(
        base,
        journey_key="operator-1-revised",
        outcome=ResolvedOutcome.INSUFFICIENT_EVIDENCE,
        actual_delay_seconds=None,
    )
    other_operator = replace(
        base,
        journey_key="operator-2-unknown",
        operator_id="operator-2",
        operator_name="מפעיל שני",
        outcome=ResolvedOutcome.INSUFFICIENT_EVIDENCE,
        actual_delay_seconds=None,
    )
    store.save_many(
        (operated, cancelled, initially_unknown, other_operator),
        resolved_at=NOW,
    )
    revised = replace(
        initially_unknown,
        outcome=ResolvedOutcome.OPERATED,
        actual_delay_seconds=60,
        evidence_summary={**initially_unknown.evidence_summary, "officialObservations": 2},
    )
    store.save(revised, resolved_at=NOW + timedelta(minutes=1))

    aggregates = store.operator_reliability(
        NOW - timedelta(days=1),
        NOW + timedelta(days=1),
    )

    assert len(aggregates) == 2
    first = aggregates[0]
    assert first.operator_id == "operator-1"
    assert first.scheduled_count == 3
    assert first.resolved_count == 3
    assert first.operated_count == 2
    assert first.unknown_count == 0
    assert first.conflicting_count == 0
    assert first.average_actual_delay_seconds == 90
    assert first.delay_sample_count == 2
    assert aggregates[1].scheduled_count == 1
    assert aggregates[1].resolved_count == 0
    assert aggregates[1].unknown_count == 1


def test_pipeline_joins_sources_and_waits_until_the_evidence_window_closes(tmp_path) -> None:
    past = _occurrence()
    future = _occurrence(trip_id="future", scheduled_at=NOW)

    class Schedule:
        def journey_occurrences(self, start, end):
            del start, end
            return [past, future]

    class Siri:
        calls = 0

        def evidence_for_occurrences(self, occurrences):
            self.calls += 1
            assert occurrences == [past]
            return {
                past.journey_key: OfficialJourneyEvidence(
                    observation_count=1,
                    observation_refs=("visit-1",),
                )
            }

    class Reports:
        calls = 0

        def evidence_for_journeys(self, journey_keys):
            self.calls += 1
            assert tuple(journey_keys) == (past.journey_key,)
            return {past.journey_key: ()}

    store = OutcomeStore(tmp_path / "outcomes.sqlite3")
    siri = Siri()
    reports = Reports()
    pipeline = AccountabilityPipeline(
        Schedule(), store, siri_store=siri, report_store=reports
    )
    run = pipeline.resolve_window(NOW - timedelta(hours=2), NOW + timedelta(hours=1), now=NOW)

    assert run.scheduled_count == 2
    assert run.closed_count == 1
    assert run.revision_count == 1
    assert run.outcome_counts == {"operated": 1}
    saved = store.latest(NOW - timedelta(days=1), NOW + timedelta(days=1))
    assert saved[0].outcome == ResolvedOutcome.OPERATED
    assert siri.calls == 1
    assert reports.calls == 1
