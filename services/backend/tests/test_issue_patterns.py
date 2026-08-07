from dataclasses import replace
from datetime import UTC, datetime

from transit_backend.issue_patterns import aggregate_area_patterns, aggregate_issue_patterns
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
