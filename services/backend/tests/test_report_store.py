from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from transit_backend.models import (
    ReportConfirmationSubmission,
    ReportSubmission,
    ReportType,
)
from transit_backend.outcomes import JourneyResolution, ResolvedOutcome
from transit_backend.report_store import (
    DuplicateConfirmationError,
    DuplicateReportError,
    ExpiredReportError,
    OwnReportConfirmationError,
    ReportNotFoundError,
    ReportRateLimitError,
    ReportStore,
)
from transit_backend.reporting import evaluate_report
from transit_backend.schedule_index import JourneyPointContext
from transit_backend.sqlite_runtime import sqlite_connection

NOW = datetime.now(UTC)
ACTOR_A = "a" * 64
ACTOR_B = "b" * 64
ACTOR_C = "c" * 64
ACTOR_D = "d" * 64
ACTOR_E = "e" * 64


def _submission(journey_point_id="jp:2026-08-07:trip-18:1", **overrides):
    values = {
        "journeyPointId": journey_point_id,
        "type": ReportType.ARRIVED,
        "occurredAt": NOW,
        "expectedAt": NOW,
        "location": {"latitude": 32.123456, "longitude": 34.987654},
        "horizontalAccuracyMeters": 20,
    }
    values.update(overrides)
    return ReportSubmission(**values)


def _decision(report, proximity=25):
    return evaluate_report(
        report,
        expected_at=NOW,
        proximity_meters=proximity,
        now=NOW,
    )


def _confirmation(**overrides):
    values = {
        "agrees": True,
        "occurredAt": NOW,
        "location": {"latitude": 32.123456, "longitude": 34.987654},
        "horizontalAccuracyMeters": 20,
    }
    values.update(overrides)
    return ReportConfirmationSubmission(**values)


def _resolution(reason_code="official_observation"):
    outcome = (
        ResolvedOutcome.OPERATED
        if reason_code == "official_observation"
        else ResolvedOutcome.OFFICIAL_CANCELLED
    )
    return JourneyResolution(
        journey_key="jp:2026-08-07:trip-18",
        scheduled_at=NOW,
        route_id="route-18",
        route_label="18",
        operator_id="operator-1",
        operator_name="מפעיל",
        mode="bus",
        outcome=outcome,
        confidence=1,
        actual_delay_seconds=0 if outcome == ResolvedOutcome.OPERATED else None,
        reason_code=reason_code,
        evidence_summary={},
        evidence_references={},
    )


def test_persists_only_bucketed_location_and_hashed_actor(tmp_path) -> None:
    path = tmp_path / "reports.sqlite3"
    store = ReportStore(path, actor_hash_key="server-secret-" * 4)
    report = _submission()

    receipt = store.submit(
        report,
        _decision(report),
        actor_token=ACTOR_A,
        received_at=NOW,
    )

    assert receipt.accepted is True
    assert receipt.proximityBucket == "0-50"
    with sqlite_connection(path) as connection:
        row = connection.execute(
            "SELECT actor_hash, proximity_bucket, horizontal_accuracy_meters FROM reports"
        ).fetchone()
        columns = {item[1] for item in connection.execute("PRAGMA table_info(reports)")}
    assert row == (store.hash_actor_token(ACTOR_A), "0-50", 20)
    assert "latitude" not in columns and "longitude" not in columns
    raw = path.read_bytes()
    assert ACTOR_A.encode() not in raw
    assert b"32.123456" not in raw and b"34.987654" not in raw


def test_one_device_cannot_submit_conflicting_types_for_one_journey(tmp_path) -> None:
    store = ReportStore(tmp_path / "reports.sqlite3", actor_hash_key="server-secret-" * 4)
    first = _submission()
    store.submit(first, _decision(first), actor_token=ACTOR_A, received_at=NOW)
    conflicting = _submission(type=ReportType.DID_NOT_ARRIVE, occurredAt=NOW + timedelta(minutes=6))
    decision = evaluate_report(
        conflicting,
        expected_at=NOW,
        proximity_meters=25,
        now=NOW + timedelta(minutes=6),
    )
    with pytest.raises(DuplicateReportError):
        store.submit(
            conflicting,
            decision,
            actor_token=ACTOR_A,
            received_at=NOW + timedelta(minutes=6),
        )


