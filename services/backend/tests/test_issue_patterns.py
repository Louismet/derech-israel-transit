from dataclasses import replace
from datetime import UTC, datetime

from transit_backend.issue_patterns import (
    aggregate_area_patterns,
    aggregate_issue_patterns,
    attach_participation_measurements,
)
from transit_backend.report_store import ReportIssueEvidence

NOW = datetime(2026, 8, 7, 6, tzinfo=UTC)


def _evidence(index: int, *, agreeing: int = 2) -> ReportIssueEvidence:
    return ReportIssueEvidence(
        report_id=f"report-{index}",
        journey_point_id=f"jp:2026-08-07:trip-{index}:1",
        journey_key=f"jp:2026-08-07:trip-{index}",
        report_type="completely_full",
        occurred_at=NOW,
        stop_id="stop-1",
        stop_name="תחנת מרכז",
        route_id="route-18",
        route_label="18",
        operator_id="operator-1",
        operator_name="מפעיל",
        mode="bus",
        latitude=32.081,
        longitude=34.781,
        agreeing_confirmations=agreeing,
        disagreeing_confirmations=0,
        direction_id=0,
        direction_label="מרכז העיר",
    )


def test_stop_pattern_requires_separate_corroborated_incidents() -> None:
    items = [_evidence(index) for index in range(3)]
    items.append(replace(_evidence(0), report_id="duplicate-report"))
    items.append(_evidence(4, agreeing=1))

    pattern = aggregate_issue_patterns(tuple(items))[0]

    assert pattern.report_count == 5
    assert pattern.affected_journeys == 4
    assert pattern.corroborated_incidents == 3
    assert pattern.independent_confirmations == 9
    assert pattern.peak_hour == 9
    assert pattern.measurement_status == "eligible"
    assert pattern.id.startswith("stop:")


def test_area_pattern_groups_public_stops_without_overstating_early_data() -> None:
    records = (
        _evidence(1),
        replace(_evidence(2), stop_id="stop-2", latitude=32.084, longitude=34.784),
    )

    pattern = aggregate_area_patterns(records)[0]

    assert pattern.stop_count == 2
    assert pattern.route_count == 1
    assert pattern.corroborated_incidents == 2
    assert pattern.measurement_status == "learning"
    assert pattern.id.startswith("area:")
    assert pattern.stop_names == ("תחנת מרכז",)
    assert pattern.route_labels == ("18",)
    assert pattern.operator_names == ("מפעיל",)


def test_area_pattern_exposes_only_bounded_public_transit_labels() -> None:
    records = tuple(
        replace(
            _evidence(index),
            stop_id=f"stop-{index}",
            stop_name=f"תחנה {index}",
            route_id=f"route-{index}",
            route_label=str(index),
            operator_id=f"operator-{index}",
            operator_name=f"מפעיל {index}",
        )
        for index in range(5)
    )

    pattern = aggregate_area_patterns(records)[0]

    assert pattern.stop_names == ("תחנה 0", "תחנה 1", "תחנה 2")
    assert pattern.route_labels == ("0", "1", "2")
    assert pattern.operator_names == ("מפעיל 0", "מפעיל 1", "מפעיל 2")


def test_stop_patterns_never_merge_opposite_directions() -> None:
    outbound = tuple(_evidence(index) for index in range(3))
    inbound = tuple(
        replace(
            _evidence(index + 3),
            direction_id=1,
            direction_label="מסוף מערב",
        )
        for index in range(3)
    )

    patterns = aggregate_issue_patterns(outbound + inbound)

    assert len(patterns) == 2
    assert {pattern.direction_id for pattern in patterns} == {0, 1}
    assert {pattern.direction_label for pattern in patterns} == {
        "מרכז העיר",
        "מסוף מערב",
    }
    assert all(pattern.report_count == 3 for pattern in patterns)
    assert all(pattern.corroborated_incidents == 3 for pattern in patterns)
    assert len({pattern.id for pattern in patterns}) == 2


def test_participation_measurement_gates_the_incident_percentage() -> None:
    pattern = aggregate_issue_patterns(tuple(_evidence(index) for index in range(3)))[0]
    scope = (pattern.route_id, pattern.stop_id, 0)

    learning = attach_participation_measurements(
        (pattern,),
        {scope: 100},
        {scope: 20},
    )[0]
    assert learning.scheduled_stop_calls == 100
    assert learning.scheduled_stop_calls_source == "current_gtfs_reconstruction"
    assert learning.participating_stop_calls == 20
    assert learning.participation_coverage_percent == 20
    assert learning.corroborated_incident_percent_of_participating_calls is None
    assert learning.rate_measurement_status == "learning"

    eligible = attach_participation_measurements(
        (pattern,),
        {scope: 100},
        {scope: 30},
        scheduled_source="versioned_gtfs_archive",
        history_covered_days=28,
        history_total_days=28,
        history_coverage_percent=100,
        history_version_count=2,
    )[0]
    assert eligible.participation_coverage_percent == 30
    assert eligible.corroborated_incident_percent_of_participating_calls == 10
    assert eligible.rate_measurement_status == "eligible"
    assert eligible.scheduled_stop_calls_source == "versioned_gtfs_archive"
    assert eligible.schedule_history_covered_days == 28
    assert eligible.schedule_history_version_count == 2

    reconstruction = attach_participation_measurements(
        (pattern,),
        {scope: 100},
        {scope: 30},
        scheduled_source="current_gtfs_reconstruction",
        history_covered_days=27,
        history_total_days=28,
        history_coverage_percent=96.4,
        history_version_count=2,
    )[0]
    assert reconstruction.corroborated_incident_percent_of_participating_calls is None
    assert reconstruction.rate_measurement_status == "learning"


def test_participation_measurement_fails_closed_for_missing_or_implausible_denominator() -> None:
    pattern = aggregate_issue_patterns(tuple(_evidence(index) for index in range(3)))[0]
    scope = (pattern.route_id, pattern.stop_id, 0)

    unavailable = attach_participation_measurements((pattern,), None, {scope: 30})[0]
    assert unavailable.scheduled_stop_calls is None
    assert unavailable.scheduled_stop_calls_source is None
    assert unavailable.participating_stop_calls == 30
    assert unavailable.participation_coverage_percent is None
    assert unavailable.rate_measurement_status == "unavailable"

    inconsistent = attach_participation_measurements(
        (pattern,),
        {scope: 20},
        {scope: 30},
    )[0]
    assert inconsistent.participation_coverage_percent is None
    assert inconsistent.corroborated_incident_percent_of_participating_calls is None
    assert inconsistent.rate_measurement_status == "unavailable"

    legacy = replace(pattern, direction_id=None)
    assert attach_participation_measurements((legacy,), {scope: 100}, {scope: 30}) == (
        legacy,
    )
