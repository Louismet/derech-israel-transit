import argparse
import asyncio
import csv
import hashlib
import io
import json
import os
import re
import zipfile
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx

from .config import get_settings
from .gtfs import GtfsSummary, inspect_gtfs

CURRENT_ARCHIVE = "israel-public-transportation.zip"
METADATA_FILE = "gtfs-metadata.json"
TRIP_ID_ARCHIVE = "TripIdToDate.zip"
TRIP_ID_METADATA_FILE = "trip-id-metadata.json"
TRIP_ID_FILENAME = "TripIdToDate.txt"
TRIP_ID_REQUIRED_HEADERS = {
    "LineDetailRecordId",
    "Direction",
    "FromDate",
    "ToDate",
    "TripId",
    "DayInWeek",
    "DepartureTime",
}
TRIP_ID_TIME_PATTERN = re.compile(r"^(?P<hour>\d{1,2}):(?P<minute>\d{2})$")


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


@dataclass(frozen=True)
class TripIdArtifact:
    path: Path
    sha256: str
    size_bytes: int
    fetched_at: str
    source_url: str
    source_etag: str | None
    source_last_modified: str | None
    changed: bool
    records: int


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


async def sync_trip_id_map(
    source_url: str,
    data_dir: str | Path,
    *,
    client: httpx.AsyncClient | None = None,
) -> TripIdArtifact:
    directory = Path(data_dir)
    directory.mkdir(parents=True, exist_ok=True)
    current_path = directory / TRIP_ID_ARCHIVE
    metadata_path = directory / TRIP_ID_METADATA_FILE
    partial_path = directory / f"{TRIP_ID_ARCHIVE}.part"
    previous = _load_metadata(metadata_path)
    headers = _conditional_headers(previous)
    owns_client = client is None
    http = client or httpx.AsyncClient(follow_redirects=True, timeout=180)

    try:
        async with http.stream("GET", source_url, headers=headers) as response:
            if response.status_code == httpx.codes.NOT_MODIFIED:
                if not current_path.exists() or not previous:
                    raise RuntimeError(
                        "TripIdToDate source returned 304 but the local artifact is missing"
                    )
                return _trip_id_artifact_from_existing(current_path, previous)
            response.raise_for_status()
            sha256 = hashlib.sha256()
            size_bytes = 0
            with partial_path.open("wb") as target:
                async for chunk in response.aiter_bytes():
                    target.write(chunk)
                    sha256.update(chunk)
                    size_bytes += len(chunk)

            records = inspect_trip_id_map(partial_path)
            digest = sha256.hexdigest()
            fetched_at = datetime.now(UTC).isoformat()
            changed = digest != previous.get("sha256")

            if changed:
                _archive_previous(current_path, directory, previous, prefix="trip-ids")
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
                "records": records,
            }
            _write_metadata(metadata_path, metadata)
            return TripIdArtifact(
                path=current_path,
                changed=changed,
                **metadata,
            )
    finally:
        if owns_client:
            await http.aclose()
        partial_path.unlink(missing_ok=True)


def inspect_trip_id_map(path: str | Path) -> int:
    with zipfile.ZipFile(path) as archive:
        member = next(
            (name for name in archive.namelist() if Path(name).name == TRIP_ID_FILENAME),
            None,
        )
        if member is None:
            raise ValueError(f"Trip ID archive is missing {TRIP_ID_FILENAME}")
        with archive.open(member) as raw:
            reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline=""))
            headers = set(reader.fieldnames or ())
            missing = TRIP_ID_REQUIRED_HEADERS - headers
            if missing:
                raise ValueError(
                    f"Trip ID archive is missing columns: {', '.join(sorted(missing))}"
                )
            records = 0
            for line_number, row in enumerate(reader, start=2):
                try:
                    _validate_trip_id_row(row)
                except (TypeError, ValueError) as error:
                    raise ValueError(
                        f"Trip ID archive has an invalid row at line {line_number}"
                    ) from error
                records += 1
    if records == 0:
        raise ValueError("Trip ID archive contains no mappings")
    return records


