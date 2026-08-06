import argparse
import asyncio
import hashlib
import json
import os
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from .config import get_settings

CURRENT_PBF = "israel-and-palestine.osm.pbf"
METADATA_FILE = "osm-metadata.json"


@dataclass(frozen=True)
class OsmArtifact:
    path: Path
    sha256: str
    md5: str
    size_bytes: int
    fetched_at: str
    source_url: str
    source_etag: str | None
    source_last_modified: str | None
    changed: bool


async def sync_osm(
    source_url: str,
    data_dir: str | Path,
    *,
    client: httpx.AsyncClient | None = None,
) -> OsmArtifact:
    directory = Path(data_dir)
    directory.mkdir(parents=True, exist_ok=True)
    current_path = directory / CURRENT_PBF
    metadata_path = directory / METADATA_FILE
    partial_path = directory / f"{CURRENT_PBF}.part"
    previous = _load_metadata(metadata_path)
    owns_client = client is None
    http = client or httpx.AsyncClient(follow_redirects=True, timeout=240)

    try:
        checksum_response = await http.get(f"{source_url}.md5")
        checksum_response.raise_for_status()
        expected_md5 = checksum_response.text.strip().split()[0].lower()
        if len(expected_md5) != 32:
            raise ValueError("OSM checksum response does not contain an MD5 digest")

        headers = _conditional_headers(previous)
        async with http.stream("GET", source_url, headers=headers) as response:
            if response.status_code == httpx.codes.NOT_MODIFIED:
                if not current_path.exists() or not previous:
                    raise RuntimeError("OSM source returned 304 but the local artifact is missing")
                return _artifact_from_existing(current_path, previous)
            response.raise_for_status()
            sha256 = hashlib.sha256()
            md5 = hashlib.md5(usedforsecurity=False)
            size_bytes = 0
            with partial_path.open("wb") as target:
                async for chunk in response.aiter_bytes():
                    target.write(chunk)
                    sha256.update(chunk)
                    md5.update(chunk)
                    size_bytes += len(chunk)

            digest_md5 = md5.hexdigest()
            if digest_md5 != expected_md5:
                raise ValueError("Downloaded OSM PBF does not match the published checksum")
            _validate_osm_pbf(partial_path)

            digest_sha256 = sha256.hexdigest()
            fetched_at = datetime.now(UTC).isoformat()
            changed = digest_sha256 != previous.get("sha256")
            if changed:
                _archive_previous(current_path, directory, previous)
                os.replace(partial_path, current_path)
            else:
                partial_path.unlink(missing_ok=True)

            metadata = {
                "sha256": digest_sha256,
                "md5": digest_md5,
                "size_bytes": size_bytes,
                "fetched_at": fetched_at,
                "source_url": source_url,
                "source_etag": response.headers.get("etag"),
                "source_last_modified": response.headers.get("last-modified"),
            }
            _write_metadata(metadata_path, metadata)
            return OsmArtifact(
                path=current_path,
                changed=changed,
                **metadata,
            )
    finally:
        if owns_client:
            await http.aclose()
        partial_path.unlink(missing_ok=True)


def _validate_osm_pbf(path: Path) -> None:
    if path.stat().st_size < 16:
        raise ValueError("OSM PBF is unexpectedly small")
    with path.open("rb") as source:
        header_size = int.from_bytes(source.read(4), byteorder="big")
        if header_size < 1 or header_size > 64 * 1024:
            raise ValueError("OSM PBF has an invalid blob header length")
        if b"OSMHeader" not in source.read(header_size):
            raise ValueError("OSM PBF does not start with an OSMHeader blob")


def _conditional_headers(metadata: dict[str, Any]) -> dict[str, str]:
    headers: dict[str, str] = {}
    if etag := metadata.get("source_etag"):
        headers["If-None-Match"] = str(etag)
    if last_modified := metadata.get("source_last_modified"):
        headers["If-Modified-Since"] = str(last_modified)
    return headers


def _artifact_from_existing(path: Path, metadata: dict[str, Any]) -> OsmArtifact:
    return OsmArtifact(path=path, changed=False, **metadata)


def _archive_previous(current_path: Path, directory: Path, metadata: dict[str, Any]) -> None:
    if not current_path.exists() or not metadata.get("sha256"):
        return
    archive_dir = directory / "archive"
    archive_dir.mkdir(exist_ok=True)
    archived = archive_dir / f"osm-{str(metadata['sha256'])[:16]}.pbf"
    if archived.exists():
        current_path.unlink()
    else:
        os.replace(current_path, archived)


def _load_metadata(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _write_metadata(path: Path, metadata: dict[str, Any]) -> None:
    temporary = path.with_suffix(".json.part")
    temporary.write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    os.replace(temporary, path)


def main() -> None:
    parser = argparse.ArgumentParser(description="Download and verify the Israel OSM PBF")
    parser.add_argument("--url")
    parser.add_argument("--data-dir", type=Path)
    args = parser.parse_args()
    settings = get_settings()
    artifact = asyncio.run(
        sync_osm(args.url or settings.osm_pbf_url, args.data_dir or settings.osm_data_dir)
    )
    print(json.dumps({**asdict(artifact), "path": str(artifact.path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
