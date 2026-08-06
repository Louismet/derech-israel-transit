import argparse
import csv
import hashlib
import io
import json
import os
import shutil
import zipfile
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from .config import get_settings
from .feed_sync import CURRENT_ARCHIVE
from .gtfs import inspect_gtfs

OTP_ARCHIVE = "otp-israel-mot-gtfs.zip"
REPORT_FILE = "otp-gtfs-normalization.json"
FALLBACK_AGENCY_URL = "https://www.gov.il/he/departments/ministry_of_transport_and_road_safety"


@dataclass(frozen=True)
class NormalizationFix:
    file: str
    rowId: str
    field: str
    before: str
    after: str
    reason: str


@dataclass(frozen=True)
class NormalizationResult:
    path: Path
    sourceSha256: str
    outputSha256: str
    createdAt: str
    fixes: list[NormalizationFix]


def normalize_for_otp(source: str | Path, output_dir: str | Path) -> NormalizationResult:
    source_path = Path(source)
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    output_path = directory / OTP_ARCHIVE
    partial_path = directory / f"{OTP_ARCHIVE}.part"
    fixes: list[NormalizationFix] = []

    try:
        with zipfile.ZipFile(source_path) as source_zip:
            referenced_stop_ids = _stop_ids_referenced_by_trips(source_zip)
            with zipfile.ZipFile(
                partial_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
            ) as target_zip:
                _copy_normalized_files(
                    source_zip,
                    target_zip,
                    referenced_stop_ids,
                    fixes,
                )

        inspect_gtfs(partial_path)
        output_sha = _sha256(partial_path)
        os.replace(partial_path, output_path)
        result = NormalizationResult(
            path=output_path,
            sourceSha256=_sha256(source_path),
            outputSha256=output_sha,
            createdAt=datetime.now(UTC).isoformat(),
            fixes=fixes,
        )
        _write_report(directory / REPORT_FILE, result)
        return result
    finally:
        partial_path.unlink(missing_ok=True)


def _copy_normalized_files(
    source_zip: zipfile.ZipFile,
    target_zip: zipfile.ZipFile,
    referenced_stop_ids: set[str],
    fixes: list[NormalizationFix],
) -> None:
            for member in source_zip.infolist():
                if member.filename == "translations.txt" and _uses_legacy_translations(
                    source_zip.read(member)
                ):
                    fixes.append(
                        NormalizationFix(
                            file="translations.txt",
                            rowId="*",
                            field="schema",
                            before="trans_id,lang,translation",
                            after="omitted from OTP derivative",
                            reason=(
                                "The optional source file uses a legacy schema that cannot be "
                                "mapped safely to current GTFS translations"
                            ),
                        )
                    )
                    continue
                clean_member = _clean_zip_info(member)
                if member.filename == "agency.txt":
                    normalized, agency_fixes = _normalize_agencies(source_zip.read(member))
                    fixes.extend(agency_fixes)
                    target_zip.writestr(clean_member, normalized)
                elif member.filename == "routes.txt":
                    normalized, route_fixes = _normalize_routes(source_zip.read(member))
                    fixes.extend(route_fixes)
                    target_zip.writestr(clean_member, normalized)
                elif member.filename == "stops.txt":
                    normalized, stop_fixes = _normalize_stops(
                        source_zip.read(member), referenced_stop_ids
                    )
                    fixes.extend(stop_fixes)
                    target_zip.writestr(clean_member, normalized)
                else:
                    with source_zip.open(member) as source_file, target_zip.open(
                        clean_member, "w"
                    ) as target_file:
                        shutil.copyfileobj(source_file, target_file, length=4 * 1024 * 1024)


def _stop_ids_referenced_by_trips(source_zip: zipfile.ZipFile) -> set[str]:
    with source_zip.open("stop_times.txt") as raw:
        rows = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline=""))
        return {row["stop_id"] for row in rows if row.get("stop_id")}