def _validate_trip_id_row(row: dict[str | None, str | list[str] | None]) -> None:
    for field in ("LineDetailRecordId", "TripId"):
        value = row.get(field)
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > 128:
            raise ValueError(f"Invalid {field}")
    direction = int(str(row.get("Direction") or ""))
    weekday = int(str(row.get("DayInWeek") or ""))
    if direction not in {1, 2, 3} or weekday not in range(1, 8):
        raise ValueError("Invalid direction or weekday")
    start = _parse_trip_id_date(str(row.get("FromDate") or ""))
    end = _parse_trip_id_date(str(row.get("ToDate") or ""))
    if end < start:
        raise ValueError("Invalid date range")
    match = TRIP_ID_TIME_PATTERN.fullmatch(str(row.get("DepartureTime") or "").strip())
    if not match or int(match.group("hour")) > 47 or int(match.group("minute")) > 59:
        raise ValueError("Invalid departure time")


def _parse_trip_id_date(value: str) -> date:
    date_text, time_text = value.strip().split(" ", 1)
    if time_text != "00:00:00":
        raise ValueError("Invalid trip ID date time")
    day, month, year = (int(part) for part in date_text.split("/"))
    return date(year, month, day)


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


def _archive_previous(
    current_path: Path,
    directory: Path,
    metadata: dict[str, Any],
    *,
    prefix: str = "gtfs",
) -> None:
    if not current_path.exists() or not metadata.get("sha256"):
        return
    archive_dir = directory / "archive"
    archive_dir.mkdir(exist_ok=True)
    archived = archive_dir / f"{prefix}-{str(metadata['sha256'])[:16]}.zip"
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


def read_trip_id_metadata(data_dir: str | Path) -> dict[str, Any]:
    directory = Path(data_dir)
    if not (directory / TRIP_ID_ARCHIVE).exists():
        return {}
    return _load_metadata(directory / TRIP_ID_METADATA_FILE)


def _trip_id_artifact_from_existing(
    path: Path, metadata: dict[str, Any]
) -> TripIdArtifact:
    return TripIdArtifact(
        path=path,
        sha256=metadata["sha256"],
        size_bytes=metadata["size_bytes"],
        fetched_at=metadata["fetched_at"],
        source_url=metadata["source_url"],
        source_etag=metadata.get("source_etag"),
        source_last_modified=metadata.get("source_last_modified"),
        changed=False,
        records=metadata["records"],
    )


def _write_metadata(path: Path, metadata: dict[str, Any]) -> None:
    temporary = path.with_suffix(".json.part")
    temporary.write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    os.replace(temporary, path)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Download and validate Israel's official GTFS and SIRI trip-ID feeds"
    )
    parser.add_argument("--url")
    parser.add_argument("--trip-id-url")
    parser.add_argument("--data-dir", type=Path)
    args = parser.parse_args()
    settings = get_settings()
    async def sync_all() -> tuple[FeedArtifact, TripIdArtifact]:
        data_dir = args.data_dir or settings.gtfs_data_dir
        artifact = await sync_gtfs(args.url or settings.mot_gtfs_url, data_dir)
        trip_ids = await sync_trip_id_map(
            args.trip_id_url or settings.mot_trip_id_url,
            data_dir,
        )
        return artifact, trip_ids

    artifact, trip_ids = asyncio.run(sync_all())
    print(
        json.dumps(
            {
                "path": str(artifact.path),
                "sha256": artifact.sha256,
                "sizeBytes": artifact.size_bytes,
                "changed": artifact.changed,
                "summary": asdict(artifact.summary),
                "tripIdMap": {
                    "path": str(trip_ids.path),
                    "sha256": trip_ids.sha256,
                    "sizeBytes": trip_ids.size_bytes,
                    "changed": trip_ids.changed,
                    "records": trip_ids.records,
                },
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
