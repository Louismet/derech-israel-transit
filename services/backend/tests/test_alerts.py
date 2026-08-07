import asyncio
import json
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from cryptography.fernet import Fernet

from transit_backend.alert_store import AlertLimitError, AlertStore, AlertStoreError
from transit_backend.models import JourneyAlertSubmission
from transit_backend.prediction_activation import OperationRiskAdvisory
from transit_backend.push_worker import (
    EXPO_PUSH_URL,
    EXPO_RECEIPTS_URL,
    ExpoPushClient,
    deliver_due_alerts,
    reconcile_due_push_receipts,
    resolve_current_statuses,
)
from transit_backend.schedule_index import JourneyPointContext
from transit_backend.siri import SiriLiveResult, SiriStopVisit
from transit_backend.sqlite_runtime import sqlite_connection

NOW = datetime(2026, 8, 7, 8, tzinfo=UTC)
TOKEN = "ExpoPushToken[example-device-token-123456]"
ACTOR = "a" * 64


def _context(*, journey="jp:2026-08-07:trip-18:1", minutes=30):
    return JourneyPointContext(
        journey_point_id=journey,
        trip_id="trip-18",
        service_date=date(2026, 8, 7),
        stop_sequence=1,
        stop_id="stop-1",
        stop_code="100",
        latitude=32.08,
        longitude=34.78,
        scheduled_at=NOW + timedelta(minutes=minutes),
        stop_name="תחנת מרכז",
        route_id="route-18",
        route_label="18",
        operator_id="operator-1",
        operator_name="מפעיל",
        mode="bus",
        headsign="מרכז העיר",
    )


def _submission(journey="jp:2026-08-07:trip-18:1", lead=5):
    return JourneyAlertSubmission(
        journeyPointId=journey,
        pushToken=TOKEN,
        leadMinutes=lead,
    )


def _store(path, *, maximum=20, retention=7):
    return AlertStore(
        path,
        actor_hash_key="alert-actor-secret-" * 3,
        push_token_encryption_key=Fernet.generate_key().decode(),
        maximum_active_alerts=maximum,
        record_retention_days=retention,
    )


def test_alert_store_encrypts_token_updates_idempotently_and_delivers_once(tmp_path) -> None:
    path = tmp_path / "alerts.sqlite3"
    store = _store(path)
    receipt = store.subscribe(
        _submission(), _context(), actor_token=ACTOR, received_at=NOW
    )

    assert receipt.scheduledFor == NOW + timedelta(minutes=25)
    assert TOKEN.encode() not in path.read_bytes()
    assert ACTOR.encode() not in path.read_bytes()
    assert store.due(now=NOW + timedelta(minutes=24)) == ()
    due = store.due(now=NOW + timedelta(minutes=25))
    assert due[0].push_token == TOKEN
    assert due[0].headsign == "מרכז העיר"

    updated = store.subscribe(
        _submission(lead=10), _context(), actor_token=ACTOR, received_at=NOW
    )
    assert updated.id == receipt.id
    assert updated.scheduledFor == NOW + timedelta(minutes=20)

    store.mark_sent(receipt.id, sent_at=NOW + timedelta(minutes=20))
    assert store.due(now=NOW + timedelta(minutes=25)) == ()


def test_alert_store_limits_and_validates_future_targets(tmp_path) -> None:
    store = _store(tmp_path / "alerts.sqlite3", maximum=1)
    store.subscribe(_submission(), _context(), actor_token=ACTOR, received_at=NOW)
    second_journey = "jp:2026-08-07:trip-19:1"
    with pytest.raises(AlertLimitError):
        store.subscribe(
            _submission(second_journey),
            _context(journey=second_journey),
            actor_token=ACTOR,
            received_at=NOW,
        )
    with pytest.raises(AlertStoreError, match="future"):
        store.subscribe(
            _submission("jp:past:1"),
            _context(journey="jp:past:1", minutes=-1),
            actor_token="b" * 64,
            received_at=NOW,
        )
    with pytest.raises(AlertStoreError, match="seven days"):
        store.subscribe(
            _submission("jp:far:1"),
            _context(journey="jp:far:1", minutes=8 * 24 * 60),
            actor_token="b" * 64,
            received_at=NOW,
        )
    with pytest.raises(ValueError, match="32 to 256"):
        store.subscribe(_submission(), _context(), actor_token="short", received_at=NOW)
    with pytest.raises(ValueError, match="32"):
        AlertStore(
            tmp_path / "bad.sqlite3",
            actor_hash_key="short",
            push_token_encryption_key=Fernet.generate_key().decode(),
        )