def test_rejected_report_is_not_persisted(tmp_path) -> None:
    path = tmp_path / "reports.sqlite3"
    store = ReportStore(path, actor_hash_key="server-secret-" * 4)
    report = _submission(horizontalAccuracyMeters=500)
    receipt = store.submit(report, _decision(report), actor_token=ACTOR_A, received_at=NOW)
    with sqlite_connection(path) as connection:
        count = connection.execute("SELECT COUNT(*) FROM reports").fetchone()[0]
        attempts = connection.execute("SELECT COUNT(*) FROM actor_attempts").fetchone()[0]
    assert receipt.accepted is False
    assert count == 0
    assert attempts == 1


def test_confirmation_must_be_independent_unique_and_unexpired(tmp_path) -> None:
    store = ReportStore(tmp_path / "reports.sqlite3", actor_hash_key="server-secret-" * 4)
    report = _submission()
    receipt = store.submit(report, _decision(report), actor_token=ACTOR_A, received_at=NOW)
    confirmation = _confirmation()

    assert store.active_reports_for_actor(
        report.journeyPointId,
        actor_token=ACTOR_A,
        now=NOW,
    ) == ()
    visible = store.active_reports_for_actor(
        report.journeyPointId,
        actor_token=ACTOR_B,
        now=NOW,
    )
    assert len(visible) == 1
    assert visible[0].report_id == receipt.id
    assert visible[0].agreement_status == "awaiting"

    second_time = NOW + timedelta(minutes=1)
    second_report = _submission(
        "jp:2026-08-07:trip-19:1",
        occurredAt=second_time,
        expectedAt=second_time,
    )
    second_receipt = store.submit(
        second_report,
        evaluate_report(
            second_report,
            expected_at=second_time,
            proximity_meters=25,
            now=second_time,
        ),
        actor_token=ACTOR_C,
        received_at=second_time,
    )
    candidates = store.active_report_candidates_for_actor(
        (report.journeyPointId, second_report.journeyPointId, report.journeyPointId),
        actor_token=ACTOR_B,
        now=second_time,
    )
    assert [candidate.report_id for candidate in candidates] == [
        second_receipt.id,
        receipt.id,
    ]
    assert store.active_report_candidates_for_actor(
        (), actor_token=ACTOR_B, now=NOW
    ) == ()
    with pytest.raises(ValueError, match="between 1 and 32"):
        store.active_report_candidates_for_actor(
            (report.journeyPointId,), actor_token=ACTOR_B, now=NOW, limit=0
        )

    with pytest.raises(OwnReportConfirmationError):
        store.confirm(
            receipt.id,
            confirmation,
            actor_token=ACTOR_A,
            proximity_bucket="0-50",
            received_at=NOW,
        )
    accepted = store.confirm(
        receipt.id,
        confirmation,
        actor_token=ACTOR_B,
        proximity_bucket="0-50",
        received_at=NOW,
    )
    assert accepted.independentConfirmations == 1
    assert accepted.reportStrength == "eligible"
    assert store.active_reports_for_actor(
        report.journeyPointId,
        actor_token=ACTOR_B,
        now=NOW,
    ) == ()
    store.confirm(
        receipt.id,
        confirmation,
        actor_token=ACTOR_C,
        proximity_bucket="0-50",
        received_at=NOW,
    )
    evidence = store.evidence_for_journey("jp:2026-08-07:trip-18")
    assert len(evidence) == 1
    assert evidence[0].agreeing_confirmations == 2
    assert evidence[0].independently_corroborated is True
    assert evidence[0].strongly_corroborated is False
    supported = store.active_reports_for_actor(
        report.journeyPointId,
        actor_token=ACTOR_D,
        now=NOW,
    )
    assert supported[0].independent_confirmations == 2
    assert supported[0].agreement_status == "supported"
    summaries = store.active_evidence_for_journey_points(
        (report.journeyPointId, "jp:2026-08-07:trip-missing:1"),
        now=NOW,
    )
    assert summaries[report.journeyPointId][0].report_type == "arrived"
    assert summaries[report.journeyPointId][0].report_count == 1
    assert summaries[report.journeyPointId][0].supporter_count == 3
    assert summaries[report.journeyPointId][0].disagreement_count == 0
    assert summaries[report.journeyPointId][0].agreement_status == "supported"
    assert summaries["jp:2026-08-07:trip-missing:1"] == ()
    assert store.active_evidence_for_journey_points((), now=NOW) == {}
    grouped = store.evidence_for_journeys(
        ("jp:2026-08-07:trip-18", "jp:2026-08-07:trip-missing")
    )
    assert grouped["jp:2026-08-07:trip-18"] == evidence
    assert grouped["jp:2026-08-07:trip-missing"] == ()
    assert store.evidence_for_journeys(()) == {}
    with pytest.raises(DuplicateConfirmationError):
        store.confirm(
            receipt.id,
            confirmation,
            actor_token=ACTOR_B,
            proximity_bucket="0-50",
            received_at=NOW,
        )

    expired = store.submit(
        _submission("jp:2026-08-07:trip-19:1"),
        _decision(_submission("jp:2026-08-07:trip-19:1")),
        actor_token=ACTOR_A,
        received_at=NOW,
    )
    with pytest.raises(ExpiredReportError):
        store.confirm(
            expired.id,
            confirmation,
            actor_token=ACTOR_B,
            proximity_bucket="0-50",
            received_at=NOW + timedelta(minutes=31),
        )
    assert store.active_reports_for_actor(
        "jp:2026-08-07:trip-19:1",
        actor_token=ACTOR_B,
        now=NOW + timedelta(minutes=31),
    ) == ()

    disputed_submission = _submission("jp:2026-08-07:trip-20:1")
    disputed = store.submit(
        disputed_submission,
        _decision(disputed_submission),
        actor_token=ACTOR_A,
        received_at=NOW,
    )
    store.confirm(
        disputed.id,
        _confirmation(agrees=False),
        actor_token=ACTOR_B,
        proximity_bucket="0-50",
        received_at=NOW,
    )
    assert store.active_reports_for_actor(
        disputed_submission.journeyPointId,
        actor_token=ACTOR_C,
        now=NOW,
    )[0].agreement_status == "disputed"
    disputed_summary = store.active_evidence_for_journey_points(
        (disputed_submission.journeyPointId,),
        now=NOW,
    )[disputed_submission.journeyPointId][0]
    assert disputed_summary.supporter_count == 1
    assert disputed_summary.disagreement_count == 1
    assert disputed_summary.agreement_status == "disputed"
    assert store.active_evidence_for_journey_points(
        (disputed_submission.journeyPointId,),
        now=NOW + timedelta(minutes=31),
    )[disputed_submission.journeyPointId] == ()


