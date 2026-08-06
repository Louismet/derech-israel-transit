import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from transit_backend.models import (
    ReportConfirmationSubmission,
    ReportSubmission,
    ReportType,
)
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

NOW = datetime.now(UTC)
ACTOR_A = "a" * 64
ACTOR_B = "b" * 64
ACTOR_C = "c" * 64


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
    with sqlite3.connect(path) as connection:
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
    with sqlite3.connect(path) as connection:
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


def test_existing_report_store_backfills_journey_key(tmp_path) -> None:
    path = tmp_path / "legacy.sqlite3"
    store = ReportStore(path, actor_hash_key="server-secret-" * 4)
    report = _submission()
    receipt = store.submit(report, _decision(report), actor_token=ACTOR_A, received_at=NOW)
    with sqlite3.connect(path) as connection:
        connection.execute("DROP INDEX reports_journey_key_idx")
        connection.execute("UPDATE reports SET journey_key = NULL")

    migrated = ReportStore(path, actor_hash_key="server-secret-" * 4)
    assert migrated.evidence_for_journey("jp:2026-08-07:trip-18")[0].report_id == receipt.id
