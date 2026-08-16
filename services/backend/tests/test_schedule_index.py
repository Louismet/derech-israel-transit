import json
import zipfile
from datetime import date, datetime, timedelta

import pytest

from transit_backend.schedule_index import (
    INDEX_METADATA_FILE,
    ScheduleIndex,
    ScheduleIndexError,
    _insert_batches,
    _israel_time,
    _parse_gtfs_time,
    _secondary_label,
    _select_diverse_stops,
    _service_windows,
    build_schedule_index,
    read_schedule_index_metadata,
)
from transit_backend.sqlite_runtime import sqlite_connection


def _write_source(path):
    files = {
        "agency.txt": "agency_id,agency_name\na1,Operator\n",
        "routes.txt": (
            "route_id,agency_id,route_short_name,route_long_name,route_type,route_color\n"
            "bus,a1,18,City bus,3,2878C8\n"
            "rail,a1,,Intercity rail,2,6D3FD1\n"
            "tram,a1,1,Red line,0,D32F2F\n"
        ),
        "stops.txt": (
            "stop_id,stop_code,stop_name,stop_desc,stop_lat,stop_lon,location_type,parent_station,zone_id\n"
            "near,100,Near stop,רחוב: יפו עיר: ירושלים רציף: 2 קומה: ,31.7800,35.2200,0,,100\n"
            "station,200,Rail station,עיר: ירושלים רציף:  קומה: ,31.7802,35.2202,1,,200\n"
            "far,300,Far stop,עיר: חיפה רציף:  קומה: ,32.8000,35.0000,0,,300\n"
        ),
        "calendar.txt": (
            "service_id,sunday,monday,tuesday,wednesday,thursday,friday,saturday,start_date,end_date\n"
            "weekday,0,1,0,0,0,0,0,20260801,20260831\n"
            "sunday,1,0,0,0,0,0,0,20260801,20260831\n"
            "exception,0,0,0,0,0,0,0,20260801,20260831\n"
        ),
        "calendar_dates.txt": (
            "service_id,date,exception_type\n"
            "exception,20260810,1\n"
            "weekday,20260817,2\n"
        ),
        "trips.txt": (
            "route_id,service_id,trip_id,trip_headsign,direction_id,wheelchair_accessible\n"
            "bus,weekday,bus-trip,מרכז העיר,0,1\n"
            "rail,weekday,rail-trip,תל אביב,0,1\n"
            "tram,exception,tram-trip,הר הרצל,0,1\n"
            "bus,sunday,night-trip,לילה,0,1\n"
        ),
        "stop_times.txt": (
            "trip_id,arrival_time,departure_time,stop_id,stop_sequence,pickup_type,drop_off_type\n"
            "bus-trip,08:05:00,08:05:00,near,1,0,0\n"
            "rail-trip,08:12:00,08:12:00,station,1,0,0\n"
            "tram-trip,08:20:00,08:20:00,near,1,0,0\n"
            "night-trip,25:10:00,25:10:00,near,1,0,0\n"
            "bus-trip,08:40:00,08:40:00,far,2,0,0\n"
        ),
    }
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)


def _write_trip_ids(path, *trip_ids: str):
    rows = "".join(
        f"bus,101,1,#,01/08/2026 00:00:00,31/08/2026 00:00:00,{trip_id},2,08:05,\n"
        for trip_id in trip_ids
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "TripIdToDate.txt",
            "LineDetailRecordId,OfficeLineId,Direction,LineAlternative,FromDate,ToDate,TripId,DayInWeek,DepartureTime\n"
            + rows,
        )


