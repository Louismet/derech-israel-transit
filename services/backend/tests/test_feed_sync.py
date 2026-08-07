import asyncio
import io
import json
import zipfile
from datetime import datetime

import httpx
import pytest

from transit_backend.feed_sync import (
    CURRENT_ARCHIVE,
    GTFS_HISTORY_MANIFEST_FILE,
    METADATA_FILE,
    TRIP_ID_ARCHIVE,
    TRIP_ID_METADATA_FILE,
    inspect_trip_id_map,
    read_gtfs_history_manifest,
    sync_gtfs,
    sync_trip_id_map,
)


def _gtfs_bytes() -> bytes:
    buffer = io.BytesIO()
    files = {
        "agency.txt": "agency_id,agency_name\n1,Derech Test\n",
        "routes.txt": "route_id,agency_id,route_type\nr1,1,3\nr2,1,2\n",
        "stops.txt": "stop_id,stop_name\ns1,Alpha\n",
        "trips.txt": "route_id,service_id,trip_id\nr1,svc,t1\n",
        "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\nt1,08:00:00,08:00:00,s1,1\n",
    }
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def _trip_id_bytes(*, departure="08:05") -> bytes:
    buffer = io.BytesIO()
    content = (
        "LineDetailRecordId,OfficeLineId,Direction,LineAlternative,FromDate,ToDate,TripId,DayInWeek,DepartureTime\n"
        f"r1,101,1,#,01/08/2026 00:00:00,31/08/2026 00:00:00,7001,2,{departure},\n"
    )
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("TripIdToDate.txt", content)
    return buffer.getvalue()


def test_syncs_valid_feed_and_reuses_it_on_304(tmp_path):
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 2:
            return httpx.Response(304)
        return httpx.Response(
            200,
            content=_gtfs_bytes(),
            headers={"etag": '"feed-v1"', "last-modified": "Wed, 05 Aug 2026 20:03:00 GMT"},
        )

    async def run_syncs():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            first = await sync_gtfs(
                "https://example.test/gtfs.zip",
                tmp_path,
                client=client,
                observed_at=datetime.fromisoformat("2026-08-07T08:00:00+03:00"),
            )
            second = await sync_gtfs(
                "https://example.test/gtfs.zip",
                tmp_path,
                client=client,
                observed_at=datetime.fromisoformat("2026-08-07T18:00:00+03:00"),
            )
            return first, second

    first, second = asyncio.run(run_syncs())

    assert first.changed is True
    assert first.path.name == CURRENT_ARCHIVE
    assert first.summary.route_types == {"3": 1, "2": 1}
    assert second.changed is False
    assert requests[1].headers["if-none-match"] == '"feed-v1"'
    assert json.loads((tmp_path / METADATA_FILE).read_text())["sha256"] == first.sha256
    history = read_gtfs_history_manifest(tmp_path)
    assert (tmp_path / GTFS_HISTORY_MANIFEST_FILE).exists()
    assert history["observations"] == [
        {
            "serviceDate": "2026-08-07",
            "observedAt": "2026-08-07T15:00:00+00:00",
            "sha256": first.sha256,
        }
    ]
    assert history["versions"][first.sha256]["artifact"] == CURRENT_ARCHIVE


def test_invalid_download_never_replaces_current_feed(tmp_path):
    current = tmp_path / CURRENT_ARCHIVE
    original = _gtfs_bytes()
    current.write_bytes(original)

    async def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, content=b"not-a-zip")

    async def run_sync():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await sync_gtfs("https://example.test/gtfs.zip", tmp_path, client=client)

    with pytest.raises(zipfile.BadZipFile):
        asyncio.run(run_sync())

    assert current.read_bytes() == original


def test_changed_feed_archives_previous_version(tmp_path):
    versions = [_gtfs_bytes(), _gtfs_bytes() + b"new-version"]

    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, content=versions.pop(0))

    async def run_syncs():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            first = await sync_gtfs(
                "https://example.test/gtfs.zip",
                tmp_path,
                client=client,
                observed_at=datetime.fromisoformat("2026-08-07T08:00:00+03:00"),
            )
            second = await sync_gtfs(
                "https://example.test/gtfs.zip",
                tmp_path,
                client=client,
                observed_at=datetime.fromisoformat("2026-08-08T08:00:00+03:00"),
            )
            return first, second

    first, second = asyncio.run(run_syncs())

    assert second.changed is True
    archived = tmp_path / "archive" / f"gtfs-{first.sha256}.zip"
    assert archived.exists()
    history = read_gtfs_history_manifest(tmp_path)
    assert history["versions"][first.sha256]["artifact"] == archived.relative_to(
        tmp_path
    ).as_posix()
    assert history["versions"][second.sha256]["artifact"] == CURRENT_ARCHIVE
    assert [item["serviceDate"] for item in history["observations"]] == [
        "2026-08-07",
        "2026-08-08",
    ]


def test_unchanged_200_response_does_not_replace_artifact(tmp_path):
    content = _gtfs_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, content=content)

    async def run_syncs():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await sync_gtfs("https://example.test/gtfs.zip", tmp_path, client=client)
            return await sync_gtfs("https://example.test/gtfs.zip", tmp_path, client=client)

    assert asyncio.run(run_syncs()).changed is False


def test_304_without_local_artifact_is_rejected(tmp_path):
    (tmp_path / METADATA_FILE).write_text('{"source_etag":"feed-v1"}', encoding="utf-8")

    async def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(304)

    async def run_sync():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await sync_gtfs("https://example.test/gtfs.zip", tmp_path, client=client)

    with pytest.raises(RuntimeError, match="local artifact is missing"):
        asyncio.run(run_sync())


def test_syncs_and_conditionally_reuses_official_trip_id_map(tmp_path):
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 2:
            return httpx.Response(304)
        return httpx.Response(200, content=_trip_id_bytes(), headers={"etag": '"trips-v1"'})

    async def run_syncs():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            first = await sync_trip_id_map(
                "https://example.test/TripIdToDate.zip", tmp_path, client=client
            )
            second = await sync_trip_id_map(
                "https://example.test/TripIdToDate.zip", tmp_path, client=client
            )
            return first, second

    first, second = asyncio.run(run_syncs())
    assert first.path.name == TRIP_ID_ARCHIVE
    assert first.records == 1
    assert first.changed is True
    assert second.changed is False
    assert requests[1].headers["if-none-match"] == '"trips-v1"'
    metadata = json.loads((tmp_path / TRIP_ID_METADATA_FILE).read_text(encoding="utf-8"))
    assert metadata["records"] == 1


def test_invalid_trip_id_map_never_replaces_current_artifact(tmp_path):
    current = tmp_path / TRIP_ID_ARCHIVE
    current.write_bytes(_trip_id_bytes())

    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, content=_trip_id_bytes(departure="49:00"))

    async def run_sync():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await sync_trip_id_map(
                "https://example.test/TripIdToDate.zip", tmp_path, client=client
            )

    with pytest.raises(ValueError, match="invalid row"):
        asyncio.run(run_sync())
    assert inspect_trip_id_map(current) == 1
