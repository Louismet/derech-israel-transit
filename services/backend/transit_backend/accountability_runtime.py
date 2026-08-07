from .accountability import AccountabilityPipeline, OutcomeStore
from .config import Settings
from .report_store import ReportStore
from .schedule_index import INDEX_FILE, ScheduleIndex
from .siri_store import SiriAuditStore


def build_accountability_pipeline(settings: Settings) -> AccountabilityPipeline:
    index_path = settings.gtfs_data_dir / INDEX_FILE
    if not index_path.exists():
        raise RuntimeError(
            f"Schedule index is missing at {index_path}. Rebuild it after the latest GTFS sync."
        )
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
            reputation_retention_days=settings.report_reputation_retention_days,
        )
        if settings.report_store_path.exists() and settings.report_actor_hash_key
        else None
    )
    return AccountabilityPipeline(
        ScheduleIndex(index_path),
        OutcomeStore(settings.outcome_store_path),
        siri_store=siri_store,
        report_store=report_store,
    )