def test_builds_and_queries_real_nearby_schedules(tmp_path):
    source = tmp_path / "official.zip"
    _write_source(source)
    trip_ids = tmp_path / "TripIdToDate.zip"
    _write_trip_ids(trip_ids, "7001")
    original = source.read_bytes()

    result = build_schedule_index(source, tmp_path, trip_ids)

    assert source.read_bytes() == original
    assert result.routes == 3
    assert result.stops == 3
    assert result.trips == 4
    assert result.stopTimes == 5
    assert result.siriTripMappings == 1
    assert result.tripIdSourceSha256
    metadata = json.loads((tmp_path / INDEX_METADATA_FILE).read_text(encoding="utf-8"))
    assert metadata["sourceSha256"] == result.sourceSha256
    assert read_schedule_index_metadata(tmp_path) == metadata

    index = ScheduleIndex(result.path)
    points = index.nearby(
        31.7800,
        35.2200,
        500,
        at=datetime.fromisoformat("2026-08-10T08:00:00+03:00"),
    )

    assert [point["name"] for point in points] == ["Near stop", "Rail station"]
    assert points[0]["secondaryName"] == "ירושלים · רציף 2"
    assert points[0]["modes"] == ["bus", "light_rail"]
    assert points[0]["arrivals"][0]["line"] == "18"
    assert points[0]["arrivals"][0]["tripRef"] == "bus-trip"
    assert points[0]["arrivals"][0]["siriJourneyRef"] == "7001"
    assert points[0]["arrivals"][0]["siriMatchPolicy"] == "exact"
    assert points[0]["arrivals"][0]["routeId"] == "bus"
    assert points[0]["arrivals"][0]["minutes"] == 5
    assert points[0]["arrivals"][0]["platform"] == "2"
    assert points[0]["arrivals"][0]["status"] == "scheduled_only"
    assert points[0]["arrivals"][1]["mode"] == "light_rail"
    assert points[1]["kind"] == "station"
    assert points[1]["arrivals"][0]["mode"] == "rail"
    assert index.stop_detail(points[0]["id"]) == {
        "id": "gtfs-stop-near",
        "name": "Near stop",
        "secondaryName": "ירושלים · רציף 2",
        "coordinate": {"latitude": 31.78, "longitude": 35.22},
        "kind": "stop",
        "modes": ["bus", "light_rail"],
    }
    assert index.stop_detail("gtfs-stop-missing") is None
    assert len(index.arrivals(points[0]["id"], at=datetime.fromisoformat("2026-08-10T08:00:00+03:00"), limit=1)) == 1
    with pytest.raises(ScheduleIndexError, match="Departure limit"):
        index.arrivals(points[0]["id"], limit=21)
    assert index.monitoring_refs([points[0]["id"], points[1]["id"], "gtfs-stop-missing"]) == {
        points[0]["id"]: "100",
        points[1]["id"]: "200",
    }
    assert index.boarding_journey_point(
        "bus-trip",
        "near",
        date(2026, 8, 10),
        datetime.fromisoformat("2026-08-10T08:05:00+03:00"),
    ) == "jp:2026-08-10:bus-trip:1"
    assert index.boarding_journey_point(
        "missing-trip",
        "near",
        date(2026, 8, 10),
        datetime.fromisoformat("2026-08-10T08:05:00+03:00"),
    ) is None
    assert index.boarding_journey_point(
        "bus-trip",
        "near",
        date(2026, 8, 10),
        datetime.fromisoformat("2026-08-10T09:00:00+03:00"),
    ) is None
    routes = index.search_routes("18")
    assert routes == [
        {
            "routeId": "bus",
            "lineLabel": "18",
            "longName": "City bus",
            "operatorId": "a1",
            "operatorName": "Operator",
            "mode": "bus",
            "destinations": ["לילה", "מרכז העיר"],
            "color": "#2878C8",
        }
    ]
    assert [route["routeId"] for route in index.search_routes("Operator", limit=2)] == [
        "tram",
        "bus",
    ]
    assert index.search_routes("%") == []
    assert index.search_stops("100") == [{
        "id": "gtfs-stop-near",
        "name": "Near stop",
        "secondaryName": "ירושלים · רציף 2",
        "coordinate": {"latitude": 31.78, "longitude": 35.22},
        "kind": "stop",
        "modes": ["bus", "light_rail"],
    }]
    assert [stop["id"] for stop in index.search_stops("ירושלים")] == [
        "gtfs-stop-near",
        "gtfs-stop-station",
    ]
    assert index.search_stops("Rail", limit=1)[0]["kind"] == "station"
    assert index.search_stops("%") == []
    assert index.route_detail("rail") == {
        "routeId": "rail",
        "lineLabel": "רכבת",
        "longName": "Intercity rail",
        "operatorId": "a1",
        "operatorName": "Operator",
        "mode": "rail",
        "destinations": ["תל אביב"],
        "color": "#6D3FD1",
    }
    assert index.route_detail("missing") is None
    with sqlite_connection(result.path) as connection:
        connection.executemany(
            "INSERT INTO trips VALUES (?, ?, ?, ?, ?, ?)",
            (
                ("bus-extra", "bus", "weekday", "מרכז העיר", 0, 1),
                ("bus-return-1", "bus", "weekday", "מסוף מערב", 1, 1),
                ("bus-return-2", "bus", "weekday", "מסוף מערב", 1, 1),
                ("bus-return-alt", "bus", "weekday", "יעד חלופי", 1, 1),
            ),
        )
    assert index.route_directions("bus") == [
        {"directionId": 0, "label": "מרכז העיר"},
        {"directionId": 1, "label": "מסוף מערב"},
    ]
    assert index.route_directions("missing") == []
    context = index.journey_point_context(points[0]["arrivals"][0]["journeyPointId"])
    assert context.stop_id == "near"
    assert context.stop_code == "100"
    assert context.stop_name == "Near stop"
    assert context.route_id == "bus"
    assert context.route_label == "18"
    assert context.operator_name == "Operator"
    assert context.mode == "bus"
    assert context.scheduled_at.isoformat() == "2026-08-10T08:05:00+03:00"
    detail = index.journey_point_detail(
        points[0]["arrivals"][0]["journeyPointId"],
        at=datetime.fromisoformat("2026-08-10T08:08:00+03:00"),
    )
    assert detail is not None
    assert detail["point"] == {
        "id": "gtfs-stop-near",
        "name": "Near stop",
        "secondaryName": "ירושלים · רציף 2",
        "coordinate": {"latitude": 31.78, "longitude": 35.22},
        "kind": "stop",
    }
    assert detail["arrival"]["journeyPointId"] == "jp:2026-08-10:bus-trip:1"
    assert detail["arrival"]["tripRef"] == "bus-trip"
    assert detail["arrival"]["siriJourneyRef"] == "7001"
    assert index.siri_journey_ref(detail["arrival"]["journeyPointId"]) == "7001"
    assert detail["arrival"]["routeId"] == "bus"
    assert detail["arrival"]["minutes"] == 0
    assert detail["arrival"]["platform"] == "2"
    assert index.journey_point_context("jp:2026-08-17:bus-trip:1") is None
    assert index.journey_point_detail("jp:2026-08-17:bus-trip:1") is None


