from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from transit_backend.accountability import OutcomeStore
from transit_backend.outcomes import JourneyEvidence, OfficialJourneyEvidence, resolve_journey
from transit_backend.prediction_shadow import PredictionAuditStore, time_split_backtest
from transit_backend.report_store import ReportIssueEvidence
from transit_backend.supabase_export import (
    SupabaseExportError,
    SupabaseRestClient,
    export_accountability,
)

NOW = datetime(2026, 8, 7, 10, tzinfo=UTC)


def _resolution(index: int):
    return resolve_journey(
        JourneyEvidence(
            journey_key=f"jp:2026-08-07:trip-{index}",
            scheduled_at=NOW + timedelta(minutes=index),
            route_id="route-18",
            route_label="18",
            operator_id="operator-1",
            operator_name="מפעיל",
            mode="bus",
            direction_id=1,
            official=OfficialJourneyEvidence(
                observation_count=1,
                actual_delay_seconds=(120,),
                observation_refs=(f"visit-{index}",),
            ),
        )
    )


def _issue(index: int) -> ReportIssueEvidence:
    return ReportIssueEvidence(
        report_id=f"report-{index}",
        journey_point_id=f"jp:2026-08-07:trip-{index}:1",
        journey_key=f"jp:2026-08-07:trip-{index}",
        report_type="completely_full",
        occurred_at=NOW,
        stop_id="stop-1",
        stop_name="תחנת מרכז",
        route_id="route-18",
        route_label="18",
        operator_id="operator-1",
        operator_name="מפעיל",
        mode="bus",
        latitude=32.08,
        longitude=34.78,
        agreeing_confirmations=2,
        disagreeing_confirmations=0,
        direction_id=1,
        direction_label="מסוף מערב",
    )


def test_export_is_checkpointed_idempotent_and_uses_checkpoint_consistent_aggregates(
    tmp_path,
) -> None:
    store = OutcomeStore(tmp_path / "outcomes.sqlite3")
    store.save_many(tuple(_resolution(index) for index in range(3)), resolved_at=NOW)

    class Client:
        def __init__(self):
            self.upserts = []
            self.deletes = []

        def upsert(self, table, rows, *, conflict):
            self.upserts.append((table, rows, conflict))

        def delete_snapshot(self, table, snapshot_date):
            self.deletes.append((table, snapshot_date))

    class Reports:
        def issue_evidence(self, start, end):
            assert start < end
            return tuple(_issue(index) for index in range(3))

        def participating_stop_call_counts(self, start, end, scopes):
            assert start < end
            return {scope: 30 for scope in scopes}

    class Schedule:
        def scheduled_stop_call_counts(self, start, end, scopes):
            assert start < end
            return {scope: 100 for scope in scopes}

    class History:
        def stop_call_counts(self, start, end, scopes):
            assert start < end

            class Measurement:
                def __init__(self):
                    self.counts = {scope: 100 for scope in scopes}
                    self.covered_days = 28
                    self.total_days = 28
                    self.coverage_percent = 100
                    self.version_count = 2
                    self.complete = True

            return Measurement()

    class Activations:
        def export_activation_rows(self):
            return [{"id": "activation-1"}]

        def export_decision_rows(self):
            return [
                {
                    "activation_id": "activation-1",
                    "journey_key": "jp:2026-08-07:trip-1",
                    "channel": "nearby",
                }
            ]

        def export_review_rows(self):
            return [{"id": "review-1"}]

    class CoordinationMonitoring:
        def export_rows(self, *, since):
            assert since == NOW - timedelta(hours=48)
            return [
                {
                    "window_start": NOW.isoformat(),
                    "window_end": (NOW + timedelta(hours=1)).isoformat(),
                    "actor_count": 4,
                    "signals": ["official_contradiction_cluster"],
                    "status": "observe",
                }
            ]

    client = Client()
    prediction_audits = PredictionAuditStore(tmp_path / "prediction.sqlite3")
    prediction_audits.save(time_split_backtest(()), created_at=NOW)
    first = export_accountability(
        store,
        client,
        report_store=Reports(),
        schedule_index=Schedule(),
        gtfs_history_store=History(),
        prediction_audit_store=prediction_audits,
        prediction_activation_store=Activations(),
        coordination_monitoring_store=CoordinationMonitoring(),
        now=NOW,
        batch_size=1,
        maximum_rows=2,
    )

    assert first.outcome_revisions == 2
    assert first.checkpoint == 2
    assert first.remaining_revisions is True
    assert first.daily_aggregates == 1
    hourly = [call for call in client.upserts if call[0] == "accountability_route_hourly"][-1]
    assert hourly[1][0]["scheduled_count"] == 2
    assert hourly[1][0]["source_max_revision_id"] == 2
    outcomes = [call for call in client.upserts if call[0] == "accountability_outcome_revisions"]
    assert sum(len(call[1]) for call in outcomes) == 2
    assert "local_id" not in outcomes[0][1][0]
    assert outcomes[0][1][0]["service_date"] == "2026-08-07"
    assert outcomes[0][1][0]["direction_id"] == 1
    assert first.issue_patterns == 2
    issue_rows = next(
        call[1]
        for call in client.upserts
        if call[0] == "accountability_issue_patterns"
    )
    stop_pattern = next(row for row in issue_rows if row["scope"] == "stop")
    assert stop_pattern["direction_id"] == 1
    assert stop_pattern["direction_label"] == "מסוף מערב"
    assert stop_pattern["scheduled_stop_calls"] == 100
    assert stop_pattern["scheduled_stop_calls_source"] == "versioned_gtfs_archive"
    assert stop_pattern["schedule_history_covered_days"] == 28
    assert stop_pattern["schedule_history_total_days"] == 28
    assert stop_pattern["schedule_history_coverage_percent"] == 100
    assert stop_pattern["schedule_history_version_count"] == 2
    assert stop_pattern["participating_stop_calls"] == 30
    assert stop_pattern["participation_coverage_percent"] == 30
    assert stop_pattern["corroborated_incident_percent_of_participating_calls"] == 10
    assert stop_pattern["rate_measurement_status"] == "eligible"
    assert "direction_id" not in next(
        row for row in issue_rows if row["scope"] == "area"
    )
    assert first.model_backtests == 1
    assert first.model_activations == 1
    assert first.prediction_decisions == 1
    assert first.activation_reviews == 1
    assert first.coordination_snapshots == 1
    model_call = [call for call in client.upserts if call[0] == "operation_model_backtests"]
    assert model_call[0][1][0]["model_version"] == "1.0.0"
    assert any(call[0] == "operation_model_activations" for call in client.upserts)
    assert any(call[0] == "operation_prediction_decisions" for call in client.upserts)
    assert any(call[0] == "operation_activation_reviews" for call in client.upserts)
    coordination_call = next(
        call
        for call in client.upserts
        if call[0] == "coordination_monitoring_snapshots"
    )
    assert coordination_call[2] == "window_start"
    assert "group_fingerprint" not in coordination_call[1][0]
    assert not any("actor_hash" in field for field in coordination_call[1][0])
    assert client.deletes[0][0] == "accountability_issue_patterns"

    second = export_accountability(
        store,
        client,
        now=NOW + timedelta(minutes=1),
        batch_size=10,
    )
    assert second.outcome_revisions == 1
    assert second.checkpoint == 3
    assert second.remaining_revisions is False
    final_hourly = [
        call for call in client.upserts if call[0] == "accountability_route_hourly"
    ][-1]
    assert final_hourly[1][0]["scheduled_count"] == 3
    assert second.issue_patterns == 0
    assert second.coordination_snapshots == 0

    empty = export_accountability(store, client, now=NOW + timedelta(minutes=2))
    assert empty.outcome_revisions == 0
    assert empty.daily_aggregates == 0
    assert empty.coordination_snapshots == 0
    with pytest.raises(ValueError, match="batch size"):
        export_accountability(store, client, batch_size=0)


