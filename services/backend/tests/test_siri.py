import asyncio
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

import httpx
import pytest

from transit_backend.siri import (
    SiriClient,
    SiriGateway,
    SiriProtocolError,
    SiriSnapshot,
    SiriStopVisit,
    SiriTransportError,
    build_stop_monitoring_request,
    parse_stop_monitoring_response,
)

NOW = datetime.fromisoformat("2026-08-07T12:00:00+03:00")


def _response_xml(*, timestamp: str = "2026-08-07T12:00:00+03:00") -> bytes:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<S:Envelope xmlns:S="http://schemas.xmlsoap.org/soap/envelope/"
 xmlns:siri="http://www.siri.org.uk/siri">
 <S:Body><siri:ServiceDelivery>
  <siri:ResponseTimestamp>{timestamp}</siri:ResponseTimestamp><siri:Status>true</siri:Status>
  <siri:StopMonitoringDelivery><siri:MonitoredStopVisit>
   <siri:RecordedAtTime>2026-08-07T11:59:40+03:00</siri:RecordedAtTime>
   <siri:MonitoringRef>100</siri:MonitoringRef>
   <siri:MonitoredVehicleJourney>
    <siri:LineRef>route-18</siri:LineRef><siri:PublishedLineName>18</siri:PublishedLineName>
    <siri:DirectionRef>1</siri:DirectionRef>
    <siri:FramedVehicleJourneyRef><siri:DatedVehicleJourneyRef>trip-18</siri:DatedVehicleJourneyRef></siri:FramedVehicleJourneyRef>
    <siri:OperatorRef>operator-1</siri:OperatorRef><siri:DestinationName>מרכז העיר</siri:DestinationName>
    <siri:VehicleLocation><siri:Latitude>31.7801</siri:Latitude><siri:Longitude>35.2202</siri:Longitude></siri:VehicleLocation>
    <siri:Bearing>91.5</siri:Bearing><siri:VehicleRef>vehicle-7</siri:VehicleRef>
    <siri:MonitoredCall>
     <siri:AimedArrivalTime>2026-08-07T12:05:00+03:00</siri:AimedArrivalTime>
     <siri:ExpectedArrivalTime>2026-08-07T12:07:00+03:00</siri:ExpectedArrivalTime>
     <siri:AimedDepartureTime>2026-08-07T12:05:30+03:00</siri:AimedDepartureTime>
     <siri:ExpectedDepartureTime>2026-08-07T12:07:30+03:00</siri:ExpectedDepartureTime>
     <siri:VehicleAtStop>false</siri:VehicleAtStop>
    </siri:MonitoredCall>
   </siri:MonitoredVehicleJourney>
  </siri:MonitoredStopVisit></siri:StopMonitoringDelivery>
 </siri:ServiceDelivery></S:Body>
