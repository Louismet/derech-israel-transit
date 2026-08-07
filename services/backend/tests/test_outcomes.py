from dataclasses import replace
from datetime import UTC, datetime

from transit_backend.outcomes import (
    JourneyEvidence,
    OfficialJourneyEvidence,
    PassengerReportEvidence,
    ResolvedOutcome,
    aggregate_reliability,
    resolve_journey,
)

NOW = datetime(2026, 8, 7, 8, tzinfo=UTC)


def _evidence(**overrides):
    values = {
        "journey_key": "jp:2026-08-07:trip-18",
        "scheduled_at": NOW,
        "route_id": "route-18",
        "route_label": "18",
        "operator_id": "operator-1",
        "operator_name": "מפעיל",
        "mode": "bus",
        "official": OfficialJourneyEvidence(),
    }
    values.update(overrides)
    return JourneyEvidence(**values)


def _report(report_type, confirmations=2, disagreements=0, *, strong=False):
    return PassengerReportEvidence(
        report_id=f"report-{report_type}",
        report_type=report_type,
        agreeing_confirmations=confirmations,
        disagreeing_confirmations=disagreements,
        reporter_device_attested=strong,
        attested_agreeing_confirmations=confirmations if strong else 0,
        trusted_agreeing_confirmations=confirmations if strong else 0,
        reporter_history_eligible=strong,
    )


def test_official_observation_proves_operation_and_uses_actual_delay_only() -> None:
    outcome = resolve_journey(
        _evidence(
            official=OfficialJourneyEvidence(
                observation_count=3,
                healthy_checks=3,
                total_checks=3,
                actual_delay_seconds=(120, 180, 240),
            )
        )
    )
    assert outcome.outcome == ResolvedOutcome.OPERATED
    assert outcome.confidence == 1
    assert outcome.actual_delay_seconds == 180


def test_explicit_cancellation_is_official_but_contradictory_signal_is_conflicting() -> None:
    cancelled = resolve_journey(
        _evidence(official=OfficialJourneyEvidence(explicit_cancellation_count=1))
    )
    conflict = resolve_journey(
        _evidence(
            official=OfficialJourneyEvidence(
                observation_count=1, explicit_cancellation_count=1
            )
        )
    )
    assert cancelled.outcome == ResolvedOutcome.OFFICIAL_CANCELLED
    assert conflict.outcome == ResolvedOutcome.CONFLICTING


def test_one_report_or_an_unhealthy_feed_can_never_create_a_ghost_outcome() -> None:
    single = resolve_journey(
        _evidence(passenger_reports=(_report("did_not_arrive", confirmations=0),))
    )
    outage = resolve_journey(
        _evidence(
            official=OfficialJourneyEvidence(healthy_checks=0, total_checks=3),
            passenger_reports=(_report("did_not_arrive"),),
        )
    )
    assert single.outcome == ResolvedOutcome.INSUFFICIENT_EVIDENCE
    assert outage.outcome == ResolvedOutcome.INSUFFICIENT_EVIDENCE


def test_only_strong_independent_devices_plus_healthy_feed_can_create_likely_not_operated() -> None:
    unverified = resolve_journey(
        _evidence(
            official=OfficialJourneyEvidence(healthy_checks=4, total_checks=5),
            passenger_reports=(_report("did_not_arrive"),),
        )
    )
    outcome = resolve_journey(
        _evidence(
            official=OfficialJourneyEvidence(healthy_checks=4, total_checks=5),
            passenger_reports=(_report("did_not_arrive", strong=True),),
        )
    )
    assert unverified.outcome == ResolvedOutcome.INSUFFICIENT_EVIDENCE
    assert outcome.outcome == ResolvedOutcome.LIKELY_NOT_OPERATED
    assert outcome.confidence == 0.95


def test_corroborated_arrival_operates_but_passenger_conflict_stays_conflicting() -> None:
    arrived = resolve_journey(_evidence(passenger_reports=(_report("arrived"),)))
    conflict = resolve_journey(
        _evidence(passenger_reports=(_report("arrived"), _report("did_not_arrive")))
    )
    assert arrived.outcome == ResolvedOutcome.OPERATED
    assert arrived.confidence < 1
    assert conflict.outcome == ResolvedOutcome.CONFLICTING


def test_aggregates_keep_unknowns_in_coverage_denominator_and_gate_small_samples() -> None:
    operated = resolve_journey(
        _evidence(official=OfficialJourneyEvidence(observation_count=1, actual_delay_seconds=(60,)))
    )
    unknown = resolve_journey(_evidence(journey_key="unknown"))
    likely_missing = resolve_journey(
        _evidence(
            journey_key="missing",
            official=OfficialJourneyEvidence(healthy_checks=2, total_checks=2),
            passenger_reports=(_report("did_not_arrive", strong=True),),
        )
    )
    records = [replace(operated, journey_key=f"operated-{index}") for index in range(30)]
    records += [replace(unknown, journey_key=f"unknown-{index}") for index in range(10)]
    records += [replace(likely_missing, journey_key=f"missing-{index}") for index in range(10)]

    aggregate = aggregate_reliability(records)[0]
    assert aggregate.scheduled_count == 50
    assert aggregate.hour == 11
    assert aggregate.resolved_count == 40
    assert aggregate.unknown_count == 10
    assert aggregate.evidence_coverage_percent == 80
    assert aggregate.observed_operation_percent == 75
    assert aggregate.median_actual_delay_seconds == 60
    assert aggregate.delay_sample_count == 30
    assert aggregate.measurement_status == "eligible"
    assert aggregate_reliability(records[:2])[0].measurement_status == "learning"