def test_schedule_index_metadata_fails_closed_when_missing_or_invalid(tmp_path):
    assert read_schedule_index_metadata(tmp_path) == {}
    (tmp_path / "schedule-index.sqlite3").write_bytes(b"index")
    assert read_schedule_index_metadata(tmp_path) == {}
    (tmp_path / INDEX_METADATA_FILE).write_text("not-json", encoding="utf-8")
    assert read_schedule_index_metadata(tmp_path) == {}


def test_overnight_service_exceptions_and_arrival_lookup(tmp_path):
    source = tmp_path / "official.zip"
    _write_source(source)
    index = ScheduleIndex(build_schedule_index(source, tmp_path).path)

    overnight = index.nearby(
        31.7800,
        35.2200,
        300,
        at=datetime.fromisoformat("2026-08-10T01:00:00+03:00"),
    )
    assert overnight[0]["arrivals"][0]["destination"] == "לילה"
    point_id = overnight[0]["id"]
    assert index.arrivals(
        point_id, at=datetime.fromisoformat("2026-08-10T01:00:00+03:00")
    )[0]["minutes"] == 10
    assert index.boarding_journey_point(
        "night-trip",
        "near",
        date(2026, 8, 9),
        datetime.fromisoformat("2026-08-10T01:10:00+03:00"),
    ) == "jp:2026-08-09:night-trip:1"
    overnight_detail = index.journey_point_detail(
        "jp:2026-08-09:night-trip:1",
        at=datetime.fromisoformat("2026-08-10T01:12:00+03:00"),
    )
    assert overnight_detail is not None
    assert overnight_detail["arrival"]["scheduledAt"] == "2026-08-10T01:10:00+03:00"
    assert overnight_detail["arrival"]["minutes"] == 0
    assert index.arrivals(
        "gtfs-stop-missing", at=datetime.fromisoformat("2026-08-10T01:00:00+03:00")
    ) == []
    with pytest.raises(ScheduleIndexError, match="Unknown"):
        index.arrivals("fixture-stop")
    with pytest.raises(ScheduleIndexError, match="Unknown"):
        index.monitoring_refs(["fixture-stop"])
    with pytest.raises(ScheduleIndexError, match="Unknown"):
        index.journey_point_context("fixture-journey")