def test_push_worker_marks_expo_ticket_results_without_logging_tokens(tmp_path) -> None:
    path = tmp_path / "alerts.sqlite3"
    store = _store(path)
    first = store.subscribe(
        _submission(), _context(), actor_token=ACTOR, received_at=NOW
    )
    second_journey = "jp:2026-08-07:trip-19:1"
    second = store.subscribe(
        _submission(second_journey),
        _context(journey=second_journey, minutes=31),
        actor_token="b" * 64,
        received_at=NOW,
    )
    third_journey = "jp:2026-08-07:trip-20:1"
    third = store.subscribe(
        _submission(third_journey),
        _context(journey=third_journey, minutes=60),
        actor_token="c" * 64,
        received_at=NOW,
    )
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "data": [
                    {"status": "ok", "id": "ticket-1"},
                    {
                        "status": "error",
                        "message": "rejected",
                        "details": {"error": "DeviceNotRegistered"},
                    },
                ]
            },
        )

    client = ExpoPushClient(
        access_token="expo-access-secret",
        transport=httpx.MockTransport(handler),
    )
    deliveries = deliver_due_alerts(
        store, client, now=NOW + timedelta(minutes=26)
    )

    assert [item.accepted for item in deliveries] == [True, False]
    assert requests[0].headers["authorization"] == "Bearer expo-access-secret"
    payload = json.loads(requests[0].content)
    assert payload[0]["to"] == TOKEN
    assert payload[0]["channelId"] == "journey-alerts"
    assert payload[0]["data"] == {
        "kind": "journey_point",
        "journeyPointId": "jp:2026-08-07:trip-18:1",
        "url": (
            "derech:///(tabs)/(report)?"
            "journeyPointId=jp%3A2026-08-07%3Atrip-18%3A1"
        ),
    }
    with sqlite_connection(path) as connection:
        statuses = dict(connection.execute("SELECT id, status FROM journey_alerts"))
        failure = connection.execute(
            "SELECT failure_code FROM journey_alerts WHERE id = ?", (second.id,)
        ).fetchone()[0]
    assert statuses[first.id] == "sent"
    assert statuses[second.id] == "failed"
    assert statuses[third.id] == "failed"
    assert failure == "DeviceNotRegistered"
    assert deliver_due_alerts(store, client, now=NOW + timedelta(minutes=26)) == ()


def test_push_client_rejects_malformed_ticket_batches(tmp_path) -> None:
    context = _context()
    store = _store(tmp_path / "alerts.sqlite3")
    store.subscribe(_submission(), context, actor_token=ACTOR, received_at=NOW)
    alert = store.due(now=NOW + timedelta(minutes=25))[0]
    client = ExpoPushClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={"data": []})
        )
    )
    with pytest.raises(RuntimeError, match="invalid"):
        client.send((alert,))
    assert client.send(()) == ()


def test_push_worker_adds_a_separate_risk_warning_and_suppresses_it_for_live_status(
    tmp_path,
) -> None:
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={"data": [{"status": "ok", "id": "ticket"}]})

    class Predictions:
        def advisory_for_journey_point(
            self,
            journey_point_id,
            *,
            now,
            channel,
            current_status,
        ):
            assert journey_point_id == "jp:2026-08-07:trip-18:1"
            assert now == NOW + timedelta(minutes=25)
            assert channel == "push"
            if current_status == "live":
                return None
            return OperationRiskAdvisory(
                status="higher_risk",
                risk_level="elevated",
                message="זו אינה הודעת ביטול.",
                source_label="מודל היסטורי מבוקר",
                model_version="1.0.0",
                source_cutoff_at=NOW,
                exact_evidence_count=20,
                route_evidence_count=300,
            )

    first_store = _store(tmp_path / "risk.sqlite3")
    first_store.subscribe(_submission(), _context(), actor_token=ACTOR, received_at=NOW)
    client = ExpoPushClient(transport=httpx.MockTransport(handler))
    deliver_due_alerts(
        first_store,
        client,
        now=NOW + timedelta(minutes=25),
        prediction_store=Predictions(),
    )

    warning = requests[0][0]
    assert warning["data"]["riskStatus"] == "higher_risk"
    assert "אינה הודעת ביטול" in warning["body"]
    assert "כדאי לבדוק" in warning["title"]

    second_store = _store(tmp_path / "live.sqlite3")
    second_store.subscribe(_submission(), _context(), actor_token=ACTOR, received_at=NOW)
    deliver_due_alerts(
        second_store,
        client,
        now=NOW + timedelta(minutes=25),
        prediction_store=Predictions(),
        current_statuses={"jp:2026-08-07:trip-18:1": "live"},
    )
    live_payload = requests[1][0]
    assert "riskStatus" not in live_payload["data"]
    assert live_payload["title"] == "דרך · קו 18 מתקרב"