def test_active_report_candidates_choose_latest_visible_report_per_journey(tmp_path) -> None:
    store = ReportStore(tmp_path / "reports.sqlite3", actor_hash_key="server-secret-" * 4)
    first = _submission("jp:2026-08-07:trip-21:1")
    first_receipt = store.submit(
        first,
        _decision(first),
        actor_token=ACTOR_A,
        received_at=NOW,
    )
    newer_time = NOW + timedelta(minutes=1)
    newer = _submission(
        first.journeyPointId,
        occurredAt=newer_time,
        expectedAt=newer_time,
    )
    newer_receipt = store.submit(
        newer,
        evaluate_report(
            newer,
            expected_at=newer_time,
            proximity_meters=25,
            now=newer_time,
        ),
        actor_token=ACTOR_C,
        received_at=newer_time,
    )
    second_time = NOW + timedelta(minutes=2)
    second = _submission(
        "jp:2026-08-07:trip-22:1",
        occurredAt=second_time,
        expectedAt=second_time,
    )
    second_receipt = store.submit(
        second,
        evaluate_report(
            second,
            expected_at=second_time,
            proximity_meters=25,
            now=second_time,
        ),
        actor_token=ACTOR_D,
        received_at=second_time,
    )

    candidates = store.active_report_candidates_for_actor(
        (first.journeyPointId, second.journeyPointId),
        actor_token=ACTOR_B,
        now=second_time,
    )
    assert [candidate.report_id for candidate in candidates] == [
        second_receipt.id,
        newer_receipt.id,
    ]
    own_newest_filtered = store.active_report_candidates_for_actor(
        (first.journeyPointId,),
        actor_token=ACTOR_C,
        now=second_time,
    )
    assert [candidate.report_id for candidate in own_newest_filtered] == [first_receipt.id]


