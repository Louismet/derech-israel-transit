import json
import logging
import time
from dataclasses import asdict

from .accountability import OutcomeStore
from .config import get_settings
from .coordination_monitoring import CoordinationMonitoringStore
from .gtfs_history import GTFS_HISTORY_INDEX_FILE, GtfsHistoryStore
from .prediction_activation import PredictionActivationStore
from .prediction_shadow import PredictionAuditStore
from .report_store import ReportStore
from .schedule_index import INDEX_FILE, ScheduleIndex
from .supabase_export import SupabaseRestClient, export_accountability

LOGGER = logging.getLogger("derech.supabase-export")


def main() -> None:  # pragma: no cover - long-running operations entry point
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = get_settings()
    if not settings.supabase_export_configured:
        raise SystemExit(
            "SUPABASE_EXPORT_ENABLED, SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required"
        )
    if not settings.outcome_store_path.exists():
        raise SystemExit("The local accountability outcome store does not exist")
    outcome_store = OutcomeStore(settings.outcome_store_path)
    report_store = (
        ReportStore(
            settings.report_store_path,
            actor_hash_key=settings.report_actor_hash_key,
            maximum_attempts=settings.report_maximum_attempts,
        )
        if settings.report_store_path.exists() and settings.report_actor_hash_key
        else None
    )
    client = SupabaseRestClient(
        settings.supabase_url or "",
        settings.supabase_service_role_key or "",
    )
    schedule_index_path = settings.gtfs_data_dir / INDEX_FILE
    schedule_index = (
        ScheduleIndex(schedule_index_path)
        if settings.schedule_index_enabled and schedule_index_path.exists()
        else None
    )
    gtfs_history_path = settings.gtfs_data_dir / GTFS_HISTORY_INDEX_FILE
    gtfs_history_store = (
        GtfsHistoryStore(gtfs_history_path) if gtfs_history_path.exists() else None
    )
    prediction_audit_store = (
        PredictionAuditStore(settings.prediction_audit_path)
        if settings.prediction_audit_path.exists()
        else None
    )
    prediction_activation_store = (
        PredictionActivationStore(settings.prediction_audit_path)
        if settings.prediction_audit_path.exists()
        else None
    )
    coordination_monitoring_store = CoordinationMonitoringStore(
        settings.coordination_monitoring_path,
        retention_days=settings.coordination_monitoring_retention_days,
        fingerprint_retention_days=settings.coordination_fingerprint_retention_days,
    )
    while True:
        try:
            run = export_accountability(
                outcome_store,
                client,
                report_store=report_store,
                schedule_index=schedule_index,
                gtfs_history_store=gtfs_history_store,
                prediction_audit_store=prediction_audit_store,
                prediction_activation_store=prediction_activation_store,
                coordination_monitoring_store=coordination_monitoring_store,
                batch_size=settings.supabase_export_batch_size,
                maximum_rows=settings.supabase_export_maximum_rows,
                issue_period_days=settings.supabase_issue_period_days,
            )
            LOGGER.info(
                "supabase_export %s",
                json.dumps(asdict(run), ensure_ascii=False),
            )
        except Exception:
            LOGGER.exception("supabase_export_failed")
        time.sleep(settings.supabase_export_interval_seconds)


if __name__ == "__main__":  # pragma: no cover
    main()
