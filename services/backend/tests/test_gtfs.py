import zipfile
from pathlib import Path

import pytest

from transit_backend.gtfs import inspect_gtfs


def write_fixture(path: Path, *, include_stops: bool = True) -> None:
    files = {
        "agency.txt": "agency_id,agency_name\n1,Operator\n",
        "routes.txt": "route_id,agency_id,route_short_name,route_type\nb1,1,18,3\nr1,1,R1,0\n",
        "trips.txt": "route_id,service_id,trip_id\nb1,weekday,t1\n",
        "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\nt1,08:00:00,08:00:00,s1,1\n",
    }
    if include_stops:
        files["stops.txt"] = "stop_id,stop_name,stop_lat,stop_lon\ns1,Stop,32.0,34.8\n"
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)


def test_gtfs_summary_counts_modes_and_records(tmp_path: Path) -> None:
    path = tmp_path / "israel-gtfs.zip"
    write_fixture(path)
    summary = inspect_gtfs(path)
    assert summary.routes == 2
    assert summary.route_types == {"3": 1, "0": 1}
    assert summary.stops == 1
    assert summary.stop_times == 1


def test_gtfs_missing_required_file_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "broken-gtfs.zip"
    write_fixture(path, include_stops=False)
    with pytest.raises(ValueError, match="stops.txt"):
        inspect_gtfs(path)