def test_push_worker_resolves_a_fresh_siri_vehicle_before_prediction_warning(tmp_path) -> None:
    store = _store(tmp_path / "live-check.sqlite3")
    store.subscribe(_submission(), _context(), actor_token=ACTOR, received_at=NOW)
    alert = store.due(now=NOW + timedelta(minutes=25))[0]
    checked_at = NOW + timedelta(minutes=25)

    class Schedule:
        def journey_point_context(self, journey_point_id):
            assert journey_point_id == alert.journey_point_id
            return _context()

        def monitoring_refs(self, point_ids):
            assert tuple(point_ids) == ("gtfs-stop-stop-1",)
            return {"gtfs-stop-stop-1": "100"}

    class Siri:
        async def get(self, monitoring_refs):
            assert tuple(monitoring_refs) == ("100",)
            visit = SiriStopVisit(
                monitoring_ref="100",
                line_ref="18",
                direction_ref=None,
                journey_ref="trip-18",
                vehicle_ref="vehicle-18",
                operator_ref="operator-1",
                destination_name="מרכז העיר",
                recorded_at=checked_at - timedelta(seconds=10),
                aimed_arrival=NOW + timedelta(minutes=30),
                expected_arrival=NOW + timedelta(minutes=31),
                aimed_departure=None,
                expected_departure=None,
                vehicle_at_stop=False,
                latitude=32.08,
                longitude=34.78,
                bearing=0,
            )
            return SiriLiveResult(
                health="healthy",
                visits=(visit,),
                response_timestamp=checked_at,
                payload_hash="snapshot",
                cached=False,
            )

    statuses = asyncio.run(
        resolve_current_statuses((alert,), Schedule(), Siri(), now=checked_at)
    )

    assert statuses == {alert.journey_point_id: "live"}


def test_push_live_check_and_prediction_failure_fall_back_to_the_normal_reminder(
    tmp_path,
) -> None:
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={"data": [{"status": "ok", "id": "ticket"}]})

    store = _store(tmp_path / "fallback.sqlite3")
    store.subscribe(_submission(), _context(), actor_token=ACTOR, received_at=NOW)
    alert = store.due(now=NOW + timedelta(minutes=25))[0]

    class NoContext:
        def journey_point_context(self, journey_point_id):
            return None

    class NoRefs:
        def journey_point_context(self, journey_point_id):
            return _context()

        def monitoring_refs(self, point_ids):
            return {}

    class UnusedSiri:
        async def get(self, monitoring_refs):
            raise AssertionError("SIRI must not be called without a validated stop reference")

    assert asyncio.run(
        resolve_current_statuses((alert,), NoContext(), UnusedSiri(), now=NOW)
    ) == {}
    assert asyncio.run(
        resolve_current_statuses((alert,), NoRefs(), UnusedSiri(), now=NOW)
    ) == {}

    class BrokenPredictions:
        def advisory_for_journey_point(self, *args, **kwargs):
            raise RuntimeError("model unavailable")

    deliver_due_alerts(
        store,
        ExpoPushClient(transport=httpx.MockTransport(handler)),
        now=NOW + timedelta(minutes=25),
        prediction_store=BrokenPredictions(),
        alerts=(alert,),
    )

    assert "riskStatus" not in requests[0][0]["data"]
    assert requests[0][0]["title"] == "דרך · קו 18 מתקרב"


