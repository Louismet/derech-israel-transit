import argparse
import json
from dataclasses import asdict
from datetime import datetime

from .accountability import AccountabilityPipeline, OutcomeStore
from .config import get_settings
from .report_store import ReportStore
from .schedule_index import INDEX_FILE, ScheduleIndex
from .siri_store import SiriAuditStore


def main() -> None:  # pragma: no cover - exercised as an installed operations command
    parser = argparse.ArgumentParser(description="Resolve scheduled journeys into audited outcomes")
    parser.add_argument("--start", required=True, type=datetime.fromisoformat)
    parser.add_argument("--end", required=True, type=datetime.fromisoformat)
    args = parser.parse_args()
    if args.start.utcoffset() is None or args.end.utcoffset() is None:
        parser.error("--start and --end must include UTC offsets")
    settings = get_settings()
    siri_store = (
        SiriAuditStore(
            settings.siri_audit_path,
            raw_encryption_key=settings.siri_raw_encryption_key,
            raw_retention_days=settings.raw_retention_days,
        )
        if settings.siri_audit_path.exists()
        else None
    )
    report_store = (
        ReportStore(
            settings.report_store_path,
            actor_hash_key=settings.report_actor_hash_key,
            maximum_attempts=settings.report_maximum_attempts,
        )
        if settings.report_store_path.exists() and settings.report_actor_hash_key
        else None
    )
    run = AccountabilityPipeline(
        ScheduleIndex(settings.gtfs_data_dir / INDEX_FILE),
        OutcomeStore(settings.outcome_store_path),
        siri_store=siri_store,
        report_store=report_store,
    ).resolve_window(args.start, args.end)
    print(json.dumps(asdict(run), ensure_ascii=False, default=str))


if __name__ == "__main__":  # pragma: no cover
    main()
