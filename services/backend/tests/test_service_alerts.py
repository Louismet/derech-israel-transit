import asyncio
import hashlib
import sqlite3
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from google.transit import gtfs_realtime_pb2

import transit_backend.service_alert_worker as worker_module
from transit_backend.config import Settings
from transit_backend.service_alert_store import ServiceAlertStore, ServiceAlertStoreError
from transit_backend.service_alert_worker import build_gateway
from transit_backend.service_alerts import (
    MAX_PAYLOAD_BYTES,
    ServiceAlertProtocolError,
    ServiceAlertResult,
    ServiceAlertsClient,
    ServiceAlertsGateway,
    parse_service_alerts,
)

NOW = datetime(2026, 8, 7, 9, tzinfo=UTC)


def _feed(*, alert_id: str = "alert-1", timestamp: datetime = NOW):
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.header.gtfs_realtime_version = "2.0"
    feed.header.incrementality = gtfs_realtime_pb2.FeedHeader.FULL_DATASET
    feed.header.timestamp = int(timestamp.timestamp())
    entity = feed.entity.add(id=alert_id)
    alert = entity.alert
    period = alert.active_period.add()
    period.start = int((NOW - timedelta(hours=1)).timestamp())
    period.end = int((NOW + timedelta(hours=2)).timestamp())
    selector = alert.informed_entity.add(route_id="route-18", stop_id="stop-100")
    selector.trip.trip_id = "official-trip-7001"
    selector.trip.route_id = "route-18"
    selector.trip.schedule_relationship = gtfs_realtime_pb2.TripDescriptor.CANCELED
    alert.cause = gtfs_realtime_pb2.Alert.CONSTRUCTION
    alert.effect = gtfs_realtime_pb2.Alert.DETOUR
    alert.header_text.translation.add(text="שינוי במסלול קו 18", language="he")
    alert.header_text.translation.add(text="Route 18 change", language="en")
    alert.description_text.translation.add(
        text="עקב עבודות, תחנה 100 מבוטלת זמנית.",
        language="he",
    )
    alert.description_text.translation.add(
        text="route_id=route-18,add_stop_id=stop-101,after_stop_id=stop-100;",
        language="oar",
    )
    alert.url.translation.add(text="https://bus.gov.il/", language="he")
    return feed


def _payload(**kwargs) -> bytes:
    return _feed(**kwargs).SerializeToString()


def test_parses_ministry_full_dataset_and_trip_id_to_date_reference() -> None:
    payload = _payload()

    snapshot = parse_service_alerts(payload, received_at=NOW + timedelta(seconds=5))

    assert snapshot.payload_hash == hashlib.sha256(payload).hexdigest()
    assert snapshot.feed_timestamp == NOW
    assert snapshot.received_at == NOW + timedelta(seconds=5)
    assert len(snapshot.alerts) == 1
    alert = snapshot.alerts[0]
    assert alert.alert_id == "alert-1"
    assert alert.cause == "CONSTRUCTION"
    assert alert.effect == "DETOUR"
    assert alert.header_he == "שינוי במסלול קו 18"
    assert alert.description_he == "עקב עבודות, תחנה 100 מבוטלת זמנית."
    assert alert.url_he == "https://bus.gov.il/"
    assert alert.extension_commands == (
        "route_id=route-18,add_stop_id=stop-101,after_stop_id=stop-100",
    )
    selector = alert.selectors[0]
    assert selector.route_id == "route-18"
    assert selector.stop_id == "stop-100"
    assert selector.trip_id == "official-trip-7001"
    assert selector.trip_route_id == "route-18"
    assert selector.trip_relationship == "CANCELED"
    assert selector.trip_start_time is None


def test_parses_added_trip_and_global_agency_message() -> None:
    feed = _feed()
    alert = feed.entity[0].alert
    alert.ClearField("informed_entity")
    alert.informed_entity.add(agency_id="1")
    added = alert.informed_entity.add()
    added.trip.trip_id = "0"
    added.trip.route_id = "route-18"
    added.trip.start_time = "23:10:00"
    added.trip.schedule_relationship = gtfs_realtime_pb2.TripDescriptor.ADDED

    snapshot = parse_service_alerts(feed.SerializeToString(), received_at=NOW)

    assert snapshot.alerts[0].selectors[0].agency_id == "1"
    assert snapshot.alerts[0].selectors[1].trip_relationship == "ADDED"
    assert snapshot.alerts[0].selectors[1].trip_start_time == "23:10:00"


