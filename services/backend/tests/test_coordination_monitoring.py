from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from transit_backend.coordination_monitoring import (
    CoordinationMonitor,
    CoordinationMonitoringError,
    CoordinationMonitoringStore,
    CoordinationSnapshot,
    _evaluate_snapshot,
)
from transit_backend.device_integrity import DeviceIntegrityStore
from transit_backend.report_store import ReportStore
from transit_backend.sqlite_runtime import sqlite_connection

START = datetime(2026, 8, 7, 5, tzinfo=UTC)
END = START + timedelta(hours=1)
ACTORS = ("a" * 64, "b" * 64, "c" * 64, "d" * 64)


def _snapshot(start: datetime, **overrides) -> CoordinationSnapshot:
    values = CoordinationSnapshot(
        window_start=start,
        window_end=start + timedelta(hours=1),
        hour_of_week=104,
        report_count=4,
        confirmation_count=4,
        actor_count=4,
        journey_point_count=2,
        attested_actor_count=4,
        agreeing_confirmation_count=4,
        disagreeing_confirmation_count=0,
        top_journey_actor_count=2,
        top_journey_point_id="jp:baseline",
        repeated_pair_journey_max=0,
        reciprocal_pair_count=0,
        official_known_events=12,
        official_incorrect_events=0,
        official_incorrect_share=0.0,
        apple_risk_actor_count=4,
        apple_risk_p90=1,
        apple_risk_maximum=1,
        group_fingerprint=None,
        baseline_samples=8,
        signals=(),
        status="normal",
        evaluated_at=start + timedelta(hours=2),
    )
    return replace(values, **overrides)


def _insert_coordination_pattern(report_path, device_path) -> None:
    pairings = ((0, 1), (1, 0), (2, 3), (3, 2))
    with sqlite_connection(report_path) as connection:
        for journey_index in range(3):
            journey_point_id = f"jp:2026-08-07:trip-{journey_index}:1"
            journey_key = f"journey:{journey_index}"
            for actor_index, actor_hash in enumerate(ACTORS):
                report_id = f"report-{journey_index}-{actor_index}"
                connection.execute(
                    """
                    INSERT INTO reports(
                      id, journey_point_id, journey_key, actor_hash, report_type,
                      occurred_at, received_at, expected_at,
                      horizontal_accuracy_meters, proximity_bucket,
                      eligibility_strength, expires_at, device_attested
                    ) VALUES (?, ?, ?, ?, 'did_not_arrive', ?, ?, ?, 20, '0-50',
                              'eligible', ?, 1)
                    """,
                    (
                        report_id,
                        journey_point_id,
                        journey_key,
                        actor_hash,
                        START.isoformat(),
                        (START + timedelta(minutes=10)).isoformat(),
                        START.isoformat(),
                        END.isoformat(),
                    ),
                )
            for reporter_index, confirmer_index in pairings:
                connection.execute(
                    """
                    INSERT INTO confirmations(
                      id, report_id, actor_hash, agrees, confirmed_at,
                      horizontal_accuracy_meters, proximity_bucket, device_attested
                    ) VALUES (?, ?, ?, 1, ?, 20, '0-50', 1)
                    """,
                    (
                        f"confirmation-{journey_index}-{reporter_index}-{confirmer_index}",
                        f"report-{journey_index}-{reporter_index}",
                        ACTORS[confirmer_index],
                        (START + timedelta(minutes=11)).isoformat(),
                    ),
                )
            for actor_hash in ACTORS:
                connection.execute(
                    """
                    INSERT INTO contributor_reputation_events(
                      actor_hash, journey_key, verdict, source_reason_code,
                      subject_refs_json, resolved_at
                    ) VALUES (?, ?, 'incorrect', 'official_observation', '[]', ?)
                    """,
                    (actor_hash, journey_key, (END + timedelta(hours=6)).isoformat()),
                )
        connection.execute(
            """
            INSERT INTO confirmations(
              id, report_id, actor_hash, agrees, confirmed_at,
              horizontal_accuracy_meters, proximity_bucket, device_attested
            ) VALUES ('confirmation-disagreement', 'report-0-0', ?, 0, ?, 20, '0-50', 1)
            """,
            (ACTORS[2], (START + timedelta(minutes=12)).isoformat()),
        )

    with sqlite_connection(device_path) as connection:
        for index, actor_hash in enumerate(ACTORS):
            connection.execute(
                """
                INSERT INTO ios_app_attest_keys(
                  key_id_hash, actor_hash, public_key_spki, receipt_encrypted,
                  environment, registered_at, risk_metric
                ) VALUES (?, ?, ?, ?, 'production', ?, ?)
                """,
                (
                    f"key-{index}",
                    actor_hash,
                    b"public-key",
                    b"encrypted-receipt",
                    START.isoformat(),
                    10 + index,
                ),
            )


