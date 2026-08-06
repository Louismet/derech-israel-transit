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
from .gtfs import GtfsSummary, inspect_gtfs

CURRENT_ARCHIVE = "israel-public-transportation.zip"
METADATA_FILE = "gtfs-metadata.json"


@dataclass(frozen=True)
class FeedArtifact:
    path: Path
    sha256: str
    size_bytes: int
    fetched_at: str
    source_url: str
    source_etag: str | None
    source_last_modified: str | None
    changed: bool
    summary: GtfsSummary


async def sync_gtfs(
    source_url: str,
    data_dir: str | Path,
    *,
    client: httpx.AsyncClient | None = None,
) -> FeedArtifact:
    directory = Path(data_dir)
    directory.mkdir(parents=True, exist_ok=True)
    current_path = directory / CURRENT_ARCHIVE
    metadata_path = directory / METADATA_FILE
    partial_path = directory / f"{CURRENT_ARCHIVE}.part"
    previous = _load_metadata(metadata_path)
    headers = _conditional_headers(previous)
    owns_client = client is None
    http = client or httpx.AsyncClient(follow_redirects=True, timeout=180)

    try:
        async with http.stream("GET", source_url, headers=headers) as response:
            if response.status_code == httpx.codes.NOT_MODIFIED:
                if not current_path.exists() or not previous:
                    raise RuntimeError("GTFS source returned 304 but the local artifact is missing")
                return _artifact_from_existing(current_path, previous)
            response.raise_for_status()
            sha256 = hashlib.sha256()
            size_bytes = 0
            with partial_path.open("wb") as target:
                async for chunk in response.aiter_bytes():
                    target.write(chunk)
                    sha256.update(chunk)
                    size_bytes += len(chunk)

            summary = inspect_gtfs(partial_path)
            digest = sha256.hexdigest()
            fetched_at = datetime.now(UTC).isoformat()
            changed = digest != previous.get("sha256")

            if changed:
                _archive_previous(current_path, directory, previous)
                os.replace(partial_path, current_path)
            else:
                partial_path.unlink(missing_ok=True)

            metadata = {
                "sha256": digest,
                "size_bytes": size_bytes,
                "fetched_at": fetched_at,
                "source_url": source_url,
                "source_etag": response.headers.get("etag"),
                "source_last_modified": response.headers.get("last-modified"),
                "summary": asdict(summary),
            }
            _write_metadata(metadata_path, metadata)
            return FeedArtifact(
                path=current_path,
                changed=changed,
                summary=summary,
                **{key: metadata[key] for key in metadata if key != "summary"},
            )
    finally:
        if owns_client:
            await http.aclose()
        partial_path.unlink(missing_ok=True)


def _conditional_headers(metadata: dict[str, Any]) -> dict[str, str]:
    headers: dict[str, str] = {}
    if etag := metadata.get("source_etag"):
        headers["If-None-Match"] = str(etag)
    if last_modified := metadata.get("source_last_modified"):
        headers["If-Modified-Since"] = str(last_modified)
    return headers


def _artifact_from_existing(path: Path, metadata: dict[str, Any]) -> FeedArtifact:
    summary = GtfsSummary(**metadata["summary"])
    return FeedArtifact(
        path=path,
        sha256=metadata["sha256"],
        size_bytes=metadata["size_bytes"],
        fetched_at=metadata["fetched_at"],
        source_url=metadata["source_url"],
        source_etag=metadata.get("source_etag"),
        source_last_modified=metadata.get("source_last_modified"),
        changed=False,
        summary=summary,
    )


def _archive_previous(current_path: Path, directory: Path, metadata: dict[str, Any]) -> None:
    if not current_path.exists() or not metadata.get("sha256"):
        return
    archive_dir = directory / "archive"
    archive_dir.mkdir(exist_ok=True)
    archived = archive_dir / f"gtfs-{str(metadata['sha256'])[:16]}.zip"
    if archived.exists():
        current_path.unlink()
    else:
        os.replace(current_path, archived)


def _load_metadata(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def read_gtfs_metadata(data_dir: str | Path) -> dict[str, Any]:
    directory = Path(data_dir)
    if not (directory / CURRENT_ARCHIVE).exists():
        return {}
    return _load_metadata(directory / METADATA_FILE)


def _write_metadata(path: Path, metadata: dict[str, Any]) -> None:
    temporary = path.with_suffix(".json.part")
    temporary.write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    os.replace(temporary, path)


def main() -> None:
    parser = argparse.ArgumentParser(description="Download and validate Israel's official GTFS feed")
    parser.add_argument("--url")
    parser.add_argument("--data-dir", type=Path)
    args = parser.parse_args()
    settings = get_settings()
    artifact = asyncio.run(
        sync_gtfs(args.url or settings.mot_gtfs_url, args.data_dir or settings.gtfs_data_dir)
    )
    print(
        json.dumps(
            {
                "path": str(artifact.path),
                "sha256": artifact.sha256,
                "sizeBytes": artifact.size_bytes,
                "changed": artifact.changed,
                "summary": asdict(artifact.summary),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