def test_supabase_rest_client_uses_service_role_and_never_echoes_response_body() -> None:
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(201)

    secret = "service-role-secret-value-123456"
    client = SupabaseRestClient(
        "https://project.supabase.co",
        secret,
        transport=httpx.MockTransport(handler),
    )
    client.upsert("accountability_route_hourly", [], conflict="route_id")
    client.upsert(
        "accountability_route_hourly",
        [{"route_id": "18"}],
        conflict="service_date,route_id,hour",
    )
    client.delete_snapshot("accountability_issue_patterns", NOW.date())

    assert len(requests) == 2
    assert requests[0].headers["authorization"] == f"Bearer {secret}"
    assert "on_conflict=service_date%2Croute_id%2Chour" in str(requests[0].url)
    assert "snapshot_date=eq.2026-08-07" in str(requests[1].url)

    failing = SupabaseRestClient(
        "https://project.supabase.co",
        secret,
        transport=httpx.MockTransport(lambda request: httpx.Response(500, text=secret)),
    )
    with pytest.raises(SupabaseExportError) as captured:
        failing.upsert("accountability_route_hourly", [{"route_id": "18"}], conflict="route_id")
    assert secret not in str(captured.value)
    with pytest.raises(ValueError, match="HTTPS"):
        SupabaseRestClient("http://project.supabase.co", secret)
    with pytest.raises(ValueError, match="missing"):
        SupabaseRestClient("https://project.supabase.co", "short")


def test_checkpoint_does_not_advance_when_a_derived_export_fails(tmp_path) -> None:
    store = OutcomeStore(tmp_path / "outcomes.sqlite3")
    store.save(_resolution(1), resolved_at=NOW)

    class FailingClient:
        def upsert(self, table, rows, *, conflict):
            del rows, conflict
            if table == "accountability_route_hourly":
                raise SupabaseExportError("derived export failed")

    with pytest.raises(SupabaseExportError, match="derived"):
        export_accountability(store, FailingClient(), now=NOW)
    assert store.checkpoint("supabase_outcome_revision") == 0


def test_coordination_migration_is_private_and_contains_no_member_identifiers() -> None:
    workspace = Path(__file__).resolve().parents[3]
    migration = (
        workspace / "supabase/migrations/202608070005_coordination_monitoring.sql"
    ).read_text(encoding="utf-8")
    normalized = migration.lower()

    assert "create table public.coordination_monitoring_snapshots" in normalized
    assert "enable row level security" in normalized
    assert "revoke all on table public.coordination_monitoring_snapshots" in normalized
    assert "from anon, authenticated" in normalized
    for forbidden in (
        "group_fingerprint",
        "actor_hash",
        "ip_address",
        "latitude",
        "longitude",
    ):
        assert forbidden not in normalized
