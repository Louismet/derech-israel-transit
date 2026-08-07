from datetime import datetime, timedelta

from transit_backend.live_overlay import apply_siri_overlay
from transit_backend.siri import SiriLiveResult, SiriStopVisit

NOW = datetime.fromisoformat("2026-08-07T12:00:00+03:00")


def _arrival(
    *,
    line="18",
    minutes=5,
    trip_ref="trip-18",
    siri_ref=None,
    match_policy=None,
):
    scheduled = NOW + timedelta(minutes=minutes)
    arrival = {
        "id": f"jp-{minutes}",
        "journeyPointId": f"jp-{minutes}",
        "tripRef": trip_ref,
        "mode": "bus",
        "line": line,
        "destination": "מרכז העיר",
        "scheduledAt": scheduled.isoformat(),
        "expectedAt": scheduled.isoformat(),
        "minutes": minutes,
        "status": "scheduled_only",
        "feedHealth": "healthy",
        "sourceLabel": "לוח זמנים רשמי — אין אות חי",
        "crowding": "unknown",
    }
    if siri_ref is not None:
        arrival["siriJourneyRef"] = siri_ref
    if match_policy is not None:
        arrival["siriMatchPolicy"] = match_policy
    return arrival


def _visit(*, line="18", minutes=7, aimed=5, trip_ref="trip-18", age=20):
    return SiriStopVisit(
        monitoring_ref="100",
        line_ref=line,
        direction_ref="1",
        journey_ref=trip_ref,
        vehicle_ref="vehicle-7",
        operator_ref="operator-1",
        destination_name="מרכז העיר",
        recorded_at=NOW - timedelta(seconds=age),
        aimed_arrival=NOW + timedelta(minutes=aimed),
        expected_arrival=NOW + timedelta(minutes=minutes),
        aimed_departure=None,
        expected_departure=None,
        vehicle_at_stop=False,
        latitude=31.78,
        longitude=35.22,
        bearing=90,
    )


def _live(health="healthy", visits=()):
    return SiriLiveResult(
        health=health,
        visits=tuple(visits),
        response_timestamp=NOW,
        payload_hash="a" * 64,
        cached=False,
    )


def test_fresh_official_observation_upgrades_only_its_scheduled_journey() -> None:
    points = [{"id": "gtfs-stop-near", "arrivals": [_arrival(), _arrival(minutes=10)]}]
    result = apply_siri_overlay(
        points,
        {"gtfs-stop-near": "100"},
        _live(visits=[_visit()]),
        now=NOW,
    )

    assert result[0]["arrivals"][0]["status"] == "live"
    assert result[0]["arrivals"][0]["minutes"] == 7
    assert result[0]["arrivals"][0]["sourceLabel"] == "SIRI — משרד התחבורה"
    assert result[0]["arrivals"][0]["confidence"] > 0.9
    assert result[0]["arrivals"][1]["status"] == "scheduled_only"
    assert points[0]["arrivals"][0]["status"] == "scheduled_only"


def test_exact_trip_reference_can_match_when_public_line_label_differs() -> None:
    result = apply_siri_overlay(
        [{"id": "p", "arrivals": [_arrival(line="רכבת", trip_ref="rail-1")]}],
        {"p": "100"},
        _live(visits=[_visit(line="123", trip_ref="rail-1")]),
        now=NOW,
    )
    assert result[0]["arrivals"][0]["status"] == "live"


def test_official_trip_mapping_requires_the_exact_siri_journey() -> None:
    arrival = _arrival(
        line="18",
        trip_ref="gtfs-trip",
        siri_ref="7001",
        match_policy="exact",
    )
    wrong = apply_siri_overlay(
        [{"id": "p", "arrivals": [arrival]}],
        {"p": "100"},
        _live(visits=[_visit(line="18", trip_ref="7002")]),
        now=NOW,
    )
    assert wrong[0]["arrivals"][0]["status"] == "scheduled_only"
    assert "siriJourneyRef" not in wrong[0]["arrivals"][0]

    exact = apply_siri_overlay(
        [{"id": "p", "arrivals": [arrival]}],
        {"p": "100"},
        _live(visits=[_visit(line="different", trip_ref="7001")]),
        now=NOW,
    )
    assert exact[0]["arrivals"][0]["status"] == "live"
    assert exact[0]["arrivals"][0]["confidence"] >= 0.9


def test_ambiguous_official_trip_mapping_fails_closed() -> None:
    result = apply_siri_overlay(
        [{
            "id": "p",
            "arrivals": [_arrival(match_policy="exact_unresolved")],
        }],
        {"p": "100"},
        _live(visits=[_visit()]),
        now=NOW,
    )
    assert result[0]["arrivals"][0]["status"] == "scheduled_only"
    assert "siriMatchPolicy" not in result[0]["arrivals"][0]


def test_stale_mismatched_or_far_observations_never_become_live() -> None:
    points = [{"id": "p", "arrivals": [_arrival()]}]
    for visit in (
        _visit(line="19", trip_ref="other"),
        _visit(age=91),
        _visit(aimed=30),
        _visit(age=-31),
    ):
        result = apply_siri_overlay(points, {"p": "100"}, _live(visits=[visit]), now=NOW)
        assert result[0]["arrivals"][0]["status"] == "scheduled_only"


def test_feed_problem_is_data_unavailable_and_never_a_cancellation() -> None:
    points = [{"id": "p", "arrivals": [_arrival()]}]
    for health in ("outage", "delayed", "unconfigured"):
        result = apply_siri_overlay(points, {"p": "100"}, _live(health=health), now=NOW)
        arrival = result[0]["arrivals"][0]
        assert arrival["status"] == "data_unavailable"
        assert arrival["feedHealth"] == health
        assert "בוטל" not in arrival["sourceLabel"]
