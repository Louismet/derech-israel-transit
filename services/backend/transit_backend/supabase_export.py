from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx

from .accountability import OutcomeRevisionExport, OutcomeStore
from .coordination_monitoring import CoordinationMonitoringStore
from .gtfs_history import GtfsHistoryError, GtfsHistoryStore, completed_service_day_window
from .issue_patterns import (
    aggregate_area_patterns,
    aggregate_issue_patterns,
    attach_participation_measurements,
)
from .outcomes import aggregate_reliability
from .prediction_activation import PredictionActivationStore
from .prediction_shadow import PredictionAuditStore
from .report_store import ReportStore
from .schedule_index import ScheduleIndex

ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")
OUTCOME_CHECKPOINT = "supabase_outcome_revision"


class SupabaseExportError(RuntimeError):
    pass


@dataclass(frozen=True)
class SupabaseExportRun:
    outcome_revisions: int
    checkpoint: int
    daily_aggregates: int
    issue_patterns: int
    model_backtests: int
    shadow_predictions: int
    model_activations: int
    prediction_decisions: int
    activation_reviews: int
    coordination_snapshots: int
    remaining_revisions: bool


class SupabaseRestClient:
    def __init__(
        self,
        url: str,
        service_role_key: str,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not url.startswith("https://"):
            raise ValueError("Supabase URL must use HTTPS")
        if len(service_role_key) < 20:
            raise ValueError("Supabase service role key is missing or invalid")
        self.client = httpx.Client(
            base_url=f"{url.rstrip('/')}/rest/v1",
            headers={
                "apikey": service_role_key,
                "Authorization": f"Bearer {service_role_key}",
            },
            timeout=30,
            transport=transport,
        )

    def upsert(self, table: str, rows: list[dict[str, Any]], *, conflict: str) -> None:
        if not rows:
            return
        response = self.client.post(
            f"/{quote(table, safe='')}",
            params={"on_conflict": conflict},
            headers={"Prefer": "resolution=merge-duplicates,return=minimal"},
            json=rows,
        )
        self._raise_for_status(response)

    def delete_snapshot(self, table: str, snapshot_date: date) -> None:
        response = self.client.delete(
            f"/{quote(table, safe='')}",
            params={"snapshot_date": f"eq.{snapshot_date.isoformat()}"},
            headers={"Prefer": "return=minimal"},
        )
        self._raise_for_status(response)

    @staticmethod
    def _raise_for_status(response: httpx.Response) -> None:
        if response.is_success:
            return
        raise SupabaseExportError(
            f"Supabase accountability export failed with HTTP {response.status_code}"
        )


def export_accountability(
    outcome_store: OutcomeStore,
    client: SupabaseRestClient,
    *,
    report_store: ReportStore | None = None,
    schedule_index: ScheduleIndex | None = None,
    gtfs_history_store: GtfsHistoryStore | None = None,
    prediction_audit_store: PredictionAuditStore | None = None,
    prediction_activation_store: PredictionActivationStore | None = None,
    coordination_monitoring_store: CoordinationMonitoringStore | None = None,
    now: datetime | None = None,
    batch_size: int = 1000,
    maximum_rows: int = 20_000,
    issue_period_days: int = 28,
) -> SupabaseExportRun:
    if batch_size not in range(1, 5001):
        raise ValueError("Supabase export batch size must be between 1 and 5000")
    if maximum_rows < 1:
        raise ValueError("Supabase export maximum rows must be positive")
    if issue_period_days not in range(7, 91):
        raise ValueError("Supabase issue period must be between 7 and 90 days")
    instant = _aware_utc(now or datetime.now(UTC))
    checkpoint = outcome_store.checkpoint(OUTCOME_CHECKPOINT)
    exported = 0
    dirty_dates: set[date] = set()
    while exported < maximum_rows:
        limit = min(batch_size, maximum_rows - exported)
        revisions = outcome_store.revisions_after(checkpoint, limit=limit)
        if not revisions:
            break
        client.upsert(
            "accountability_outcome_revisions",
            [_revision_payload(item) for item in revisions],
            conflict="journey_key,evidence_hash,resolver_version",
        )
        checkpoint = revisions[-1].local_id
        exported += len(revisions)
        dirty_dates.update(item.scheduled_at.astimezone(ISRAEL_TZ).date() for item in revisions)
        if len(revisions) < limit:
            break

    aggregate_rows = []
    for service_date in sorted(dirty_dates):
        aggregate_rows.extend(
            _daily_aggregate_payloads(outcome_store, service_date, checkpoint, instant)
        )
    client.upsert(
        "accountability_route_hourly",
        aggregate_rows,
        conflict="service_date,route_id,hour",
    )

    issue_rows: list[dict[str, Any]] = []
    if report_store is not None:
        issue_start, issue_end = completed_service_day_window(
            issue_period_days,
            now=instant,
        )
        issue_evidence = report_store.issue_evidence(issue_start, issue_end)
        stop_patterns = aggregate_issue_patterns(issue_evidence)
        scopes = tuple(
            dict.fromkeys(
                (item.route_id, item.stop_id, item.direction_id)
                for item in stop_patterns
                if item.direction_id in (0, 1)
            )
        )
        participating_counts: dict[tuple[str, str, int], int] = {}
        historical_counts: dict[tuple[str, str, int], int] = {}
        history_complete = gtfs_history_store is not None
        history_covered_days = 0
        history_total_days = issue_period_days
        history_coverage_percent = 0.0
        history_version_count = 0
        for offset in range(0, len(scopes), 100):
            batch = scopes[offset : offset + 100]
            participating_counts.update(
                report_store.participating_stop_call_counts(
                    issue_start,
                    instant,
                    batch,
                )
            )
            if gtfs_history_store is not None:
                try:
                    history = gtfs_history_store.stop_call_counts(
                        issue_start,
                        issue_end,
                        batch,
                    )
                    historical_counts.update(history.counts)
                    history_complete = history_complete and history.complete
                    history_covered_days = history.covered_days
                    history_total_days = history.total_days
                    history_coverage_percent = history.coverage_percent
                    history_version_count = history.version_count
                except GtfsHistoryError:
                    history_complete = False
        scheduled_counts: dict[tuple[str, str, int], int] | None = None
        scheduled_source = None
        if history_complete:
            scheduled_counts = historical_counts
            scheduled_source = "versioned_gtfs_archive"
        elif schedule_index is not None:
            scheduled_counts = {}
            scheduled_source = "current_gtfs_reconstruction"
            for offset in range(0, len(scopes), 100):
                batch = scopes[offset : offset + 100]
                scheduled_counts.update(
                    schedule_index.scheduled_stop_call_counts(
                        issue_start,
                        issue_end,
                        batch,
                    )
                )
        stop_patterns = attach_participation_measurements(
            stop_patterns,
            scheduled_counts,
            participating_counts,
            scheduled_source=scheduled_source,
            history_covered_days=history_covered_days,
            history_total_days=history_total_days,
            history_coverage_percent=history_coverage_percent,
            history_version_count=history_version_count,
        )
        issue_rows = [
            _stop_pattern_payload(item, issue_start, issue_end, instant)
            for item in stop_patterns
        ] + [
            _area_pattern_payload(item, issue_start, issue_end, instant)
            for item in aggregate_area_patterns(issue_evidence)
        ]
        snapshot_date = instant.astimezone(ISRAEL_TZ).date()
        client.delete_snapshot("accountability_issue_patterns", snapshot_date)
        client.upsert(
            "accountability_issue_patterns",
            issue_rows,
            conflict="snapshot_date,scope,pattern_id",
        )

    model_rows = prediction_audit_store.export_rows() if prediction_audit_store else []
    prediction_rows = (
        prediction_audit_store.export_prediction_rows() if prediction_audit_store else []
    )
    client.upsert("operation_model_backtests", model_rows, conflict="id")
    client.upsert(
        "operation_shadow_predictions",
        prediction_rows,
        conflict="journey_key,model_version,source_cutoff_at",
    )
    activation_rows = (
        prediction_activation_store.export_activation_rows()
        if prediction_activation_store
        else []
    )
    decision_rows = (
        prediction_activation_store.export_decision_rows()
        if prediction_activation_store
        else []
    )
    review_rows = (
        prediction_activation_store.export_review_rows()
        if prediction_activation_store
        else []
    )
    client.upsert("operation_model_activations", activation_rows, conflict="id")
    client.upsert(
        "operation_prediction_decisions",
        decision_rows,
        conflict="activation_id,journey_key,channel,source_cutoff_at",
    )
    client.upsert("operation_activation_reviews", review_rows, conflict="id")
    coordination_rows = (
        coordination_monitoring_store.export_rows(since=instant - timedelta(hours=48))
        if coordination_monitoring_store
        else []
    )
    client.upsert(
        "coordination_monitoring_snapshots",
        coordination_rows,
        conflict="window_start",
    )

    remaining = bool(outcome_store.revisions_after(checkpoint, limit=1))
    if exported:
        outcome_store.save_checkpoint(OUTCOME_CHECKPOINT, checkpoint)
    return SupabaseExportRun(
        outcome_revisions=exported,
        checkpoint=checkpoint,
        daily_aggregates=len(aggregate_rows),
        issue_patterns=len(issue_rows),
        model_backtests=len(model_rows),
        shadow_predictions=len(prediction_rows),
        model_activations=len(activation_rows),
        prediction_decisions=len(decision_rows),
        activation_reviews=len(review_rows),
        coordination_snapshots=len(coordination_rows),
        remaining_revisions=remaining,
    )


def _revision_payload(item: OutcomeRevisionExport) -> dict[str, Any]:
    return {
        "journey_key": item.journey_key,
        "scheduled_at": item.scheduled_at.isoformat(),
        "service_date": item.scheduled_at.astimezone(ISRAEL_TZ).date().isoformat(),
        "route_id": item.route_id,
        "route_label": item.route_label,
        "operator_id": item.operator_id,
        "operator_name": item.operator_name,
        "mode": item.mode,
        "direction_id": item.direction_id,
        "outcome": item.outcome,
        "confidence": item.confidence,
        "actual_delay_seconds": item.actual_delay_seconds,
        "reason_code": item.reason_code,
        "evidence_summary": item.evidence_summary,
        "evidence_references": item.evidence_references,
        "evidence_hash": item.evidence_hash,
        "resolver_version": item.resolver_version,
        "resolved_at": item.resolved_at.isoformat(),
    }


def _daily_aggregate_payloads(
    store: OutcomeStore,
    service_date: date,
    source_max_revision_id: int,
    exported_at: datetime,
) -> list[dict[str, Any]]:
    start = datetime.combine(service_date, time.min, tzinfo=ISRAEL_TZ)
    end = start + timedelta(days=1)
    aggregates = aggregate_reliability(
        store.latest(start, end, through_local_id=source_max_revision_id)
    )
    return [
        {
            "service_date": service_date.isoformat(),
            "route_id": item.route_id,
            "route_label": item.route_label,
            "operator_id": item.operator_id,
            "operator_name": item.operator_name,
            "mode": item.mode,
            "hour": item.hour,
            "scheduled_count": item.scheduled_count,
            "resolved_count": item.resolved_count,
            "unknown_count": item.unknown_count,
            "conflicting_count": item.conflicting_count,
            "operated_count": item.operated_count,
            "official_cancelled_count": item.official_cancelled_count,
            "likely_not_operated_count": item.likely_not_operated_count,
            "evidence_coverage_percent": item.evidence_coverage_percent,
            "observed_operation_percent": item.observed_operation_percent,
            "median_actual_delay_seconds": item.median_actual_delay_seconds,
            "delay_sample_count": item.delay_sample_count,
            "measurement_status": item.measurement_status,
            "source_max_revision_id": source_max_revision_id,
            "exported_at": exported_at.isoformat(),
        }
        for item in aggregates
    ]


def _stop_pattern_payload(
    item: Any,
    start: datetime,
    period_end: datetime,
    exported_at: datetime,
) -> dict[str, Any]:
    return {
        "snapshot_date": exported_at.astimezone(ISRAEL_TZ).date().isoformat(),
        "period_start": start.isoformat(),
        "period_end": period_end.isoformat(),
        "scope": "stop",
        "pattern_id": item.id,
        "report_type": item.report_type,
        "route_id": item.route_id,
        "route_label": item.route_label,
        "operator_id": item.operator_id,
        "operator_name": item.operator_name,
        "mode": item.mode,
        "direction_id": item.direction_id,
        "direction_label": item.direction_label,
        "stop_id": item.stop_id,
        "stop_name": item.stop_name,
        "latitude": item.latitude,
        "longitude": item.longitude,
        "report_count": item.report_count,
        "affected_journeys": item.affected_journeys,
        "corroborated_incidents": item.corroborated_incidents,
        "independent_confirmations": item.independent_confirmations,
        "peak_hour": item.peak_hour,
        "measurement_status": item.measurement_status,
        "scheduled_stop_calls": item.scheduled_stop_calls,
        "scheduled_stop_calls_source": item.scheduled_stop_calls_source,
        "schedule_history_covered_days": item.schedule_history_covered_days,
        "schedule_history_total_days": item.schedule_history_total_days,
        "schedule_history_coverage_percent": item.schedule_history_coverage_percent,
        "schedule_history_version_count": item.schedule_history_version_count,
        "participating_stop_calls": item.participating_stop_calls,
        "participation_coverage_percent": item.participation_coverage_percent,
        "corroborated_incident_percent_of_participating_calls": (
            item.corroborated_incident_percent_of_participating_calls
        ),
        "rate_measurement_status": item.rate_measurement_status,
        "exported_at": exported_at.isoformat(),
    }


def _area_pattern_payload(
    item: Any,
    start: datetime,
    period_end: datetime,
    exported_at: datetime,
) -> dict[str, Any]:
    return {
        "snapshot_date": exported_at.astimezone(ISRAEL_TZ).date().isoformat(),
        "period_start": start.isoformat(),
        "period_end": period_end.isoformat(),
        "scope": "area",
        "pattern_id": item.id,
        "report_type": item.report_type,
        "latitude": item.latitude,
        "longitude": item.longitude,
        "stop_count": item.stop_count,
        "route_count": item.route_count,
        "report_count": item.report_count,
        "affected_journeys": item.affected_journeys,
        "corroborated_incidents": item.corroborated_incidents,
        "measurement_status": item.measurement_status,
        "exported_at": exported_at.isoformat(),
    }


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
