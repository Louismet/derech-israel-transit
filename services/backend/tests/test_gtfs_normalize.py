import csv
import io
import json
import zipfile

from transit_backend.gtfs_normalize import (
    FALLBACK_AGENCY_URL,
    OTP_ARCHIVE,
    REPORT_FILE,
    normalize_for_otp,
)


def _source(path):
    files = {
        "agency.txt": (
            "agency_id,agency_name,agency_url,agency_timezone\n"
            "39,Missing both,,\n2,Rail,https://rail.example,Asia/Jerusalem\n"
        ),
        "routes.txt": "route_id,agency_id,route_type\nr1,39,3\ntaxi,39,8\n",
        "stops.txt": (
            "stop_id,stop_name,location_type,parent_station\n"
            "s1,Alpha,1,\n"
            "station,Unused station,1,\n"
        ),
        "trips.txt": "route_id,service_id,trip_id\nr1,svc,t1\n",
        "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\nt1,08:00:00,08:00:00,s1,1\n",
        "translations.txt": "trans_id,lang,translation\nAlpha,HE,אלפא\n",
    }
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)


def test_creates_audited_otp_copy_without_touching_source(tmp_path):
    source = tmp_path / "official.zip"
    _source(source)
    original = source.read_bytes()

    result = normalize_for_otp(source, tmp_path)

    assert source.read_bytes() == original
    assert result.path.name == OTP_ARCHIVE
    assert {fix.field for fix in result.fixes} == {
        "agency_url",
        "agency_timezone",
        "route_type",
        "location_type",
        "schema",
    }
    with zipfile.ZipFile(result.path) as archive:
        assert all(member.extra == b"" for member in archive.infolist())
        assert "translations.txt" not in archive.namelist()
        agencies = list(
            csv.DictReader(io.StringIO(archive.read("agency.txt").decode("utf-8-sig")))
        )
        routes = list(
            csv.DictReader(io.StringIO(archive.read("routes.txt").decode("utf-8-sig")))
        )
        stops = list(
            csv.DictReader(io.StringIO(archive.read("stops.txt").decode("utf-8-sig")))
        )
    assert agencies[0]["agency_url"] == FALLBACK_AGENCY_URL
    assert agencies[0]["agency_timezone"] == "Asia/Jerusalem"
    assert routes[1]["route_type"] == "1501"
    assert stops[0]["location_type"] == "0"
    assert stops[1]["location_type"] == "1"
    report = json.loads((tmp_path / REPORT_FILE).read_text(encoding="utf-8"))
    assert report["sourceSha256"] == result.sourceSha256
    assert report["fixes"][0]["rowId"] == "39"