def test_enumerates_scheduled_journey_occurrences_without_boundary_duplicates(tmp_path):
    source = tmp_path / "official.zip"
    _write_source(source)
    index = ScheduleIndex(build_schedule_index(source, tmp_path).path)

    occurrences = index.journey_occurrences(
        datetime.fromisoformat("2026-08-10T08:00:00+03:00"),
        datetime.fromisoformat("2026-08-10T08:12:00+03:00"),
    )

    assert [item.trip_id for item in occurrences] == ["bus-trip"]
    assert occurrences[0].journey_key == "jp:2026-08-10:bus-trip"
    assert occurrences[0].route_label == "18"
    assert occurrences[0].operator_name == "Operator"
    assert occurrences[0].first_monitoring_ref == "100"
    assert occurrences[0].scheduled_at.isoformat() == "2026-08-10T08:05:00+03:00"
    with pytest.raises(ScheduleIndexError, match="after start"):
        index.journey_occurrences(occurrences[0].scheduled_at, occurrences[0].scheduled_at)
    with pytest.raises(ScheduleIndexError, match="24 hours"):
        index.journey_occurrences(
            occurrences[0].scheduled_at,
            occurrences[0].scheduled_at + timedelta(hours=25),
        )


def test_counts_exact_scheduled_stop_calls_with_exceptions_and_overnight_service(tmp_path):
    source = tmp_path / "official.zip"
    _write_source(source)
    index = ScheduleIndex(build_schedule_index(source, tmp_path).path)
    daytime_scopes = (
        ("bus", "near", 0),
        ("rail", "station", 0),
        ("tram", "near", 0),
        ("bus", "far", 0),
    )

    counts = index.scheduled_stop_call_counts(
        datetime.fromisoformat("2026-08-10T08:00:00+03:00"),
        datetime.fromisoformat("2026-08-10T08:30:00+03:00"),
        daytime_scopes,
    )

    assert counts == {
        ("bus", "near", 0): 1,
        ("rail", "station", 0): 1,
        ("tram", "near", 0): 1,
        ("bus", "far", 0): 0,
    }
    assert index.scheduled_stop_call_counts(
        datetime.fromisoformat("2026-08-10T01:00:00+03:00"),
        datetime.fromisoformat("2026-08-10T01:20:00+03:00"),
        (("bus", "near", 0),),
    ) == {("bus", "near", 0): 1}
    assert index.all_scheduled_stop_call_counts(
        datetime.fromisoformat("2026-08-10T00:00:00+03:00"),
        datetime.fromisoformat("2026-08-11T00:00:00+03:00"),
    ) == {
        ("bus", "near", 0): 2,
        ("bus", "far", 0): 1,
        ("rail", "station", 0): 1,
        ("tram", "near", 0): 1,
    }
    assert index.scheduled_stop_call_counts(
        datetime.fromisoformat("2026-08-17T08:00:00+03:00"),
        datetime.fromisoformat("2026-08-17T08:30:00+03:00"),
        (("bus", "near", 0),),
    ) == {("bus", "near", 0): 0}
    with sqlite_connection(index.path) as connection:
        connection.execute(
            "UPDATE stop_times SET pickup_type = 1 WHERE trip_id = 'bus-trip' AND stop_id = 'far'"
        )
    assert index.scheduled_stop_call_counts(
        datetime.fromisoformat("2026-08-10T08:30:00+03:00"),
        datetime.fromisoformat("2026-08-10T09:00:00+03:00"),
        (("bus", "far", 0),),
    ) == {("bus", "far", 0): 0}
    with pytest.raises(ScheduleIndexError, match="100 scopes"):
        index.scheduled_stop_call_counts(
            datetime.fromisoformat("2026-08-10T08:00:00+03:00"),
            datetime.fromisoformat("2026-08-10T08:30:00+03:00"),
            tuple((f"route-{value}", "near", 0) for value in range(101)),
        )
    assert index.scheduled_stop_call_counts(
        datetime.fromisoformat("2026-08-10T08:00:00+03:00"),
        datetime.fromisoformat("2026-08-10T08:30:00+03:00"),
        (),
    ) == {}
    with pytest.raises(ScheduleIndexError, match="GTFS direction"):
        index.scheduled_stop_call_counts(
            datetime.fromisoformat("2026-08-10T08:00:00+03:00"),
            datetime.fromisoformat("2026-08-10T08:30:00+03:00"),
            (("bus", "near", 2),),
        )
    with pytest.raises(ScheduleIndexError, match="after start"):
        index.scheduled_stop_call_counts(
            datetime.fromisoformat("2026-08-10T08:00:00+03:00"),
            datetime.fromisoformat("2026-08-10T08:00:00+03:00"),
            (("bus", "near", 0),),
        )
    with pytest.raises(ScheduleIndexError, match="90 days"):
        index.scheduled_stop_call_counts(
            datetime.fromisoformat("2026-05-01T08:00:00+03:00"),
            datetime.fromisoformat("2026-08-10T08:00:00+03:00"),
            (("bus", "near", 0),),
        )
    with pytest.raises(ScheduleIndexError, match="not available"):
        ScheduleIndex(tmp_path / "missing.sqlite3").scheduled_stop_call_counts(
            datetime.fromisoformat("2026-08-10T08:00:00+03:00"),
            datetime.fromisoformat("2026-08-10T08:30:00+03:00"),
            (("bus", "near", 0),),
        )
    with pytest.raises(ScheduleIndexError, match="24 hours"):
        index.all_scheduled_stop_call_counts(
            datetime.fromisoformat("2026-08-10T00:00:00+03:00"),
            datetime.fromisoformat("2026-08-11T00:01:00+03:00"),
        )


