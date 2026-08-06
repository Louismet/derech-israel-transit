import asyncio
import io
import json
import zipfile

import httpx
import pytest

from transit_backend.feed_sync import CURRENT_ARCHIVE, METADATA_FILE, sync_gtfs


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
            first = await sync_gtfs("https://example.test/gtfs.zip", tmp_path, client=client)
            second = await sync_gtfs("https://example.test/gtfs.zip", tmp_path, client=client)
            return first, second

    first, second = asyncio.run(run_syncs())

    assert first.changed is True
    assert first.path.name == CURRENT_ARCHIVE
    assert first.summary.route_types == {"3": 1, "2": 1}
    assert second.changed is False
    assert requests[1].headers["if-none-match"] == '"feed-v1"'
    assert json.loads((tmp_path / METADATA_FILE).read_text())["sha256"] == first.sha256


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
            first = await sync_gtfs("https://example.test/gtfs.zip", tmp_path, client=client)
            second = await sync_gtfs("https://example.test/gtfs.zip", tmp_path, client=client)
            return first, second

    first, second = asyncio.run(run_syncs())

    assert second.changed is True
    assert (tmp_path / "archive" / f"gtfs-{first.sha256[:16]}.zip").exists()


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
