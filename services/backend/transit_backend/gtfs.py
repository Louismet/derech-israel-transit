import csv
import io
import zipfile
from dataclasses import dataclass
from pathlib import Path

REQUIRED_FILES = {"agency.txt", "routes.txt", "stops.txt", "trips.txt", "stop_times.txt"}


@dataclass(frozen=True)
class GtfsSummary:
    agencies: int
    routes: int
    stops: int
    trips: int
    stop_times: int
    route_types: dict[str, int]


def inspect_gtfs(path: str | Path) -> GtfsSummary:
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        missing = REQUIRED_FILES - names
        if missing:
            raise ValueError(f"GTFS archive missing required files: {sorted(missing)}")
        if corrupt_member := archive.testzip():
            raise ValueError(f"GTFS archive contains a corrupt file: {corrupt_member}")
        route_rows = _read_rows(archive, "routes.txt")
        return GtfsSummary(
            agencies=_row_count(archive, "agency.txt"),
            routes=len(route_rows),
            stops=_row_count(archive, "stops.txt"),
            trips=_row_count(archive, "trips.txt"),
            stop_times=_row_count(archive, "stop_times.txt"),
            route_types=_count_values(route_rows, "route_type"),
        )


def _read_rows(archive: zipfile.ZipFile, name: str) -> list[dict[str, str]]:
    content = archive.read(name).decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(content)))


def _row_count(archive: zipfile.ZipFile, name: str) -> int:
    with archive.open(name) as raw, io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as text:
        rows = csv.reader(text)
        next(rows, None)
        return sum(1 for _ in rows)


def _count_values(rows: list[dict[str, str]], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        value = row.get(key, "")
        counts[value] = counts.get(value, 0) + 1
    return counts