def test_push_receipt_is_checked_after_fifteen_minutes_and_audited(tmp_path) -> None:
    path = tmp_path / "receipts.sqlite3"
    store = _store(path)
    store.subscribe(_submission(), _context(), actor_token=ACTOR, received_at=NOW)
    requested_receipts = []

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == EXPO_PUSH_URL:
            return httpx.Response(
                200,
                json={"data": [{"status": "ok", "id": "receipt-ticket-1"}]},
            )
        assert str(request.url) == EXPO_RECEIPTS_URL
        requested_receipts.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={"data": {"receipt-ticket-1": {"status": "ok"}}},
        )

    client = ExpoPushClient(transport=httpx.MockTransport(handler))
    accepted_at = NOW + timedelta(minutes=25)
    delivery = deliver_due_alerts(store, client, now=accepted_at)[0]

    assert delivery.ticket_id == "receipt-ticket-1"
    assert reconcile_due_push_receipts(
        store, client, now=accepted_at + timedelta(minutes=14)
    ).requested == 0
    run = reconcile_due_push_receipts(
        store, client, now=accepted_at + timedelta(minutes=15)
    )

    assert run.provider_accepted == 1
    assert requested_receipts == [{"ids": ["receipt-ticket-1"]}]
    with sqlite_connection(path) as connection:
        row = connection.execute(
            "SELECT status, attempt_count, error_code FROM push_delivery_receipts"
        ).fetchone()
        token_bytes = connection.execute(
            "SELECT length(push_token_ciphertext) FROM journey_alerts"
        ).fetchone()[0]
    assert row == ("provider_accepted", 1, None)
    assert token_bytes == 0


def test_device_not_registered_invalidates_other_pending_alerts_for_that_token(
    tmp_path,
) -> None:
    path = tmp_path / "unregistered.sqlite3"
    store = _store(path)
    first = store.subscribe(_submission(), _context(), actor_token=ACTOR, received_at=NOW)
    second_journey = "jp:2026-08-07:trip-19:1"
    second = store.subscribe(
        _submission(second_journey, lead=5),
        _context(journey=second_journey, minutes=60),
        actor_token=ACTOR,
        received_at=NOW,
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == EXPO_PUSH_URL:
            return httpx.Response(
                200,
                json={"data": [{"status": "ok", "id": "unregistered-ticket"}]},
            )
        return httpx.Response(
            200,
            json={
                "data": {
                    "unregistered-ticket": {
                        "status": "error",
                        "message": "provider rejected the token",
                        "details": {"error": "DeviceNotRegistered"},
                    }
                }
            },
        )

    client = ExpoPushClient(transport=httpx.MockTransport(handler))
    accepted_at = NOW + timedelta(minutes=25)
    deliver_due_alerts(store, client, now=accepted_at)
    run = reconcile_due_push_receipts(
        store, client, now=accepted_at + timedelta(minutes=15)
    )

    assert run.provider_rejected == 1
    assert run.invalidated_alerts == 1
    with sqlite_connection(path) as connection:
        statuses = dict(connection.execute("SELECT id, status FROM journey_alerts"))
        code = connection.execute(
            "SELECT error_code FROM push_delivery_receipts"
        ).fetchone()[0]
    assert statuses[first.id] == "sent"
    assert statuses[second.id] == "failed"
    assert code == "DeviceNotRegistered"


def test_missing_and_failed_receipt_checks_retry_without_duplicate_delivery(tmp_path) -> None:
    path = tmp_path / "receipt-retry.sqlite3"
    store = _store(path)
    store.subscribe(_submission(), _context(), actor_token=ACTOR, received_at=NOW)
    receipt_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal receipt_calls
        if str(request.url) == EXPO_PUSH_URL:
            return httpx.Response(
                200,
                json={"data": [{"status": "ok", "id": "retry-ticket"}]},
            )
        receipt_calls += 1
        if receipt_calls == 1:
            return httpx.Response(503, json={"errors": [{"code": "UNAVAILABLE"}]})
        return httpx.Response(200, json={"data": {}})

    client = ExpoPushClient(transport=httpx.MockTransport(handler))
    accepted_at = NOW + timedelta(minutes=25)
    deliver_due_alerts(store, client, now=accepted_at)
    first_check = accepted_at + timedelta(minutes=15)

    with pytest.raises(httpx.HTTPStatusError):
        reconcile_due_push_receipts(store, client, now=first_check)
    assert reconcile_due_push_receipts(
        store, client, now=first_check + timedelta(minutes=4)
    ).requested == 0
    deferred = reconcile_due_push_receipts(
        store, client, now=first_check + timedelta(minutes=5)
    )
    assert deferred.deferred == 1

    missing = reconcile_due_push_receipts(
        store, client, now=accepted_at + timedelta(hours=23)
    )
    assert missing.missing == 1
    assert store.due(now=accepted_at + timedelta(minutes=30)) == ()
    with sqlite_connection(path) as connection:
        status, attempts, error = connection.execute(
            "SELECT status, attempt_count, error_code FROM push_delivery_receipts"
        ).fetchone()
    assert (status, attempts, error) == (
        "missing",
        3,
        "ReceiptMissingAfter23Hours",
    )


def test_alert_retention_removes_encrypted_token_before_receipt_audit(tmp_path) -> None:
    path = tmp_path / "retention.sqlite3"
    store = _store(path, retention=7)
    store.subscribe(_submission(), _context(), actor_token=ACTOR, received_at=NOW)
    client = ExpoPushClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={"data": [{"status": "ok", "id": "retention-ticket"}]},
            )
        )
    )
    accepted_at = NOW + timedelta(minutes=25)
    deliver_due_alerts(store, client, now=accepted_at)
    store.resolve_push_receipt(
        "retention-ticket",
        status="provider_accepted",
        checked_at=accepted_at + timedelta(minutes=15),
    )

    assert store.purge_expired(now=NOW + timedelta(days=8)) == (1, 0)
    with sqlite_connection(path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM journey_alerts").fetchone()[0] == 0
        assert (
            connection.execute("SELECT COUNT(*) FROM push_delivery_receipts").fetchone()[0]
            == 1
        )
    assert store.purge_expired(now=NOW + timedelta(days=31)) == (0, 1)
    with pytest.raises(ValueError, match="retention"):
        _store(tmp_path / "bad-retention.sqlite3", retention=31)


def test_existing_alert_database_is_migrated_for_receipts_and_token_hashes(tmp_path) -> None:
    path = tmp_path / "legacy-alerts.sqlite3"
    with sqlite_connection(path) as connection:
        connection.executescript(
            """
            CREATE TABLE journey_alerts(
              id TEXT PRIMARY KEY,
              actor_hash TEXT NOT NULL,
              journey_point_id TEXT NOT NULL,
              route_label TEXT NOT NULL,
              stop_name TEXT NOT NULL,
              headsign TEXT,
              scheduled_at TEXT NOT NULL,
              send_at TEXT NOT NULL,
              lead_minutes INTEGER NOT NULL,
              push_token_ciphertext BLOB NOT NULL,
              status TEXT NOT NULL CHECK(status IN ('pending', 'sent', 'failed')),
              failure_code TEXT,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              UNIQUE(actor_hash, journey_point_id)
            );
            """
        )

    _store(path)

    with sqlite_connection(path) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(journey_alerts)")}
        receipt_table = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' "
            "AND name = 'push_delivery_receipts'"
        ).fetchone()
    assert "push_token_hash" in columns
    assert "delivery_attempt_count" in columns
    assert "next_attempt_at" in columns
    assert receipt_table == (1,)