def test_monitoring_refs_require_an_available_index(tmp_path):
    index = ScheduleIndex(tmp_path / "missing.sqlite3")
    assert index.monitoring_refs([]) == {}
    with pytest.raises(ScheduleIndexError, match="not available"):
        index.monitoring_refs(["gtfs-stop-one"])
    with pytest.raises(ScheduleIndexError, match="not available"):
        index.search_routes("18")
    with pytest.raises(ScheduleIndexError, match="not available"):
        index.search_stops("מרכז")
    with pytest.raises(ScheduleIndexError, match="not available"):
        index.route_detail("route-18")
    with pytest.raises(ScheduleIndexError, match="not available"):
        index.boarding_journey_point(
            "trip",
            "stop",
            date(2026, 8, 10),
            datetime.fromisoformat("2026-08-10T08:00:00+03:00"),
        )


def test_ambiguous_trip_id_mapping_is_marked_unresolved(tmp_path):
    source = tmp_path / "official.zip"
    trip_ids = tmp_path / "TripIdToDate.zip"
    _write_source(source)
    _write_trip_ids(trip_ids, "7001", "7002")
    index = ScheduleIndex(build_schedule_index(source, tmp_path, trip_ids).path)

    point = index.nearby(
        31.7800,
        35.2200,
        300,
        at=datetime.fromisoformat("2026-08-10T08:00:00+03:00"),
    )[0]
    arrival = point["arrivals"][0]
    assert arrival["siriMatchPolicy"] == "exact_unresolved"
    assert "siriJourneyRef" not in arrival
    assert index.siri_journey_ref(arrival["journeyPointId"]) is None

    legacy = tmp_path / "legacy.sqlite3"
    with sqlite_connection(legacy):
        pass
    with pytest.raises(ScheduleIndexError, match="rebuilt"):
        ScheduleIndex(legacy).journey_occurrences(
            datetime.fromisoformat("2026-08-10T08:00:00+03:00"),
            datetime.fromisoformat("2026-08-10T09:00:00+03:00"),
        )


