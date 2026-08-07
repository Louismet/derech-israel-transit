import asyncio
import json
import sqlite3
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from cryptography.fernet import Fernet

from transit_backend.alert_store import AlertLimitError, AlertStore, AlertStoreError
from transit_backend.models import JourneyAlertSubmission
from transit_backend.prediction_activation import OperationRiskAdvisory
from transit_backend.push_worker import (
    ExpoPushClient,
    deliver_due_alerts,
    resolve_current_statuses,
)
from transit_backend.schedule_index import JourneyPointContext
from transit_backend.siri import SiriLiveResult, SiriStopVisit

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


def _store(path, *, maximum=20):
    return AlertStore(
        path,
        actor_hash_key="alert-actor-secret-" * 3,
        push_token_encryption_key=Fernet.generate_key().decode(),
        maximum_active_alerts=maximum,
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
    assert payload[0]["data"] == {
        "journeyPointId": "jp:2026-08-07:trip-18:1",
        "url": "derech:///",
    }
    with sqlite3.connect(path) as connection:
        statuses = dict(connection.execute("SELECT id, status FROM journey_alerts"))
        failure = connection.execute(
            "SELECT failure_code FROM journey_alerts WHERE id = ?", (second.id,)
        ).fetchone()[0]
    assert statuses[first.id] == "sent"
    assert statuses[second.id] == "failed"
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


def test_push_token_model_validation() -> None:
    with pytest.raises(ValueError, match="Expo push token"):
        JourneyAlertSubmission(
            journeyPointId="jp:2026-08-07:trip-18:1",
            pushToken="not-a-token-value-long-enough",
            leadMinutes=5,
        )