def test_receipt_client_rejects_oversized_and_malformed_batches() -> None:
    client = ExpoPushClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={"data": []})
        )
    )
    assert client.get_receipts(()) == {}
    with pytest.raises(ValueError, match="1000"):
        client.get_receipts(tuple(str(index) for index in range(1001)))
    with pytest.raises(TypeError, match="invalid push receipt batch"):
        client.get_receipts(("ticket",))

    invalid_receipt = ExpoPushClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={"data": {"ticket": {"status": "unknown"}}},
            )
        )
    )
    with pytest.raises(TypeError, match="invalid push receipt"):
        invalid_receipt.get_receipts(("ticket",))


def test_receipt_store_rejects_invalid_state_transitions(tmp_path) -> None:
    store = _store(tmp_path / "receipt-guards.sqlite3")
    receipt = store.subscribe(
        _submission(),
        _context(),
        actor_token=ACTOR,
        received_at=NOW,
    )
    with pytest.raises(ValueError, match="ticket identifier"):
        store.record_push_accepted(receipt.id, "", accepted_at=NOW)
    with pytest.raises(ValueError, match="1000 tickets"):
        store.due_push_receipts(now=NOW, limit=0)
    with pytest.raises(ValueError, match="Unknown Expo receipt"):
        store.resolve_push_receipt("unknown", status="invalid", checked_at=NOW)
    assert (
        store.resolve_push_receipt(
            "unknown",
            status="provider_accepted",
            checked_at=NOW,
        )
        == 0
    )
    with pytest.raises(ValueError, match="must be in the future"):
        store.defer_push_receipt(
            "unknown",
            checked_at=NOW,
            next_check_at=NOW,
        )

    store.mark_sent(receipt.id, sent_at=NOW + timedelta(minutes=1))
    with pytest.raises(AlertStoreError, match="no longer pending"):
        store.record_push_accepted(
            receipt.id,
            "late-ticket",
            accepted_at=NOW + timedelta(minutes=2),
        )

    context = _context(journey="jp:2026-08-07:trip-20:1")
    alert_store = _store(tmp_path / "invalid-ticket.sqlite3")
    alert_store.subscribe(
        _submission(context.journey_point_id),
        context,
        actor_token=ACTOR,
        received_at=NOW,
    )
    alert = alert_store.due(now=NOW + timedelta(minutes=25))[0]
    invalid_ticket_client = ExpoPushClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={"data": ["not-an-object"]})
        )
    )
    with pytest.raises(RuntimeError, match="invalid push ticket"):
        invalid_ticket_client.send((alert,))