@pytest.mark.parametrize(
    "mutate",
    (
        lambda feed: setattr(feed.header, "gtfs_realtime_version", "1.0"),
        lambda feed: setattr(
            feed.header,
            "incrementality",
            gtfs_realtime_pb2.FeedHeader.DIFFERENTIAL,
        ),
        lambda feed: feed.header.ClearField("timestamp"),
        lambda feed: feed.entity[0].alert.ClearField("active_period"),
        lambda feed: feed.entity[0].alert.active_period[0].ClearField("end"),
        lambda feed: feed.entity[0].alert.ClearField("informed_entity"),
        lambda feed: feed.entity[0].alert.header_text.ClearField("translation"),
        lambda feed: setattr(feed.entity[0], "is_deleted", True),
        lambda feed: feed.entity.add(id="alert-1").CopyFrom(feed.entity[0]),
        lambda feed: setattr(
            feed.entity[0].alert.informed_entity[0].trip,
            "schedule_relationship",
            gtfs_realtime_pb2.TripDescriptor.SCHEDULED,
        ),
        lambda feed: feed.entity[0].alert.url.translation[0].__setattr__(
            "text", "javascript:bad"
        ),
    ),
)
def test_parser_rejects_incomplete_ambiguous_or_unsafe_feeds(mutate) -> None:
    feed = _feed()
    mutate(feed)

    with pytest.raises(ServiceAlertProtocolError):
        parse_service_alerts(feed.SerializeToString(), received_at=NOW)


@pytest.mark.parametrize("payload", (b"", b"not-a-protobuf"))
def test_parser_rejects_empty_or_malformed_payload(payload) -> None:
    with pytest.raises(ServiceAlertProtocolError):
        parse_service_alerts(payload, received_at=NOW)


def test_parser_rejects_oversized_and_partially_initialized_payloads() -> None:
    with pytest.raises(ServiceAlertProtocolError, match="size limit"):
        parse_service_alerts(b"x" * (MAX_PAYLOAD_BYTES + 1), received_at=NOW)

    feed = _feed()
    feed.header.ClearField("gtfs_realtime_version")
    with pytest.raises(ServiceAlertProtocolError, match="required fields"):
        parse_service_alerts(feed.SerializePartialToString(), received_at=NOW)


@pytest.mark.parametrize(
    "mutate",
    (
        lambda feed: setattr(
            feed.entity[0].alert.active_period[0],
            "end",
            feed.entity[0].alert.active_period[0].start,
        ),
        lambda feed: setattr(
            feed.entity[0].alert.informed_entity[0].trip,
            "start_time",
            "25:99:00",
        ),
        lambda feed: setattr(
            feed.entity[0].alert.informed_entity[0].trip,
            "start_date",
            "20260807",
        ),
        lambda feed: feed.entity[0].alert.informed_entity[0].trip.ClearField("trip_id"),
        lambda feed: (
            setattr(
                feed.entity[0].alert.informed_entity[0].trip,
                "schedule_relationship",
                gtfs_realtime_pb2.TripDescriptor.ADDED,
            ),
            setattr(feed.entity[0].alert.informed_entity[0].trip, "trip_id", "1"),
        ),
        lambda feed: feed.entity[0].alert.informed_entity[0].Clear(),
        lambda feed: setattr(
            feed.entity[0].alert.description_text.translation[1],
            "text",
            "route_id = route-18",
        ),
        lambda feed: setattr(feed.entity[0], "id", "bad\nidentifier"),
    ),
)
def test_parser_rejects_invalid_period_trip_selector_extension_and_id(mutate) -> None:
    feed = _feed()
    mutate(feed)
    with pytest.raises(ServiceAlertProtocolError):
        parse_service_alerts(feed.SerializeToString(), received_at=NOW)


def test_parser_accepts_an_alert_without_an_optional_url() -> None:
    feed = _feed()
    feed.entity[0].alert.ClearField("url")
    snapshot = parse_service_alerts(feed.SerializeToString(), received_at=NOW)
    assert snapshot.alerts[0].url_he is None