def test_strong_report_requires_attested_reporter_confirmers_and_verified_history(
    tmp_path,
) -> None:
    path = tmp_path / "reports.sqlite3"
    store = ReportStore(path, actor_hash_key="server-secret-" * 4)
    report = _submission()
    receipt = store.submit(
        report,
        _decision(report),
        actor_token=ACTOR_A,
        received_at=NOW,
        device_attested=True,
    )
    reporter_hash = store.hash_actor_token(ACTOR_A)
    with sqlite_connection(path) as connection:
        connection.executemany(
            """
            INSERT INTO contributor_reputation_events(
              actor_hash, journey_key, verdict, source_reason_code,
              subject_refs_json, resolved_at
            ) VALUES (?, ?, 'correct', 'official_observation', '[]', ?)
            """,
            (
                (reporter_hash, f"jp:history:{index}", NOW.isoformat())
                for index in range(20)
            ),
        )

    first = store.confirm(
        receipt.id,
        _confirmation(),
        actor_token=ACTOR_B,
        proximity_bucket="0-50",
        received_at=NOW,
        device_attested=True,
    )
    second = store.confirm(
        receipt.id,
        _confirmation(),
        actor_token=ACTOR_C,
        proximity_bucket="0-50",
        received_at=NOW,
        device_attested=True,
    )
    assert first.reportStrength == "eligible"
    assert second.reportStrength == "eligible"
    evidence = store.evidence_for_journey("jp:2026-08-07:trip-18")
    assert evidence[0].attested_agreeing_confirmations == 2
    assert evidence[0].trusted_agreeing_confirmations == 0
    assert evidence[0].strongly_corroborated is False

    trusted_confirmers = tuple(
        store.hash_actor_token(actor)
        for actor in (ACTOR_B, ACTOR_C)
    )
    with sqlite_connection(path) as connection:
        connection.executemany(
            """
            INSERT INTO contributor_reputation_events(
              actor_hash, journey_key, verdict, source_reason_code,
              subject_refs_json, resolved_at
            ) VALUES (?, ?, 'correct', 'official_observation', '[]', ?)
            """,
            (
                (actor_hash, f"jp:history:{index}", NOW.isoformat())
                for actor_hash in trusted_confirmers
                for index in range(20)
            ),
        )
    evidence = store.evidence_for_journey("jp:2026-08-07:trip-18")
    assert evidence[0].trusted_agreeing_confirmations == 2
    assert evidence[0].strongly_corroborated is True

    third = store.confirm(
        receipt.id,
        _confirmation(),
        actor_token=ACTOR_D,
        proximity_bucket="0-50",
        received_at=NOW,
        device_attested=True,
    )
    assert third.reportStrength == "strong"

    disputed = store.confirm(
        receipt.id,
        _confirmation(agrees=False),
        actor_token=ACTOR_E,
        proximity_bucket="0-50",
        received_at=NOW,
        device_attested=True,
    )
    assert disputed.reportStrength == "eligible"
    assert store.evidence_for_journey("jp:2026-08-07:trip-18")[0].strongly_corroborated is False

def test_rate_limit_and_validation_fail_closed(tmp_path) -> None:
    store = ReportStore(
        tmp_path / "reports.sqlite3",
        actor_hash_key="server-secret-" * 4,
        maximum_attempts=2,
    )
    for index in range(2):
        report = _submission(f"jp:2026-08-07:trip-{index}:1")
        store.submit(report, _decision(report), actor_token=ACTOR_A, received_at=NOW)
    third = _submission("jp:2026-08-07:trip-3:1")
    with pytest.raises(ReportRateLimitError):
        store.submit(third, _decision(third), actor_token=ACTOR_A, received_at=NOW)
    with pytest.raises(ReportNotFoundError):
        store.target_for_confirmation("missing")
    with pytest.raises(ValueError, match="32"):
        ReportStore(tmp_path / "bad.sqlite3", actor_hash_key="short")
    with pytest.raises(ValueError, match="32 to 256"):
        store.hash_actor_token("short")
    with pytest.raises(ValueError, match="retention"):
        ReportStore(
            tmp_path / "retention.sqlite3",
            actor_hash_key="server-secret-" * 4,
            reputation_retention_days=10,
        )


