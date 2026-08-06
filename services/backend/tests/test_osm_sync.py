import asyncio
import hashlib
import json

import httpx
import pytest

from transit_backend.osm_sync import CURRENT_PBF, METADATA_FILE, _validate_osm_pbf, sync_osm


def _pbf_bytes(payload: bytes = b"payload") -> bytes:
    blob_header = b"\x0a\x09OSMHeader"
    return len(blob_header).to_bytes(4, byteorder="big") + blob_header + payload


def test_syncs_checksum_verified_osm_pbf(tmp_path):
    content = _pbf_bytes()
    expected_md5 = hashlib.md5(content, usedforsecurity=False).hexdigest()
    seen_headers: list[httpx.Headers] = []
    pbf_requests = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal pbf_requests
        if request.url.path.endswith(".md5"):
            return httpx.Response(200, text=f"{expected_md5}  extract.osm.pbf\n")
        seen_headers.append(request.headers)
        pbf_requests += 1
        if pbf_requests == 2:
            return httpx.Response(304)
        return httpx.Response(200, content=content, headers={"etag": '"osm-v1"'})

    async def run_twice():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            first = await sync_osm("https://example.test/extract.osm.pbf", tmp_path, client=client)
            second = await sync_osm("https://example.test/extract.osm.pbf", tmp_path, client=client)
            return first, second

    first, second = asyncio.run(run_twice())

    assert first.changed is True
    assert first.path.name == CURRENT_PBF
    assert second.changed is False
    assert seen_headers[1]["if-none-match"] == '"osm-v1"'


def test_bad_checksum_never_replaces_osm(tmp_path):
    current = tmp_path / CURRENT_PBF
    current.write_bytes(_pbf_bytes(b"old"))

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(".md5"):
            return httpx.Response(200, text="0" * 32)
        return httpx.Response(200, content=_pbf_bytes(b"new"))

    async def run_sync():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await sync_osm("https://example.test/extract.osm.pbf", tmp_path, client=client)

    with pytest.raises(ValueError, match="published checksum"):
        asyncio.run(run_sync())
    assert current.read_bytes() == _pbf_bytes(b"old")


def test_rejects_invalid_checksum_document(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, text="invalid")

    async def run_sync():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await sync_osm("https://example.test/extract.osm.pbf", tmp_path, client=client)

    with pytest.raises(ValueError, match="MD5 digest"):
        asyncio.run(run_sync())


def test_304_without_local_osm_is_rejected(tmp_path):
    content = _pbf_bytes()
    expected_md5 = hashlib.md5(content, usedforsecurity=False).hexdigest()
    (tmp_path / METADATA_FILE).write_text('{"source_etag":"osm-v1"}', encoding="utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(".md5"):
            return httpx.Response(200, text=expected_md5)
        return httpx.Response(304)

    async def run_sync():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await sync_osm("https://example.test/extract.osm.pbf", tmp_path, client=client)

    with pytest.raises(RuntimeError, match="local artifact is missing"):
        asyncio.run(run_sync())


def test_changed_osm_archives_previous_version(tmp_path):
    old = _pbf_bytes(b"old")
    new = _pbf_bytes(b"new")
    old_sha = hashlib.sha256(old).hexdigest()
    current = tmp_path / CURRENT_PBF
    current.write_bytes(old)
    (tmp_path / METADATA_FILE).write_text(
        json.dumps(
            {
                "sha256": old_sha,
                "md5": hashlib.md5(old, usedforsecurity=False).hexdigest(),
                "size_bytes": len(old),
                "fetched_at": "2026-08-05T00:00:00+00:00",
                "source_url": "https://example.test/extract.osm.pbf",
                "source_etag": '"old"',
                "source_last_modified": "Wed, 05 Aug 2026 00:00:00 GMT",
            }
        ),
        encoding="utf-8",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(".md5"):
            return httpx.Response(
                200, text=hashlib.md5(new, usedforsecurity=False).hexdigest()
            )
        return httpx.Response(200, content=new)

    async def run_sync():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await sync_osm(
                "https://example.test/extract.osm.pbf", tmp_path, client=client
            )

    assert asyncio.run(run_sync()).changed is True
    assert (tmp_path / "archive" / f"osm-{old_sha[:16]}.pbf").read_bytes() == old


def test_pbf_header_validation_rejects_malformed_files(tmp_path):
    path = tmp_path / "bad.pbf"
    path.write_bytes(b"small")
    with pytest.raises(ValueError, match="unexpectedly small"):
        _validate_osm_pbf(path)

    path.write_bytes((0).to_bytes(4, byteorder="big") + b"x" * 20)
    with pytest.raises(ValueError, match="blob header length"):
        _validate_osm_pbf(path)

    path.write_bytes((4).to_bytes(4, byteorder="big") + b"nope" + b"x" * 12)
    with pytest.raises(ValueError, match="OSMHeader"):
        _validate_osm_pbf(path)