def test_invalid_archives_times_and_cross_midnight_windows_are_rejected(tmp_path):
    source = tmp_path / "broken.zip"
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("stops.txt", "stop_id\ns1\n")
    with pytest.raises(ScheduleIndexError, match="missing"):
        build_schedule_index(source, tmp_path)
    with pytest.raises(ScheduleIndexError, match="Invalid GTFS time"):
        _parse_gtfs_time("08:61:00")
    with pytest.raises(ScheduleIndexError, match="Invalid GTFS time"):
        _parse_gtfs_time("bad")

    windows = _service_windows(datetime.fromisoformat("2026-08-10T23:30:00+03:00"), 120)
    assert windows[-1] == (date(2026, 8, 11), 0, 5400)


def test_batching_time_and_stop_selection_helpers():
    with sqlite_connection(":memory:") as connection:
        connection.execute("CREATE TABLE values_table(value INTEGER)")
        assert _insert_batches(
            connection,
            "INSERT INTO values_table VALUES (?)",
            ((value,) for value in range(5)),
            batch_size=2,
        ) == 5
        assert connection.execute("SELECT COUNT(*) FROM values_table").fetchone()[0] == 5

    naive = datetime(2026, 8, 10, 8, 0)  # noqa: DTZ001 - verifies naive input handling
    assert _israel_time(naive).utcoffset().total_seconds() == 10_800
    assert _israel_time(None).tzinfo is not None
    assert _secondary_label("רציף: 4 קומה: ") == "רציף 4"
    assert _secondary_label(None) is None

    ranked = [
        ({"stop_id": "a", "modes": "bus"}, 1),
        ({"stop_id": "b", "modes": "bus"}, 2),
        ({"stop_id": "c", "modes": "bus"}, 3),
    ]
    selected = _select_diverse_stops(ranked, 2)
    assert [candidate[0]["stop_id"] for candidate in selected] == ["a", "b"]


def test_build_receipt_satisfies_the_official_data_mode_check(tmp_path):
    """The health check reads this receipt to decide `official` vs `demo`.

    A field the builder stops writing pins the backend to `demo` for ever,
    which in turn blocks every deployment smoke receipt. Bind the two.
    """
    from transit_backend import main

    source = tmp_path / "official.zip"
    _write_source(source)
    trip_ids = tmp_path / "TripIdToDate.zip"
    _write_trip_ids(trip_ids, "7001")
    build_schedule_index(source, tmp_path, trip_ids)

    original_data_dir = main.settings.gtfs_data_dir
    try:
        main.settings.gtfs_data_dir = tmp_path
        assert main._verified_schedule_index_available() is True
    finally:
        main.settings.gtfs_data_dir = original_data_dir