def test_maintenance_unlinks_old_actors_without_deleting_evidence(tmp_path) -> None:
    path = tmp_path / "maintenance.sqlite3"
    store = ReportStore(
        path,
        actor_hash_key="server-secret-" * 4,
        reputation_retention_days=30,
    )
    report = _submission()
    receipt = store.submit(
        report,
        _decision(report),
        actor_token=ACTOR_A,
        received_at=NOW,
    )
    store.confirm(
        receipt.id,
        _confirmation(),
        actor_token=ACTOR_B,
        proximity_bucket="0-50",
        received_at=NOW,
    )
    store.reconcile_official_reputation((_resolution(),), resolved_at=NOW)
    old = (NOW - timedelta(days=31)).isoformat()
    with sqlite_connection(path) as connection:
        connection.execute("UPDATE reports SET received_at = ?", (old,))
        connection.execute("UPDATE confirmations SET confirmed_at = ?", (old,))
        connection.execute("UPDATE actor_attempts SET attempted_at = ?", (old,))
        connection.execute(
            "UPDATE contributor_reputation_events SET resolved_at = ?",
            (old,),
        )

    result = store.maintain(now=NOW)

    assert result.attempts_removed == 2
    assert result.reputation_events_removed == 2
    assert result.report_actors_unlinked == 1
    assert result.confirmation_actors_unlinked == 1
    assert result.changed_count == 6
    assert store.evidence_for_journey("jp:2026-08-07:trip-18")[0].agreeing_confirmations == 1
    with sqlite_connection(path) as connection:
        report_actor = connection.execute("SELECT actor_hash FROM reports").fetchone()[0]
        confirmation_actor = connection.execute(
            "SELECT actor_hash FROM confirmations"
        ).fetchone()[0]
    assert report_actor == f"retired:report:{receipt.id}"
    assert confirmation_actor.startswith("retired:confirmation:")
    assert store.maintain(now=NOW).changed_count == 0


def test_maintenance_keeps_current_actor_links_and_attempts(tmp_path) -> None:
    path = tmp_path / "current.sqlite3"
    store = ReportStore(
        path,
        actor_hash_key="server-secret-" * 4,
        reputation_retention_days=30,
    )
    report = _submission()
    store.submit(report, _decision(report), actor_token=ACTOR_A, received_at=NOW)

    result = store.maintain(now=NOW)

    assert result.changed_count == 0
    with sqlite_connection(path) as connection:
        actor_hash = connection.execute("SELECT actor_hash FROM reports").fetchone()[0]
        attempts = connection.execute("SELECT COUNT(*) FROM actor_attempts").fetchone()[0]
    assert actor_hash == store.hash_actor_token(ACTOR_A)
    assert attempts == 1


