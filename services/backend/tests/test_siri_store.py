from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.fernet import Fernet

from transit_backend.schedule_index import ScheduledJourneyOccurrence
from transit_backend.siri import SiriSnapshot, SiriStopVisit
from transit_backend.siri_store import SiriAuditStore
from transit_backend.sqlite_runtime import sqlite_connection

NOW = datetime(2026, 8, 7, 9, tzinfo=UTC)


def _visit() -> SiriStopVisit:
    return SiriStopVisit(
        monitoring_ref="100",
        line_ref="18",
        direction_ref="1",
        journey_ref="trip-18",
        vehicle_ref="vehicle-7",
        operator_ref="operator-1",
        destination_name="מרכז העיר",
        recorded_at=NOW,
        aimed_arrival=NOW + timedelta(minutes=5),
        expected_arrival=NOW + timedelta(minutes=7),
        aimed_departure=None,
        expected_departure=None,
        vehicle_at_stop=False,
        latitude=31.78,
        longitude=35.22,
        bearing=90,
    )


def _snapshot(*, payload=b"official xml", payload_hash="a" * 64) -> SiriSnapshot:
    return SiriSnapshot(
        request_message_identifier="derech:test",
        requested_refs=("100",),
        response_timestamp=NOW,
        received_at=NOW,
        visits=(_visit(),),
        payload_hash=payload_hash,
        raw_xml=payload,
    )


def _count(path, table):
    with sqlite_connection(path) as connection:
        return connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_encrypts_raw_payload_and_preserves_repeated_normalized_observations(tmp_path) -> None:
    path = tmp_path / "audit.sqlite3"
    key = Fernet.generate_key().decode()
    store = SiriAuditStore(path, raw_encryption_key=key)
    first = _snapshot()
    second = replace(
        first,
        request_message_identifier="derech:second",
        payload_hash="b" * 64,
        raw_xml=b"second official xml",
    )

    store.save(first, "healthy")
    store.save(first, "healthy")
    store.save(second, "delayed")

    assert _count(path, "snapshots") == 2
    assert _count(path, "visits") == 2
    assert _count(path, "source_checks") == 3
    assert store.decrypt_raw_payload(first.payload_hash) == b"official xml"
    assert store.latest_health()["status"] == "delayed"


def test_raw_payload_expires_but_normalized_history_remains(tmp_path) -> None:
    path = tmp_path / "audit.sqlite3"
    store = SiriAuditStore(path, raw_encryption_key=Fernet.generate_key().decode())
    snapshot = _snapshot()
    store.save(snapshot, "healthy")

    assert store.purge_raw_payloads(now=NOW + timedelta(days=31)) == 1
    assert store.decrypt_raw_payload(snapshot.payload_hash) is None
    assert _count(path, "snapshots") == 1
    assert _count(path, "visits") == 1


def test_failure_codes_are_sanitized_and_no_key_means_no_raw_storage(tmp_path) -> None:
    path = tmp_path / "audit.sqlite3"
    store = SiriAuditStore(path)
    snapshot = _snapshot()
    store.save(snapshot, "healthy")
    store.record_failure("HTTP 503: https://secret", NOW)

    assert store.decrypt_raw_payload(snapshot.payload_hash) is None
    assert store.latest_health() == {
        "checkedAt": NOW.isoformat(),
        "status": "outage",
        "errorCode": "HTTP_503__https___secret",
    }


def test_store_validates_retention_key_and_success_health(tmp_path) -> None:
    with pytest.raises(ValueError, match="retention"):
        SiriAuditStore(tmp_path / "bad.sqlite3", raw_retention_days=366)
    with pytest.raises(ValueError):
        SiriAuditStore(tmp_path / "bad-key.sqlite3", raw_encryption_key="not-a-key")

    store = SiriAuditStore(tmp_path / "audit.sqlite3")
    with pytest.raises(ValueError, match="healthy or delayed"):
        store.save(_snapshot(), "outage")


def test_naive_audit_times_are_treated_as_utc(tmp_path) -> None:
    store = SiriAuditStore(tmp_path / "audit.sqlite3")
    naive = NOW.replace(tzinfo=None)
    store.record_failure("timeout", naive)
    assert store.latest_health()["checkedAt"].endswith("+00:00")


def test_builds_targeted_official_evidence_from_visits_and_stop_health(tmp_path) -> None:
    store = SiriAuditStore(tmp_path / "audit.sqlite3")
    visit = replace(
        _visit(),
        vehicle_at_stop=True,
        aimed_arrival=NOW - timedelta(minutes=2),
        expected_arrival=NOW,
    )
    snapshot = replace(_snapshot(), visits=(visit,))
    store.save(snapshot, "healthy")
    store.record_failure("timeout", NOW + timedelta(minutes=1), ("100",))
    store.record_failure("timeout", NOW + timedelta(minutes=1), ("different-stop",))

    evidence = store.evidence_for_journey("trip-18", "100", NOW)

    assert evidence.observation_count == 1
    assert evidence.healthy_checks == 1
    assert evidence.total_checks == 2
    assert evidence.actual_delay_seconds == (120,)

    occurrence = ScheduledJourneyOccurrence(
        journey_key="jp:2026-08-07:trip-18",
        trip_id="trip-18",
        service_date=NOW.date(),
        route_id="route-18",
        route_label="18",
        operator_id="operator-1",
        operator_name="operator",
        mode="bus",
        direction_id=0,
        headsign=None,
        first_stop_id="stop-100",
        first_monitoring_ref="100",
        scheduled_at=NOW,
    )
    missing = replace(
        occurrence,
        journey_key="jp:2026-08-07:trip-missing",
        trip_id="trip-missing",
        first_monitoring_ref="different-stop",
    )
    grouped = store.evidence_for_occurrences((occurrence, missing))
    assert grouped[occurrence.journey_key] == evidence
    assert grouped[missing.journey_key].observation_count == 0
    assert grouped[missing.journey_key].total_checks == 1
    assert store.evidence_for_occurrences(()) == {}


def test_existing_health_store_is_migrated_to_targeted_refs(tmp_path) -> None:
    path = tmp_path / "legacy.sqlite3"
    with sqlite_connection(path) as connection:
        connection.execute(
            """
            CREATE TABLE source_checks(
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              checked_at TEXT NOT NULL,
              status TEXT NOT NULL,
              error_code TEXT
            )
            """
        )
    SiriAuditStore(path)
    with sqlite_connection(path) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(source_checks)")}
    assert "requested_refs" in columns
