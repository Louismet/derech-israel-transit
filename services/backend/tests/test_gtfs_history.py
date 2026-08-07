import hashlib
import json
import zipfile
from datetime import UTC, datetime

import pytest

from transit_backend.feed_sync import (
    CURRENT_ARCHIVE,
    GTFS_HISTORY_MANIFEST_FILE,
)
from transit_backend.gtfs_history import (
    GTFS_HISTORY_INDEX_FILE,
    GtfsHistoryError,
    GtfsHistoryStore,
    completed_service_day_window,
    materialize_gtfs_history,
)
from transit_backend.schedule_index import build_schedule_index


def _write_source(path, *, trips: int) -> str:
    files = {
        "agency.txt": "agency_id,agency_name\na1,Operator\n",
        "routes.txt": (
            "route_id,agency_id,route_short_name,route_long_name,route_type\n"
            "route-18,a1,18,City bus,3\n"
        ),
        "stops.txt": (
            "stop_id,stop_code,stop_name,stop_lat,stop_lon\n"
            "stop-1,100,Central stop,32.08,34.78\n"
        ),
        "calendar.txt": (
            "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
            "daily,1,1,1,1,1,1,1,20260801,20260831\n"
        ),
        "trips.txt": (
            "route_id,service_id,trip_id,trip_headsign,direction_id\n"
            + "".join(
                f"route-18,daily,trip-{index},Center,0\n" for index in range(trips)
            )
        ),
        "stop_times.txt": (
            "trip_id,arrival_time,departure_time,stop_id,stop_sequence,pickup_type,drop_off_type\n"
            + "".join(
                f"trip-{index},0{8 + index}:00:00,0{8 + index}:00:00,stop-1,1,0,0\n"
                for index in range(trips)
            )
        ),
    }
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_manifest(path, *, first_sha: str, second_sha: str) -> None:
    path.write_text(
        json.dumps(
            {
                "schemaVersion": 1,
                "versions": {
                    first_sha: {
                        "sha256": first_sha,
                        "artifact": f"archive/gtfs-{first_sha}.zip",
                    },
                    second_sha: {
                        "sha256": second_sha,
                        "artifact": CURRENT_ARCHIVE,
                    },
                },
                "observations": [
                    {
                        "serviceDate": "2026-08-05",
                        "observedAt": "2026-08-05T05:00:00+00:00",
                        "sha256": first_sha,
                    },
                    {
                        "serviceDate": "2026-08-06",
                        "observedAt": "2026-08-06T05:00:00+00:00",
                        "sha256": second_sha,
                    },
                ],
            }
        ),
        encoding="utf-8",
    )


def test_materializes_daily_counts_from_multiple_versioned_gtfs_archives(tmp_path) -> None:
    archive_dir = tmp_path / "archive"
    archive_dir.mkdir()
    first_source = archive_dir / "first.zip"
    first_sha = _write_source(first_source, trips=1)
    first_artifact = archive_dir / f"gtfs-{first_sha}.zip"
    first_source.replace(first_artifact)
    current = tmp_path / CURRENT_ARCHIVE
    second_sha = _write_source(current, trips=2)
    _write_manifest(
        tmp_path / GTFS_HISTORY_MANIFEST_FILE,
        first_sha=first_sha,
        second_sha=second_sha,
    )
    build_schedule_index(current, tmp_path)

    result = materialize_gtfs_history(
        tmp_path,
        now=datetime(2026, 8, 7, 8, tzinfo=UTC),
    )

    assert result.path.name == GTFS_HISTORY_INDEX_FILE
    assert result.observations_materialized == 2
    assert result.stop_call_rows_written == 2
    assert result.scheduled_calls_written == 3
    assert result.latest_service_date.isoformat() == "2026-08-06"
    measurement = GtfsHistoryStore(result.path).stop_call_counts(
        datetime.fromisoformat("2026-08-05T00:00:00+03:00"),
        datetime.fromisoformat("2026-08-07T00:00:00+03:00"),
        (("route-18", "stop-1", 0),),
    )
    assert measurement.counts == {("route-18", "stop-1", 0): 3}
    assert measurement.covered_days == 2
    assert measurement.total_days == 2
    assert measurement.coverage_percent == 100
    assert measurement.version_count == 2
    assert measurement.complete is True
    assert materialize_gtfs_history(tmp_path).observations_materialized == 0


