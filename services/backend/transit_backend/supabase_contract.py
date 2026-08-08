import hashlib
import json
from collections.abc import Mapping

SUPABASE_SMOKE_VERSION = "supabase-accountability-v1"
SUPABASE_TABLE_CONTRACT: Mapping[str, tuple[str, ...]] = {
    "accountability_outcome_revisions": (
        "journey_key",
        "direction_id",
        "evidence_hash",
        "resolver_version",
    ),
    "accountability_route_hourly": (
        "service_date",
        "route_id",
        "hour",
        "source_max_revision_id",
    ),
    "accountability_issue_patterns": (
        "snapshot_date",
        "scope",
        "direction_id",
        "scheduled_stop_calls",
        "schedule_history_coverage_percent",
        "participating_stop_calls",
        "rate_measurement_status",
    ),
    "operation_model_backtests": ("id", "model_version", "quality_gates", "status"),
    "operation_shadow_predictions": (
        "journey_key",
        "base_risk",
        "model_version",
        "source_cutoff_at",
    ),
    "operation_model_activations": ("id", "route_id", "mode", "state"),
    "operation_prediction_decisions": (
        "activation_id",
        "journey_key",
        "warning_issued",
        "source_cutoff_at",
    ),
    "operation_activation_reviews": ("id", "activation_id", "status", "reviewed_at"),
    "coordination_monitoring_snapshots": (
        "window_start",
        "actor_count",
        "signals",
        "status",
    ),
    "release_smoke_receipts": (
        "id",
        "smoke_version",
        "schema_contract_hash",
        "project_ref_hash",
        "verified_at",
        "expires_at",
    ),
}


def supabase_schema_contract_hash() -> str:
    payload = json.dumps(
        {table: list(columns) for table, columns in SUPABASE_TABLE_CONTRACT.items()},
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return hashlib.sha256(payload).hexdigest()


def supabase_project_ref_hash(url: str) -> str:
    return hashlib.sha256(url.rstrip("/").lower().encode()).hexdigest()