def test_temporary_push_failure_uses_exponential_retry_then_delivers(tmp_path) -> None:
    path = tmp_path / "delivery-retry.sqlite3"
    store = _store(path)
    store.subscribe(_submission(), _context(), actor_token=ACTOR, received_at=NOW)
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(503, json={"errors": [{"code": "UNAVAILABLE"}]})
        return httpx.Response(
            200,
            json={"data": [{"status": "ok", "id": "recovered-ticket"}]},
        )

    client = ExpoPushClient(transport=httpx.MockTransport(handler))
    first_attempt = NOW + timedelta(minutes=25)
    with pytest.raises(httpx.HTTPStatusError):
        deliver_due_alerts(store, client, now=first_attempt)

    assert store.due(now=first_attempt + timedelta(seconds=29)) == ()
    retry = store.due(now=first_attempt + timedelta(seconds=30))
    assert retry[0].delivery_attempt_count == 1
    delivered = deliver_due_alerts(
        store,
        client,
        now=first_attempt + timedelta(seconds=30),
        alerts=retry,
    )

    assert delivered[0].ticket_id == "recovered-ticket"
    with sqlite_connection(path) as connection:
        status, attempts, error, token_length = connection.execute(
            """
            SELECT status, delivery_attempt_count, failure_code,
                   length(push_token_ciphertext)
            FROM journey_alerts
            """
        ).fetchone()
    assert (status, attempts, error, token_length) == ("sent", 1, None, 0)


def test_permanent_push_failure_and_expired_window_erase_tokens(tmp_path) -> None:
    rejected_path = tmp_path / "delivery-rejected.sqlite3"
    rejected = _store(rejected_path)
    rejected.subscribe(_submission(), _context(), actor_token=ACTOR, received_at=NOW)
    client = ExpoPushClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(400, json={"errors": [{"code": "BAD_REQUEST"}]})
        )
    )
    with pytest.raises(httpx.HTTPStatusError):
        deliver_due_alerts(rejected, client, now=NOW + timedelta(minutes=25))
    with sqlite_connection(rejected_path) as connection:
        rejected_row = connection.execute(
            "SELECT status, failure_code, length(push_token_ciphertext) FROM journey_alerts"
        ).fetchone()
    assert rejected_row == ("failed", "PushHttp400", 0)

    expired_path = tmp_path / "delivery-expired.sqlite3"
    expired = _store(expired_path)
    expired.subscribe(_submission(), _context(), actor_token=ACTOR, received_at=NOW)
    assert expired.expire_delivery_windows(now=NOW + timedelta(minutes=59)) == 0
    assert expired.expire_delivery_windows(now=NOW + timedelta(minutes=60)) == 1
    with sqlite_connection(expired_path) as connection:
        expired_row = connection.execute(
            "SELECT status, failure_code, length(push_token_ciphertext) FROM journey_alerts"
        ).fetchone()
    assert expired_row == ("failed", "DeliveryWindowExpired", 0)


def test_push_token_model_validation() -> None:
    with pytest.raises(ValueError, match="Expo push token"):
        JourneyAlertSubmission(
            journeyPointId="jp:2026-08-07:trip-18:1",
            pushToken="not-a-token-value-long-enough",
            leadMinutes=5,
        )