def _clean_zip_info(member: zipfile.ZipInfo) -> zipfile.ZipInfo:
    clean = zipfile.ZipInfo(filename=member.filename, date_time=member.date_time)
    clean.compress_type = zipfile.ZIP_DEFLATED
    clean.external_attr = member.external_attr
    clean.internal_attr = member.internal_attr
    clean.create_system = member.create_system
    clean.flag_bits = member.flag_bits & ~0x08
    return clean


def _uses_legacy_translations(content: bytes) -> bool:
    header = content.decode("utf-8-sig", errors="replace").splitlines()[0]
    return header.strip().lower() == "trans_id,lang,translation"


def _normalize_agencies(content: bytes) -> tuple[bytes, list[NormalizationFix]]:
    text = content.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=reader.fieldnames, lineterminator="\n")
    writer.writeheader()
    fixes: list[NormalizationFix] = []
    for row in reader:
        if not row.get("agency_url", "").strip():
            fixes.append(
                NormalizationFix(
                    file="agency.txt",
                    rowId=row.get("agency_id", ""),
                    field="agency_url",
                    before=row.get("agency_url", ""),
                    after=FALLBACK_AGENCY_URL,
                    reason="GTFS requires agency_url; the official source row is empty",
                )
            )
            row["agency_url"] = FALLBACK_AGENCY_URL
        if not row.get("agency_timezone", "").strip():
            fixes.append(
                NormalizationFix(
                    file="agency.txt",
                    rowId=row.get("agency_id", ""),
                    field="agency_timezone",
                    before=row.get("agency_timezone", ""),
                    after="Asia/Jerusalem",
                    reason="GTFS requires an agency timezone",
                )
            )
            row["agency_timezone"] = "Asia/Jerusalem"
        writer.writerow(row)
    return output.getvalue().encode("utf-8-sig"), fixes


def _normalize_routes(content: bytes) -> tuple[bytes, list[NormalizationFix]]:
    text = content.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=reader.fieldnames, lineterminator="\n")
    writer.writeheader()
    fixes: list[NormalizationFix] = []
    for row in reader:
        if row.get("route_type") == "8":
            fixes.append(
                NormalizationFix(
                    file="routes.txt",
                    rowId=row.get("route_id", ""),
                    field="route_type",
                    before="8",
                    after="1501",
                    reason=(
                        "The source uses legacy type 8 for shared taxis; current extended GTFS "
                        "uses the 1500 taxi range"
                    ),
                )
            )
            row["route_type"] = "1501"
        writer.writerow(row)
    return output.getvalue().encode("utf-8-sig"), fixes


def _normalize_stops(
    content: bytes, referenced_stop_ids: set[str]
) -> tuple[bytes, list[NormalizationFix]]:
    text = content.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=reader.fieldnames, lineterminator="\n")
    writer.writeheader()
    fixes: list[NormalizationFix] = []
    for row in reader:
        stop_id = row.get("stop_id", "")
        if stop_id in referenced_stop_ids and row.get("location_type") not in (None, "", "0"):
            before = row["location_type"]
            fixes.append(
                NormalizationFix(
                    file="stops.txt",
                    rowId=stop_id,
                    field="location_type",
                    before=before,
                    after="0",
                    reason=(
                        "GTFS stop_times may reference only boarding locations; the source "
                        f"references this location_type {before} row directly"
                    ),
                )
            )
            row["location_type"] = "0"
        writer.writerow(row)
    return output.getvalue().encode("utf-8-sig"), fixes


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(4 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _write_report(path: Path, result: NormalizationResult) -> None:
    temporary = path.with_suffix(".json.part")
    temporary.write_text(
        json.dumps(asdict(result), ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    os.replace(temporary, path)


def main() -> None:
    parser = argparse.ArgumentParser(description="Create an audited OTP-compatible GTFS copy")
    parser.add_argument("--source", type=Path)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    settings = get_settings()
    data_dir = args.output_dir or settings.gtfs_data_dir
    result = normalize_for_otp(args.source or data_dir / CURRENT_ARCHIVE, data_dir)
    print(json.dumps(asdict(result), ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