def test_reputation_uses_only_later_official_truth_and_one_event_per_journey(tmp_path) -> None:
    path = tmp_path / "reports.sqlite3"
    store = ReportStore(path, actor_hash_key="server-secret-" * 4)
    report = _submission()
    receipt = store.submit(report, _decision(report), actor_token=ACTOR_A, received_at=NOW)
    store.confirm(
        receipt.id,
        _confirmation(agrees=True),
        actor_token=ACTOR_B,
        proximity_bucket="0-50",
        received_at=NOW,
    )
    store.confirm(
        receipt.id,
        _confirmation(agrees=False),
        actor_token=ACTOR_C,
        proximity_bucket="0-50",
        received_at=NOW,
    )

    pending_reporter = store.contributor_reputation(ACTOR_A, now=NOW)
    pending_agreeing = store.contributor_reputation(ACTOR_B, now=NOW)
    assert pending_reporter.verified_events == 0
    assert pending_reporter.active_contributions == 1
    assert pending_agreeing.active_contributions == 1
    assert store.contributor_reputation(ACTOR_D, now=NOW).active_contributions == 0
    assert store.contributor_reputation(
        ACTOR_A,
        now=NOW + timedelta(hours=1),
    ).active_contributions == 0
    store.reconcile_official_reputation((_resolution(),), resolved_at=NOW + timedelta(hours=1))
    store.reconcile_official_reputation((_resolution(),), resolved_at=NOW + timedelta(hours=2))

    reporter = store.contributor_reputation(ACTOR_A)
    agreeing = store.contributor_reputation(ACTOR_B)
    disagreeing = store.contributor_reputation(ACTOR_C)
    assert (reporter.correct_events, reporter.incorrect_events) == (1, 0)
    assert (agreeing.correct_events, agreeing.incorrect_events) == (1, 0)
    assert (disagreeing.correct_events, disagreeing.incorrect_events) == (0, 1)
    assert reporter.verified_accuracy_percent == 100
    assert reporter.status == "learning"
    assert reporter.history_eligible is False
    with sqlite_connection(path) as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM contributor_reputation_events"
        ).fetchone()[0] == 3

    conflict = _resolution()
    conflict = JourneyResolution(
        **{
            **conflict.__dict__,
            "outcome": ResolvedOutcome.CONFLICTING,
            "reason_code": "official_conflict",
            "confidence": 0,
        }
    )
    store.reconcile_official_reputation((conflict,), resolved_at=NOW + timedelta(hours=3))
    assert store.contributor_reputation(ACTOR_A).verified_events == 0


def test_existing_report_store_backfills_journey_key(tmp_path) -> None:
    path = tmp_path / "legacy.sqlite3"
    store = ReportStore(path, actor_hash_key="server-secret-" * 4)
    report = _submission()
    receipt = store.submit(report, _decision(report), actor_token=ACTOR_A, received_at=NOW)
    with sqlite_connection(path) as connection:
        connection.execute("DROP INDEX reports_journey_key_idx")
        connection.execute("UPDATE reports SET journey_key = NULL")

    migrated = ReportStore(path, actor_hash_key="server-secret-" * 4)
    assert migrated.evidence_for_journey("jp:2026-08-07:trip-18")[0].report_id == receipt.id