def test_store_keeps_version_history_but_uses_only_latest_full_dataset(tmp_path) -> None:
    store = ServiceAlertStore(tmp_path / "alerts.sqlite3")
    first = parse_service_alerts(_payload(), received_at=NOW)
    store.save(first, "healthy")

    restored = store.latest_snapshot()
    assert restored == first
    assert restored.raw_payload == first.raw_payload
    assert store.current_alerts_for(
        route_id="route-18",
        stop_ids=("stop-100",),
        siri_trip_id="official-trip-7001",
        at=NOW,
    ) == first.alerts
    assert store.current_alerts_for(
        route_id="route-18",
        stop_ids=("another-stop",),
        siri_trip_id="official-trip-7001",
        at=NOW,
    ) == ()

    empty_feed = _feed(timestamp=NOW + timedelta(minutes=5))
    empty_feed.ClearField("entity")
    second = parse_service_alerts(
        empty_feed.SerializeToString(),
        received_at=NOW + timedelta(minutes=5),
    )
    store.save(second, "healthy")

    assert store.snapshot_count() == 2
    assert store.latest_snapshot() == second
    assert store.current_alerts_for(route_id="route-18", at=NOW) == ()


def test_store_empty_and_invalid_operations_fail_closed(tmp_path) -> None:
    empty = ServiceAlertStore(tmp_path / "empty.sqlite3")
    assert empty.latest_snapshot() is None
    assert empty.latest_health() is None
    assert empty.current_alerts_for(route_id="route-18", at=NOW) == ()
    with pytest.raises(ValueError, match="retention"):
        ServiceAlertStore(tmp_path / "invalid.sqlite3", retention_days=29)
    with pytest.raises(ValueError, match="outages"):
        empty.save(parse_service_alerts(_payload(), received_at=NOW), "outage")


def test_store_matches_global_agency_and_expires_periods(tmp_path) -> None:
    feed = _feed()
    alert = feed.entity[0].alert
    alert.ClearField("informed_entity")
    alert.informed_entity.add(agency_id="1")
    snapshot = parse_service_alerts(feed.SerializeToString(), received_at=NOW)
    store = ServiceAlertStore(tmp_path / "alerts.sqlite3")
    store.save(snapshot, "delayed")

    assert store.current_alerts_for(route_id="any-route", at=NOW) == snapshot.alerts
    assert store.current_alerts_for(
        route_id="any-route",
        at=NOW + timedelta(hours=3),
    ) == ()
    assert store.latest_health() == {
        "checkedAt": NOW.isoformat(),
        "status": "delayed",
        "errorCode": None,
        "payloadHash": snapshot.payload_hash,
    }
    store.record_failure("Bad error/value", NOW + timedelta(minutes=1))
    assert store.latest_health()["errorCode"] == "Bad_error_value"


def test_store_requires_every_selector_dimension_to_match(tmp_path) -> None:
    feed = _feed()
    feed.entity[0].alert.informed_entity[0].agency_id = "agency-1"
    snapshot = parse_service_alerts(feed.SerializeToString(), received_at=NOW)
    store = ServiceAlertStore(tmp_path / "selector-matches.sqlite3")
    store.save(snapshot, "healthy")
    assert store.current_alerts_for(
        agency_id="wrong-agency",
        route_id="route-18",
        stop_ids=("stop-100",),
        siri_trip_id="official-trip-7001",
        at=NOW,
    ) == ()
    assert store.current_alerts_for(
        agency_id="agency-1",
        route_id="route-18",
        stop_ids=("stop-100",),
        siri_trip_id="official-trip-7001",
        at=NOW,
    ) == snapshot.alerts
    assert store.current_alerts_for(
        route_id="wrong-route",
        stop_ids=("stop-100",),
        siri_trip_id="official-trip-7001",
        at=NOW,
    ) == ()
    assert store.current_alerts_for(
        route_id="route-18",
        stop_ids=("stop-100",),
        siri_trip_id="wrong-trip",
        at=NOW,
    ) == ()


def test_store_retention_preserves_current_snapshot(tmp_path) -> None:
    store = ServiceAlertStore(tmp_path / "alerts.sqlite3", retention_days=30)
    old = parse_service_alerts(
        _payload(timestamp=NOW - timedelta(days=40)),
        received_at=NOW - timedelta(days=40),
    )
    current = parse_service_alerts(_payload(alert_id="current"), received_at=NOW)
    store.save(old, "delayed")
    store.save(current, "healthy")

    assert store.snapshot_count() == 1
    assert store.purge(now=NOW + timedelta(days=40)) == 0
    assert store.latest_snapshot() == current


def test_store_wraps_corrupt_snapshot_and_health_reads(tmp_path) -> None:
    snapshot_path = tmp_path / "corrupt-snapshot.sqlite3"
    snapshot_store = ServiceAlertStore(snapshot_path)
    snapshot_store.save(parse_service_alerts(_payload(), received_at=NOW), "healthy")
    with sqlite3.connect(snapshot_path) as connection:
        connection.execute("UPDATE snapshots SET raw_gzip = ?", (b"not-gzip",))
    with pytest.raises(ServiceAlertStoreError, match="could not be read"):
        snapshot_store.latest_snapshot()

    health_path = tmp_path / "corrupt-health.sqlite3"
    health_store = ServiceAlertStore(health_path)
    with sqlite3.connect(health_path) as connection:
        connection.execute("DROP TABLE source_checks")
    with pytest.raises(ServiceAlertStoreError, match="health"):
        health_store.latest_health()