def test_monitor_learns_before_baseline_and_fails_closed_without_reports(tmp_path) -> None:
    report_path = tmp_path / "reports.sqlite3"
    ReportStore(report_path, actor_hash_key="server-secret-" * 4)
    output = CoordinationMonitoringStore(tmp_path / "monitor.sqlite3")
    monitor = CoordinationMonitor(
        report_store_path=report_path,
        device_integrity_store_path=None,
        output_store=output,
        fingerprint_key="server-secret-" * 4,
    )

    snapshot = monitor.evaluate(START, END, evaluated_at=END)
    assert snapshot.status == "learning"
    assert snapshot.signals == ()
    assert snapshot.actor_count == 0

    missing = CoordinationMonitor(
        report_store_path=tmp_path / "missing.sqlite3",
        device_integrity_store_path=None,
        output_store=output,
        fingerprint_key="server-secret-" * 4,
    )
    with pytest.raises(CoordinationMonitoringError, match="not available"):
        missing.evaluate(START, END, evaluated_at=END)


def test_monitor_flags_only_aggregate_multi_signal_pattern_and_stores_no_actor_ids(
    tmp_path,
) -> None:
    report_path = tmp_path / "reports.sqlite3"
    device_path = tmp_path / "integrity.sqlite3"
    ReportStore(report_path, actor_hash_key="server-secret-" * 4)
    DeviceIntegrityStore(device_path, actor_hash_key="server-secret-" * 4)
    _insert_coordination_pattern(report_path, device_path)
    output = CoordinationMonitoringStore(tmp_path / "monitor.sqlite3")
    for weeks_ago in range(8, 0, -1):
        baseline_start = START - timedelta(weeks=weeks_ago)
        output.upsert(_snapshot(baseline_start))
    monitor = CoordinationMonitor(
        report_store_path=report_path,
        device_integrity_store_path=device_path,
        output_store=output,
        fingerprint_key="server-secret-" * 4,
    )

    snapshot = monitor.evaluate(START, END, evaluated_at=END + timedelta(hours=6))

    assert snapshot.status == "review"
    assert snapshot.baseline_samples == 8
    assert snapshot.actor_count == 4
    assert snapshot.repeated_pair_journey_max == 3
    assert snapshot.reciprocal_pair_count == 2
    assert snapshot.disagreeing_confirmation_count == 1
    assert snapshot.official_incorrect_share == 1.0
    assert snapshot.apple_risk_p90 == 13
    assert snapshot.signals == (
        "repeated_reciprocal_confirmations",
        "official_contradiction_cluster",
        "apple_key_creation_anomaly",
    )
    assert snapshot.group_fingerprint is not None
    assert len(snapshot.group_fingerprint) == 64
    assert output.review_snapshots() == (snapshot,)

    with sqlite_connection(output.path) as connection:
        rows = connection.execute("SELECT * FROM coordination_snapshots").fetchall()
    persisted_text = "\n".join(str(value) for row in rows for value in row if value is not None)
    assert all(actor_hash not in persisted_text for actor_hash in ACTORS)

    monitor.evaluate(START, END, evaluated_at=END + timedelta(hours=7))
    with sqlite_connection(output.path) as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM coordination_snapshots WHERE window_start = ?",
            (START.isoformat(),),
        ).fetchone()[0] == 1


def test_monitor_store_redacts_group_links_before_aggregate_metrics(tmp_path) -> None:
    store = CoordinationMonitoringStore(
        tmp_path / "monitor.sqlite3",
        retention_days=30,
        fingerprint_retention_days=7,
    )
    old = START - timedelta(days=31)
    recent = START - timedelta(days=8)
    store.upsert(_snapshot(old, group_fingerprint="old"))
    store.upsert(_snapshot(recent, group_fingerprint="recent"))

    result = store.maintain(now=START)

    assert result.snapshots_removed == 1
    assert result.fingerprints_removed == 1
    history = store.history(hour_of_week=104, before=END)
    assert len(history) == 1
    assert history[0].group_fingerprint is None