</S:Envelope>""".encode()


def _visit(ref: str = "100") -> SiriStopVisit:
    return SiriStopVisit(
        monitoring_ref=ref,
        line_ref="18",
        direction_ref="1",
        journey_ref="trip-18",
        vehicle_ref="vehicle-7",
        operator_ref="operator-1",
        destination_name="מרכז העיר",
        recorded_at=NOW - timedelta(seconds=20),
        aimed_arrival=NOW + timedelta(minutes=5),
        expected_arrival=NOW + timedelta(minutes=7),
        aimed_departure=None,
        expected_departure=None,
        vehicle_at_stop=False,
        latitude=31.7801,
        longitude=35.2202,
        bearing=91.5,
    )


def _snapshot(refs=("100",), *, response_timestamp=NOW, raw=b"payload") -> SiriSnapshot:
    return SiriSnapshot(
        request_message_identifier="derech:test",
        requested_refs=tuple(refs),
        response_timestamp=response_timestamp,
        received_at=NOW,
        visits=tuple(_visit(ref) for ref in refs),
        payload_hash="a" * 64,
        raw_xml=raw,
    )


def _local_names(root: ET.Element) -> list[str]:
    return [element.tag.rsplit("}", 1)[-1] for element in root.iter()]


def test_builds_official_stop_monitoring_envelope_with_unique_inner_ids() -> None:
    content, message_id = build_stop_monitoring_request(
        ["100", "200", "100"],
        "private-requestor",
        requested_at=NOW,
        preview_minutes=45,
        maximum_stop_visits=30,
        message_identifier="derech:outer",
    )
    root = ET.fromstring(content)
    assert message_id == "derech:outer"
    assert _local_names(root).count("StopMonitoringRequest") == 2
    values = [element.text for element in root.iter() if element.tag.endswith("MessageIdentifier")]
    assert values == ["derech:outer", "1", "2"]
    assert b"private-requestor" in content
    assert b"PT45M" in content


@pytest.mark.parametrize(
    ("refs", "requestor", "preview", "maximum", "message"),
    [
        ([], "key", 30, 10, "At least one"),
        ([str(value) for value in range(101)], "key", 30, 10, "At most 100"),
        (["100"], "", 30, 10, "RequestorRef"),
        (["100"], "key", 0, 10, "Preview"),
        (["100"], "key", 30, 0, "MaximumStopVisits"),
    ],
)
def test_rejects_invalid_stop_monitoring_requests(refs, requestor, preview, maximum, message) -> None:
    with pytest.raises(ValueError, match=message):
        build_stop_monitoring_request(
            refs,
            requestor,
            requested_at=NOW,
            preview_minutes=preview,
            maximum_stop_visits=maximum,
        )


def test_client_posts_soap_headers_and_parses_normalized_observation() -> None:
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["request"] = request
        return httpx.Response(200, content=_response_xml())

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client = SiriClient(
                "https://siri.example.test/service",
                "access-code",
                client=http,
                clock=lambda: NOW,
            )
            return await client.stop_monitoring(["100"])

    snapshot = asyncio.run(run())
    request = captured["request"]
    assert request.headers["content-type"] == "text/xml; charset=utf-8"
    assert request.headers["accept"] == "text/xml, multipart/related"
    assert request.headers["accept-encoding"] == "gzip"
    assert b"access-code" in request.content
    assert snapshot.response_timestamp == NOW
    assert snapshot.requested_refs == ("100",)
    visit = snapshot.visits[0]
    assert visit.line_ref == "18"
    assert visit.journey_ref == "trip-18"
    assert visit.destination_name == "מרכז העיר"
    assert visit.expected_arrival == NOW + timedelta(minutes=7)
    assert visit.vehicle_at_stop is False
    assert visit.latitude == 31.7801
    assert len(snapshot.payload_hash) == 64


def test_client_sanitizes_transport_failure() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        del request
        raise httpx.ConnectError("secret upstream URL failed")

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client = SiriClient("https://example.test", "secret", client=http, clock=lambda: NOW)
            await client.stop_monitoring(["100"])

    with pytest.raises(SiriTransportError, match="transport request failed") as caught:
        asyncio.run(run())
    assert "secret upstream" not in str(caught.value)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"<!DOCTYPE x [<!ENTITY bad 'x'>]><x/>", "Unsafe XML"),
        (b"<broken", "Invalid XML"),
        (_response_xml(timestamp="not-a-time"), "Invalid SIRI timestamp"),
        (b"<ServiceDelivery><Status>false</Status></ServiceDelivery>", "status is false"),
        (b"<S:Envelope xmlns:S='urn:test'><S:Body /></S:Envelope>", "no ServiceDelivery"),
        (
            b"<ServiceDelivery><StopMonitoringDelivery><Status>false</Status></StopMonitoringDelivery></ServiceDelivery>",
            "StopMonitoringDelivery status is false",
        ),
        (
            b"<ServiceDelivery><ErrorCondition><Description>denied</Description></ErrorCondition></ServiceDelivery>",
            "returned an error",
        ),
    ],
)
def test_rejects_unsafe_or_invalid_siri_responses(content, message) -> None:
    with pytest.raises(SiriProtocolError, match=message):
        parse_stop_monitoring_response(
            content,
            requested_refs=["100"],
            request_message_identifier="derech:test",
            received_at=NOW,
        )


def test_gateway_caches_per_stop_and_enforces_one_request_per_second() -> None:
    class FakeClient:
        def __init__(self):
            self.calls = []

        async def stop_monitoring(self, refs):
            refs = tuple(refs)
            self.calls.append(refs)
            return _snapshot(refs)

    class Sink:
        def __init__(self):
            self.saved = []

        def save(self, snapshot, health):
            self.saved.append((snapshot, health))

        def record_failure(self, error_code, checked_at, requested_refs):
            raise AssertionError((error_code, checked_at, requested_refs))

    monotonic = [10.0]
    sleeps = []

    async def sleeper(seconds):
        sleeps.append(seconds)
        monotonic[0] += seconds

    fake = FakeClient()
    sink = Sink()
    gateway = SiriGateway(
        fake,
        sink=sink,
        clock=lambda: NOW,
        monotonic=lambda: monotonic[0],
        sleeper=sleeper,
        cache_seconds=20,
    )

    first = asyncio.run(gateway.get(["100"]))
    cached = asyncio.run(gateway.get(["100"]))
    second_stop = asyncio.run(gateway.get(["200"]))

    assert first.health == "healthy" and first.cached is False
    assert cached.cached is True
    assert second_stop.health == "healthy"
    assert fake.calls == [("100",), ("200",)]
    assert sleeps == [1.0]
    assert [health for _, health in sink.saved] == ["healthy", "healthy"]


def test_gateway_marks_stale_snapshot_delayed_and_transport_failure_outage() -> None:
    class FakeClient:
        def __init__(self):
            self.fail = False

        async def stop_monitoring(self, refs):
            if self.fail:
                raise SiriTransportError("failed")
            return _snapshot(tuple(refs), response_timestamp=NOW - timedelta(minutes=3))

    class Sink:
        def __init__(self):
            self.health = []
            self.failures = []

        def save(self, snapshot, health):
            del snapshot
            self.health.append(health)

        def record_failure(self, error_code, checked_at, requested_refs):
            self.failures.append((error_code, checked_at, requested_refs))

    fake = FakeClient()
    sink = Sink()
    monotonic = [0.0]

    async def sleeper(seconds):
        monotonic[0] += seconds

    gateway = SiriGateway(
        fake,
        sink=sink,
        cache_seconds=0,
        clock=lambda: NOW,
        monotonic=lambda: monotonic[0],
        sleeper=sleeper,
    )
    delayed = asyncio.run(gateway.get(["100"]))
    fake.fail = True
    outage = asyncio.run(gateway.get(["200"]))

    assert delayed.health == "delayed"
    assert sink.health == ["delayed"]
    assert outage.health == "outage"
    assert outage.error_code == "SiriTransportError"
    assert sink.failures[0][0] == "SiriTransportError"
    assert sink.failures[0][2] == ("200",)


def test_rejects_an_observation_for_a_stop_that_was_not_requested() -> None:
    with pytest.raises(SiriProtocolError, match="unexpected MonitoringRef"):
        parse_stop_monitoring_response(
            _response_xml(),
            requested_refs=["999"],
            request_message_identifier="derech:test",
            received_at=NOW,
        )