def test_client_and_gateway_enforce_https_size_freshness_and_five_minute_cache() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, content=_payload())

    moment = [0.0]

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            gateway = ServiceAlertsGateway(
                ServiceAlertsClient(
                    "https://alerts.example.test/feed.pb",
                    client=client,
                    clock=lambda: NOW,
                ),
                clock=lambda: NOW,
                monotonic=lambda: moment[0],
            )
            first = await gateway.get()
            moment[0] = 299
            cached = await gateway.get()
            moment[0] = 300
            refreshed = await gateway.get()
            return first, cached, refreshed

    first, cached, refreshed = asyncio.run(run())
    assert first.health == "healthy" and first.cached is False
    assert cached.health == "healthy" and cached.cached is True
    assert refreshed.cached is False
    assert len(requests) == 2
    assert requests[0].method == "GET"
    assert "application/x-protobuf" in requests[0].headers["accept"]
    with pytest.raises(ValueError, match="HTTPS"):
        ServiceAlertsClient("http://unsafe.example.test")
    with pytest.raises(ValueError, match="credential-free"):
        ServiceAlertsClient("https://alerts.example.test/feed.pb?token=secret")
    with pytest.raises(ValueError, match="12 times"):
        ServiceAlertsGateway(
            ServiceAlertsClient("https://alerts.example.test"),
            minimum_request_interval_seconds=299,
        )


def test_gateway_reports_transport_failure_without_leaking_response() -> None:
    class Sink:
        failure = None

        def save(self, snapshot, health):
            raise AssertionError("failure must not save a snapshot")

        def record_failure(self, error_code, checked_at):
            self.failure = (error_code, checked_at)

    sink = Sink()

    async def run():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(503, text="private endpoint details")
            )
        ) as client:
            gateway = ServiceAlertsGateway(
                ServiceAlertsClient(
                    "https://alerts.example.test/feed.pb",
                    client=client,
                    clock=lambda: NOW,
                ),
                sink=sink,
                clock=lambda: NOW,
                monotonic=lambda: 0,
            )
            return await gateway.get(), await gateway.get()

    first, cached = asyncio.run(run())
    assert first.health == "outage"
    assert first.error_code == "ServiceAlertTransportError"
    assert cached.cached is True
    assert sink.failure == ("ServiceAlertTransportError", NOW)
    assert "private endpoint" not in str(first)


def test_worker_requires_official_configuration_and_builds_the_shared_store(tmp_path) -> None:
    with pytest.raises(ValueError, match="enabled"):
        build_gateway(Settings(_env_file=None))

    path = tmp_path / "service-alerts.sqlite3"
    gateway = build_gateway(
        Settings(
            _env_file=None,
            service_alerts_enabled=True,
            mot_service_alerts_url="https://alerts.example.test/feed.pb",
            service_alerts_store_path=path,
            service_alerts_retention_days=30,
        )
    )

    assert isinstance(gateway.sink, ServiceAlertStore)
    assert gateway.sink.path == path
    assert gateway.minimum_request_interval_seconds == 300
    assert path.is_file()


@pytest.mark.parametrize("has_snapshot", (False, True))
def test_worker_loop_records_safe_success_and_failure_states(
    monkeypatch,
    caplog,
    has_snapshot,
) -> None:
    class StopLoop(RuntimeError):
        pass

    result = ServiceAlertResult(
        health="healthy" if has_snapshot else "outage",
        snapshot=(parse_service_alerts(_payload(), received_at=NOW) if has_snapshot else None),
        cached=False,
        error_code=None if has_snapshot else "ServiceAlertTransportError",
    )

    class Gateway:
        async def get(self):
            return result

    async def stop_after_one_iteration(seconds):
        assert seconds == 300
        raise StopLoop

    monkeypatch.setattr(worker_module, "build_gateway", lambda settings: Gateway())
    monkeypatch.setattr(worker_module.asyncio, "sleep", stop_after_one_iteration)
    with pytest.raises(StopLoop):
        asyncio.run(worker_module.run_forever(Settings(_env_file=None)))
    assert "private" not in caplog.text