def test_monitor_store_exports_only_recent_aggregate_review_data(tmp_path) -> None:
    store = CoordinationMonitoringStore(tmp_path / "monitor.sqlite3")
    old = START - timedelta(days=3)
    recent = START - timedelta(hours=4)
    store.upsert(
        _snapshot(
            old,
            group_fingerprint="old-private-fingerprint",
            signals=("journey_point_actor_burst",),
            status="observe",
        )
    )
    store.upsert(
        _snapshot(
            recent,
            group_fingerprint="recent-private-fingerprint",
            signals=(
                "repeated_reciprocal_confirmations",
                "official_contradiction_cluster",
            ),
            status="review",
        )
    )

    rows = store.export_rows(since=START - timedelta(hours=48))

    assert len(rows) == 1
    assert rows[0]["window_start"] == recent.isoformat()
    assert rows[0]["signals"] == [
        "repeated_reciprocal_confirmations",
        "official_contradiction_cluster",
    ]
    assert rows[0]["status"] == "review"
    assert "group_fingerprint" not in rows[0]
    exported_text = str(rows[0])
    assert "private-fingerprint" not in exported_text
    assert all(actor_hash not in exported_text for actor_hash in ACTORS)

    with pytest.raises(ValueError, match="export limit"):
        store.export_rows(since=START, limit=0)


def test_monitor_validates_privacy_and_window_guards(tmp_path) -> None:
    with pytest.raises(ValueError, match="retention"):
        CoordinationMonitoringStore(tmp_path / "bad.sqlite3", retention_days=10)
    with pytest.raises(ValueError, match="fingerprint retention"):
        CoordinationMonitoringStore(
            tmp_path / "bad-fingerprint.sqlite3",
            retention_days=30,
            fingerprint_retention_days=31,
        )
    output = CoordinationMonitoringStore(tmp_path / "monitor.sqlite3")
    with pytest.raises(ValueError, match="baseline limit"):
        output.history(hour_of_week=104, before=START, limit=0)
    with pytest.raises(ValueError, match="review limit"):
        output.review_snapshots(limit=0)
    with pytest.raises(ValueError, match="fingerprint key"):
        CoordinationMonitor(
            report_store_path=tmp_path / "reports.sqlite3",
            device_integrity_store_path=None,
            output_store=output,
            fingerprint_key="short",
        )
    with pytest.raises(ValueError, match="baseline samples"):
        CoordinationMonitor(
            report_store_path=tmp_path / "reports.sqlite3",
            device_integrity_store_path=None,
            output_store=output,
            fingerprint_key="server-secret-" * 4,
            minimum_baseline_samples=3,
        )
    ReportStore(tmp_path / "reports.sqlite3", actor_hash_key="server-secret-" * 4)
    monitor = CoordinationMonitor(
        report_store_path=tmp_path / "reports.sqlite3",
        device_integrity_store_path=None,
        output_store=output,
        fingerprint_key="server-secret-" * 4,
    )
    with pytest.raises(ValueError, match="window"):
        monitor.evaluate(END, START, evaluated_at=END)
    with pytest.raises(ValueError, match="timezone"):
        monitor.evaluate(START.replace(tzinfo=None), END, evaluated_at=END)


def test_single_anomaly_is_observed_but_never_escalated_to_review() -> None:
    history = tuple(
        _snapshot(START - timedelta(weeks=week)) for week in range(8, 0, -1)
    )
    burst = _snapshot(
        START,
        top_journey_actor_count=9,
        baseline_samples=8,
        status="learning",
    )

    signals, status = _evaluate_snapshot(
        burst,
        history,
        minimum_baseline_samples=8,
    )
    assert signals == ("journey_point_actor_burst",)
    assert status == "observe"

    signals, status = _evaluate_snapshot(
        _snapshot(START),
        history,
        minimum_baseline_samples=8,
    )
    assert signals == ()
    assert status == "normal"