def test_replaces_a_materialized_day_when_its_official_version_changes(tmp_path) -> None:
    archive_dir = tmp_path / "archive"
    archive_dir.mkdir()
    first_source = archive_dir / "first.zip"
    first_sha = _write_source(first_source, trips=1)
    first_source.replace(archive_dir / f"gtfs-{first_sha}.zip")
    current = tmp_path / CURRENT_ARCHIVE
    second_sha = _write_source(current, trips=2)
    manifest_path = tmp_path / GTFS_HISTORY_MANIFEST_FILE
    _write_manifest(manifest_path, first_sha=first_sha, second_sha=second_sha)
    build_schedule_index(current, tmp_path)
    materialize_gtfs_history(tmp_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["observations"][0]["sha256"] = second_sha
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    rerun = materialize_gtfs_history(tmp_path)
    measurement = GtfsHistoryStore(rerun.path).stop_call_counts(
        datetime.fromisoformat("2026-08-05T00:00:00+03:00"),
        datetime.fromisoformat("2026-08-07T00:00:00+03:00"),
        (("route-18", "stop-1", 0),),
    )

    assert rerun.observations_materialized == 1
    assert measurement.counts == {("route-18", "stop-1", 0): 4}
    assert measurement.version_count == 1


def test_history_queries_fail_closed_without_complete_daily_receipts(tmp_path) -> None:
    store = GtfsHistoryStore(tmp_path / "missing.sqlite3")
    start = datetime.fromisoformat("2026-08-05T00:00:00+03:00")
    end = datetime.fromisoformat("2026-08-07T00:00:00+03:00")

    missing = store.stop_call_counts(start, end, (("route-18", "stop-1", 0),))

    assert missing.covered_days == 0
    assert missing.total_days == 2
    assert missing.coverage_percent == 0
    assert missing.complete is False
    with pytest.raises(GtfsHistoryError, match="Israel midnights"):
        store.stop_call_counts(
            start.replace(hour=1),
            end,
            (("route-18", "stop-1", 0),),
        )
    with pytest.raises(GtfsHistoryError, match="GTFS direction"):
        store.stop_call_counts(start, end, (("route-18", "stop-1", 2),))

    corrupt = tmp_path / "corrupt.sqlite3"
    corrupt.write_text("not a database", encoding="utf-8")
    with pytest.raises(GtfsHistoryError, match="unavailable"):
        GtfsHistoryStore(corrupt).stop_call_counts(
            start,
            end,
            (("route-18", "stop-1", 0),),
        )


def test_history_query_discloses_a_missing_service_day(tmp_path) -> None:
    archive_dir = tmp_path / "archive"
    archive_dir.mkdir()
    first_source = archive_dir / "first.zip"
    first_sha = _write_source(first_source, trips=1)
    first_source.replace(archive_dir / f"gtfs-{first_sha}.zip")
    current = tmp_path / CURRENT_ARCHIVE
    second_sha = _write_source(current, trips=2)
    _write_manifest(
        tmp_path / GTFS_HISTORY_MANIFEST_FILE,
        first_sha=first_sha,
        second_sha=second_sha,
    )
    build_schedule_index(current, tmp_path)
    result = materialize_gtfs_history(tmp_path)

    measurement = GtfsHistoryStore(result.path).stop_call_counts(
        datetime.fromisoformat("2026-08-04T00:00:00+03:00"),
        datetime.fromisoformat("2026-08-07T00:00:00+03:00"),
        (("route-18", "stop-1", 0),),
    )

    assert measurement.counts == {("route-18", "stop-1", 0): 3}
    assert measurement.covered_days == 2
    assert measurement.total_days == 3
    assert measurement.coverage_percent == 66.7
    assert measurement.complete is False


def test_completed_service_day_window_uses_israel_midnight() -> None:
    start, end = completed_service_day_window(
        28,
        now=datetime.fromisoformat("2026-08-07T21:30:00+00:00"),
    )

    assert end.isoformat() == "2026-08-08T00:00:00+03:00"
    assert start.isoformat() == "2026-07-11T00:00:00+03:00"


def test_history_boundaries_reject_unsafe_windows_and_scopes(tmp_path) -> None:
    with pytest.raises(ValueError, match="between 1 and 90 days"):
        completed_service_day_window(0)
    with pytest.raises(ValueError, match="between 1 and 730 observations"):
        materialize_gtfs_history(tmp_path, maximum_observations=0)

    store = GtfsHistoryStore(tmp_path / "missing.sqlite3")
    start = datetime(2026, 8, 5)  # noqa: DTZ001 - verifies naive local input handling
    end = datetime(2026, 8, 6)  # noqa: DTZ001 - verifies naive local input handling
    too_many_scopes = tuple(("route-18", f"stop-{index}", 0) for index in range(101))

    with pytest.raises(GtfsHistoryError, match="limited to 100 scopes"):
        store.stop_call_counts(start, end, too_many_scopes)
    with pytest.raises(GtfsHistoryError, match="between 1 and 90 days"):
        store.stop_call_counts(start, start, ())

    naive_start, naive_end = completed_service_day_window(
        1,
        now=datetime(2026, 8, 7, 12),  # noqa: DTZ001 - verifies UTC normalization
    )
    assert naive_start.isoformat() == "2026-08-06T00:00:00+03:00"
    assert naive_end.isoformat() == "2026-08-07T00:00:00+03:00"


def test_history_archive_receipts_fail_closed(tmp_path) -> None:
    observation = {
        "serviceDate": "2026-08-05",
        "observedAt": "2026-08-05T05:00:00+00:00",
        "sha256": "0" * 64,
    }
    manifest_path = tmp_path / GTFS_HISTORY_MANIFEST_FILE

    manifest_path.write_text(
        json.dumps({"schemaVersion": 1, "versions": {}, "observations": [observation]}),
        encoding="utf-8",
    )
    with pytest.raises(GtfsHistoryError, match="missing version"):
        materialize_gtfs_history(tmp_path)

    manifest_path.write_text(
        json.dumps(
            {
                "schemaVersion": 1,
                "versions": {"0" * 64: {"sha256": "0" * 64}},
                "observations": [observation],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(GtfsHistoryError, match="has no artifact"):
        materialize_gtfs_history(tmp_path)

    manifest_path.write_text(
        json.dumps(
            {
                "schemaVersion": 1,
                "versions": {
                    "0" * 64: {"sha256": "0" * 64, "artifact": "archive/missing.zip"}
                },
                "observations": [observation],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(GtfsHistoryError, match="artifact is unavailable"):
        materialize_gtfs_history(tmp_path)

    archive_dir = tmp_path / "archive"
    archive_dir.mkdir()
    mismatched_artifact = archive_dir / "mismatched.zip"
    _write_source(mismatched_artifact, trips=1)
    manifest_path.write_text(
        json.dumps(
            {
                "schemaVersion": 1,
                "versions": {
                    "0" * 64: {
                        "sha256": "0" * 64,
                        "artifact": "archive/mismatched.zip",
                    }
                },
                "observations": [observation],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(GtfsHistoryError, match="digest does not match"):
        materialize_gtfs_history(tmp_path)