def test_issue_evidence_keeps_public_stop_context_and_independent_counts(tmp_path) -> None:
    store = ReportStore(tmp_path / "reports.sqlite3", actor_hash_key="server-secret-" * 4)
    report = _submission(type=ReportType.COMPLETELY_FULL)
    context = JourneyPointContext(
        journey_point_id=report.journeyPointId,
        trip_id="trip-18",
        service_date=NOW.date(),
        stop_sequence=1,
        stop_id="stop-1",
        stop_code="100",
        latitude=32.08,
        longitude=34.78,
        scheduled_at=NOW,
        stop_name="תחנת מרכז",
        route_id="route-18",
        route_label="18",
        operator_id="operator-1",
        operator_name="מפעיל",
        mode="bus",
        direction_id=1,
        headsign="מסוף מערב",
    )
    receipt = store.submit(
        report,
        _decision(report),
        actor_token=ACTOR_A,
        received_at=NOW,
        context=context,
    )
    for actor in (ACTOR_B, ACTOR_C):
        store.confirm(
            receipt.id,
            _confirmation(),
            actor_token=actor,
            proximity_bucket="0-50",
            received_at=NOW,
        )

    evidence = store.issue_evidence(
        NOW - timedelta(minutes=1), NOW + timedelta(minutes=1), route_id="route-18"
    )

    assert len(evidence) == 1
    assert evidence[0].stop_name == "תחנת מרכז"
    assert evidence[0].direction_id == 1
    assert evidence[0].direction_label == "מסוף מערב"
    assert evidence[0].agreeing_confirmations == 2
    assert evidence[0].independently_corroborated is True
    assert store.issue_evidence(
        NOW - timedelta(minutes=1), NOW + timedelta(minutes=1), route_id="missing"
    ) == ()
    assert store.issue_evidence(
        NOW - timedelta(minutes=1),
        NOW + timedelta(minutes=1),
        route_id="route-18",
        direction_id=0,
    ) == ()
    assert len(
        store.issue_evidence(
            NOW - timedelta(minutes=1),
            NOW + timedelta(minutes=1),
            route_id="route-18",
            direction_id=1,
        )
    ) == 1

    duplicate_call = _submission(type=ReportType.ARRIVED)
    store.submit(
        duplicate_call,
        _decision(duplicate_call),
        actor_token=ACTOR_D,
        received_at=NOW,
        context=context,
    )
    second_call = _submission(
        "jp:2026-08-07:trip-19:1",
        type=ReportType.WRONG_PREDICTION,
    )
    second_context = replace(
        context,
        journey_point_id=second_call.journeyPointId,
        trip_id="trip-19",
    )
    store.submit(
        second_call,
        _decision(second_call),
        actor_token=ACTOR_E,
        received_at=NOW,
        context=second_context,
    )
    scope = ("route-18", "stop-1", 1)
    assert store.participating_stop_call_counts(
        NOW - timedelta(minutes=1),
        NOW + timedelta(minutes=1),
        (scope,),
    ) == {scope: 2}
    assert store.participating_stop_call_counts(
        NOW - timedelta(minutes=1), NOW + timedelta(minutes=1), ()
    ) == {}
    with pytest.raises(ValueError, match="GTFS direction"):
        store.participating_stop_call_counts(
            NOW - timedelta(minutes=1),
            NOW + timedelta(minutes=1),
            (("route-18", "stop-1", 2),),
        )
    with pytest.raises(ValueError, match="100 scopes"):
        store.participating_stop_call_counts(
            NOW - timedelta(minutes=1),
            NOW + timedelta(minutes=1),
            tuple((f"route-{value}", "stop-1", 0) for value in range(101)),
        )


def test_previous_report_schema_is_migrated_for_public_stop_context(tmp_path) -> None:
    path = tmp_path / "previous.sqlite3"
    with sqlite_connection(path) as connection:
        connection.execute(
            """
            CREATE TABLE reports(
              id TEXT PRIMARY KEY,
              journey_point_id TEXT NOT NULL,
              journey_key TEXT,
              actor_hash TEXT NOT NULL,
              report_type TEXT NOT NULL,
              occurred_at TEXT NOT NULL,
              received_at TEXT NOT NULL,
              expected_at TEXT NOT NULL,
              horizontal_accuracy_meters REAL NOT NULL,
              proximity_bucket TEXT NOT NULL,
              eligibility_strength TEXT NOT NULL,
              expires_at TEXT NOT NULL,
              device_attested INTEGER NOT NULL DEFAULT 0,
              superseded_at TEXT,
              UNIQUE(journey_point_id, actor_hash)
            )
            """
        )

    ReportStore(path, actor_hash_key="server-secret-" * 4)

    with sqlite_connection(path) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(reports)")}
    assert {
        "stop_id",
        "route_id",
        "mode",
        "stop_latitude",
        "stop_longitude",
        "direction_id",
        "direction_label",
    } <= columns


def test_report_store_discards_nonstandard_gtfs_direction_context(tmp_path) -> None:
    path = tmp_path / "reports.sqlite3"
    store = ReportStore(path, actor_hash_key="server-secret-" * 4)
    report = _submission(type=ReportType.ROUTE_CHANGED)
    context = JourneyPointContext(
        journey_point_id=report.journeyPointId,
        trip_id="trip-18",
        service_date=NOW.date(),
        stop_sequence=1,
        stop_id="stop-1",
        stop_code="100",
        latitude=32.08,
        longitude=34.78,
        scheduled_at=NOW,
        route_id="route-18",
        route_label="18",
        direction_id=7,
        headsign="יעד לא תקני",
    )

    store.submit(
        report,
        _decision(report),
        actor_token=ACTOR_A,
        received_at=NOW,
        context=context,
    )

    with sqlite_connection(path) as connection:
        row = connection.execute(
            "SELECT direction_id, direction_label FROM reports"
        ).fetchone()
    assert tuple(row) == (None, None)
