import asyncio
import hashlib
import logging
import math
import time
import xml.etree.ElementTree as ET
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx

SOAP_NS = "http://schemas.xmlsoap.org/soap/envelope/"
SIRI_NS = "http://www.siri.org.uk/siri"
SIRI_WS_NS = "http://new.webservice.namespace"
ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")
logger = logging.getLogger(__name__)

ET.register_namespace("S", SOAP_NS)
ET.register_namespace("siri", SIRI_NS)
ET.register_namespace("siriWS", SIRI_WS_NS)


class SiriError(RuntimeError):
    pass


class SiriTransportError(SiriError):
    pass


class SiriProtocolError(SiriError):
    pass


@dataclass(frozen=True)
class SiriStopVisit:
    monitoring_ref: str
    line_ref: str | None
    direction_ref: str | None
    journey_ref: str | None
    vehicle_ref: str | None
    operator_ref: str | None
    destination_name: str | None
    recorded_at: datetime | None
    aimed_arrival: datetime | None
    expected_arrival: datetime | None
    aimed_departure: datetime | None
    expected_departure: datetime | None
    vehicle_at_stop: bool | None
    latitude: float | None
    longitude: float | None
    bearing: float | None


@dataclass(frozen=True)
class SiriSnapshot:
    request_message_identifier: str
    requested_refs: tuple[str, ...]
    response_timestamp: datetime | None
    received_at: datetime
    visits: tuple[SiriStopVisit, ...]
    payload_hash: str
    raw_xml: bytes = field(repr=False, compare=False)


@dataclass(frozen=True)
class SiriLiveResult:
    health: str
    visits: tuple[SiriStopVisit, ...]
    response_timestamp: datetime | None
    payload_hash: str | None
    cached: bool
    error_code: str | None = None


class SiriSnapshotSink(Protocol):
    def save(self, snapshot: SiriSnapshot, health: str) -> None: ...

    def record_failure(
        self, error_code: str, checked_at: datetime, requested_refs: tuple[str, ...]
    ) -> None: ...


class SiriClient:
    def __init__(
        self,
        endpoint: str,
        requestor_ref: str,
        *,
        timeout_seconds: float = 20,
        client: httpx.AsyncClient | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.endpoint = endpoint
        self.requestor_ref = requestor_ref
        self.timeout_seconds = timeout_seconds
        self.client = client
        self.clock = clock or (lambda: datetime.now(ISRAEL_TZ))

    async def stop_monitoring(
        self,
        monitoring_refs: Iterable[str],
        *,
        preview_minutes: int = 30,
        maximum_stop_visits: int = 100,
    ) -> SiriSnapshot:
        refs = _normalize_monitoring_refs(monitoring_refs)
        now = _with_israel_timezone(self.clock())
        request_xml, message_identifier = build_stop_monitoring_request(
            refs,
            self.requestor_ref,
            requested_at=now,
            preview_minutes=preview_minutes,
            maximum_stop_visits=maximum_stop_visits,
        )
        owns_client = self.client is None
        http = self.client or httpx.AsyncClient(timeout=self.timeout_seconds)
        try:
            try:
                response = await http.post(
                    self.endpoint,
                    content=request_xml,
                    headers={
                        "Accept": "text/xml, multipart/related",
                        "Accept-Encoding": "gzip",
                        "Content-Type": "text/xml; charset=utf-8",
                    },
                )
                response.raise_for_status()
            except httpx.HTTPError as error:
                raise SiriTransportError("SIRI transport request failed") from error
            return parse_stop_monitoring_response(
                response.content,
                requested_refs=refs,
                request_message_identifier=message_identifier,
                received_at=_with_israel_timezone(self.clock()),
            )
        finally:
            if owns_client:
                await http.aclose()


@dataclass(frozen=True)
class _CacheEntry:
    expires_at_monotonic: float
    visits: tuple[SiriStopVisit, ...]
    response_timestamp: datetime | None
    payload_hash: str


class SiriGateway:
    def __init__(
        self,
        client: SiriClient,
        *,
        sink: SiriSnapshotSink | None = None,
        cache_seconds: float = 20,
        minimum_request_interval_seconds: float = 1,
        maximum_source_age_seconds: float = 90,
        clock: Callable[[], datetime] | None = None,
        monotonic: Callable[[], float] | None = None,
        sleeper: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        self.client = client
        self.sink = sink
        self.cache_seconds = cache_seconds
        self.minimum_request_interval_seconds = minimum_request_interval_seconds
        self.maximum_source_age_seconds = maximum_source_age_seconds
        self.clock = clock or (lambda: datetime.now(ISRAEL_TZ))
        self.monotonic = monotonic or time.monotonic
        self.sleeper = sleeper or asyncio.sleep
        self._cache: dict[str, _CacheEntry] = {}
        self._lock = asyncio.Lock()
        self._last_request_at: float | None = None

    async def get(self, monitoring_refs: Iterable[str]) -> SiriLiveResult:
        refs = _normalize_monitoring_refs(monitoring_refs)
        if cached := self._from_cache(refs):
            return cached
        async with self._lock:
            if cached := self._from_cache(refs):
                return cached
            await self._respect_rate_limit()
            self._last_request_at = self.monotonic()
            try:
                snapshot = await self.client.stop_monitoring(refs)
            except SiriError as error:
                code = type(error).__name__
                if self.sink:
                    try:
                        await asyncio.to_thread(
                            self.sink.record_failure,
                            code,
                            _with_israel_timezone(self.clock()),
                            refs,
                        )
                    except Exception:  # pragma: no cover - defensive audit isolation
                        logger.exception("Could not persist SIRI source failure audit")
                return SiriLiveResult(
                    health="outage",
                    visits=(),
                    response_timestamp=None,
                    payload_hash=None,
                    cached=False,
                    error_code=code,
                )
            self._cache_snapshot(snapshot)
            result = self._result_from_snapshot(snapshot, cached=False)
            if self.sink:
                try:
                    await asyncio.to_thread(self.sink.save, snapshot, result.health)
                except Exception:  # pragma: no cover - defensive audit isolation
                    logger.exception("Could not persist SIRI snapshot audit")
            return result

    async def _respect_rate_limit(self) -> None:
        if self._last_request_at is None:
            return
        remaining = self.minimum_request_interval_seconds - (
            self.monotonic() - self._last_request_at
        )
        if remaining > 0:
            await self.sleeper(remaining)

    def _from_cache(self, refs: tuple[str, ...]) -> SiriLiveResult | None:
        now_mono = self.monotonic()
        entries = [self._cache.get(ref) for ref in refs]
        if any(entry is None or entry.expires_at_monotonic <= now_mono for entry in entries):
            return None
        valid_entries = [entry for entry in entries if entry is not None]
        visits = tuple(visit for entry in valid_entries for visit in entry.visits)
        timestamps = [
            entry.response_timestamp for entry in valid_entries if entry.response_timestamp is not None
        ]
        timestamp = max(timestamps) if timestamps else None
        hashes = sorted({entry.payload_hash for entry in valid_entries})
        return SiriLiveResult(
            health=self._health(timestamp),
            visits=_deduplicate_visits(visits),
            response_timestamp=timestamp,
            payload_hash=hashes[0] if len(hashes) == 1 else None,
            cached=True,
        )

    def _cache_snapshot(self, snapshot: SiriSnapshot) -> None:
        expires_at = self.monotonic() + self.cache_seconds
        for monitoring_ref in snapshot.requested_refs:
            visits = tuple(
                visit for visit in snapshot.visits if visit.monitoring_ref == monitoring_ref
            )
            self._cache[monitoring_ref] = _CacheEntry(
                expires_at_monotonic=expires_at,
                visits=visits,
                response_timestamp=snapshot.response_timestamp,
                payload_hash=snapshot.payload_hash,
            )

    def _result_from_snapshot(self, snapshot: SiriSnapshot, *, cached: bool) -> SiriLiveResult:
        return SiriLiveResult(
            health=self._health(snapshot.response_timestamp),
            visits=snapshot.visits,
            response_timestamp=snapshot.response_timestamp,
            payload_hash=snapshot.payload_hash,
            cached=cached,
        )

    def _health(self, response_timestamp: datetime | None) -> str:
        if response_timestamp is None:
            return "delayed"
        age = (_with_israel_timezone(self.clock()) - response_timestamp).total_seconds()
        return "healthy" if -30 <= age <= self.maximum_source_age_seconds else "delayed"


def build_stop_monitoring_request(
    monitoring_refs: Iterable[str],
    requestor_ref: str,
    *,
    requested_at: datetime,
    preview_minutes: int = 30,
    maximum_stop_visits: int = 100,
    message_identifier: str | None = None,
) -> tuple[bytes, str]:
    refs = _normalize_monitoring_refs(monitoring_refs)
    if not requestor_ref.strip():
        raise ValueError("SIRI RequestorRef is required")
    if preview_minutes not in range(1, 181):
        raise ValueError("Preview interval must be between 1 and 180 minutes")
    if maximum_stop_visits not in range(1, 501):
        raise ValueError("MaximumStopVisits must be between 1 and 500")
    timestamp = _format_datetime(_with_israel_timezone(requested_at))
    outer_message_identifier = message_identifier or f"derech:{uuid4()}"

    envelope = ET.Element(_q(SOAP_NS, "Envelope"))
    body = ET.SubElement(envelope, _q(SOAP_NS, "Body"))
    service = ET.SubElement(body, _q(SIRI_WS_NS, "GetStopMonitoringService"))
    request = ET.SubElement(service, "Request")
    _text(request, "RequestTimestamp", timestamp)
    _text(request, "RequestorRef", requestor_ref.strip())
    _text(request, "MessageIdentifier", outer_message_identifier)
    for index, monitoring_ref in enumerate(refs, start=1):
        stop_request = ET.SubElement(request, _q(SIRI_NS, "StopMonitoringRequest"), version="2.7")
        _text(stop_request, "RequestTimestamp", timestamp)
        _text(stop_request, "MessageIdentifier", str(index))
        _text(stop_request, "PreviewInterval", f"PT{preview_minutes}M")
        _text(stop_request, "StartTime", timestamp)
        _text(stop_request, "MonitoringRef", monitoring_ref)
        _text(stop_request, "MaximumStopVisits", str(maximum_stop_visits))
    return ET.tostring(envelope, encoding="utf-8", xml_declaration=True), outer_message_identifier


def parse_stop_monitoring_response(
    content: bytes,
    *,
    requested_refs: Iterable[str],
    request_message_identifier: str,
    received_at: datetime,
) -> SiriSnapshot:
    lowered = content.lower()
    if b"<!doctype" in lowered or b"<!entity" in lowered:
        raise SiriProtocolError("Unsafe XML declaration in SIRI response")
    try:
        root = ET.fromstring(content)
    except ET.ParseError as error:
        raise SiriProtocolError("Invalid XML in SIRI response") from error
    error_parent = next(_elements(root, "ErrorCondition"), None)
    if error_parent is not None:
        description = _first_text(error_parent, "ErrorText", "Description") or "unspecified"
        raise SiriProtocolError(f"SIRI service returned an error: {description[:160]}")
    service_delivery = next(_elements(root, "ServiceDelivery"), None)
    if service_delivery is None:
        raise SiriProtocolError("SIRI response has no ServiceDelivery")
    service_status = _direct_child_text(service_delivery, "Status")
    if service_status and service_status.strip().lower() == "false":
        raise SiriProtocolError("SIRI ServiceDelivery status is false")
    for delivery in _elements(service_delivery, "StopMonitoringDelivery"):
        delivery_status = _direct_child_text(delivery, "Status")
        if delivery_status and delivery_status.strip().lower() == "false":
            raise SiriProtocolError("SIRI StopMonitoringDelivery status is false")
    visits = tuple(_parse_visit(element) for element in _elements(root, "MonitoredStopVisit"))
    refs = _normalize_monitoring_refs(requested_refs)
    if unexpected := sorted({visit.monitoring_ref for visit in visits} - set(refs)):
        raise SiriProtocolError(f"SIRI response contains unexpected MonitoringRef: {unexpected[0]}")
    return SiriSnapshot(
        request_message_identifier=request_message_identifier,
        requested_refs=refs,
        response_timestamp=_parse_datetime(_first_text(service_delivery, "ResponseTimestamp")),
        received_at=_with_israel_timezone(received_at),
        visits=visits,
        payload_hash=hashlib.sha256(content).hexdigest(),
        raw_xml=content,
    )


def _parse_visit(element: ET.Element) -> SiriStopVisit:
    journey = next(_elements(element, "MonitoredVehicleJourney"), element)
    call = next(_elements(journey, "MonitoredCall"), journey)
    location = next(_elements(journey, "VehicleLocation"), journey)
    return SiriStopVisit(
        monitoring_ref=_first_text(element, "MonitoringRef", "StopPointRef") or "",
        line_ref=_first_text(journey, "PublishedLineName", "LineRef"),
        direction_ref=_first_text(journey, "DirectionRef"),
        journey_ref=_first_text(journey, "DatedVehicleJourneyRef", "VehicleJourneyRef"),
        vehicle_ref=_first_text(journey, "VehicleRef"),
        operator_ref=_first_text(journey, "OperatorRef"),
        destination_name=_first_text(journey, "DestinationName", "DestinationRef"),
        recorded_at=_parse_datetime(_first_text(element, "RecordedAtTime")),
        aimed_arrival=_parse_datetime(_first_text(call, "AimedArrivalTime")),
        expected_arrival=_parse_datetime(_first_text(call, "ExpectedArrivalTime")),
        aimed_departure=_parse_datetime(_first_text(call, "AimedDepartureTime")),
        expected_departure=_parse_datetime(_first_text(call, "ExpectedDepartureTime")),
        vehicle_at_stop=_parse_bool(_first_text(call, "VehicleAtStop")),
        latitude=_parse_float(_first_text(location, "Latitude")),
        longitude=_parse_float(_first_text(location, "Longitude")),
        bearing=_parse_float(_first_text(journey, "Bearing")),
    )


def _normalize_monitoring_refs(values: Iterable[str]) -> tuple[str, ...]:
    refs = tuple(dict.fromkeys(value.strip() for value in values if value and value.strip()))
    if not refs:
        raise ValueError("At least one MonitoringRef is required")
    if len(refs) > 100:
        raise ValueError("At most 100 monitoring points may be requested together")
    return refs


def _deduplicate_visits(visits: Iterable[SiriStopVisit]) -> tuple[SiriStopVisit, ...]:
    unique: dict[tuple[object, ...], SiriStopVisit] = {}
    for visit in visits:
        key = (
            visit.monitoring_ref,
            visit.line_ref,
            visit.journey_ref,
            visit.expected_arrival,
            visit.expected_departure,
        )
        unique[key] = visit
    return tuple(unique.values())


def _q(namespace: str, name: str) -> str:
    return f"{{{namespace}}}{name}"


def _text(parent: ET.Element, name: str, value: str) -> None:
    ET.SubElement(parent, _q(SIRI_NS, name)).text = value


def _elements(root: ET.Element, local_name: str) -> Iterable[ET.Element]:
    return (element for element in root.iter() if _local_name(element.tag) == local_name)


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _first_text(root: ET.Element, *local_names: str) -> str | None:
    for name in local_names:
        for element in _elements(root, name):
            if element.text and element.text.strip():
                return element.text.strip()
    return None


def _direct_child_text(root: ET.Element, local_name: str) -> str | None:
    for child in root:
        if _local_name(child.tag) == local_name and child.text:
            return child.text.strip()
    return None


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as error:
        raise SiriProtocolError(f"Invalid SIRI timestamp: {value[:80]}") from error
    return _with_israel_timezone(parsed)


def _with_israel_timezone(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=ISRAEL_TZ)
    return value.astimezone(ISRAEL_TZ)


def _format_datetime(value: datetime) -> str:
    return value.isoformat(timespec="milliseconds")


def _parse_bool(value: str | None) -> bool | None:
    if value is None:
        return None
    if value.strip().lower() in {"true", "1"}:
        return True
    if value.strip().lower() in {"false", "0"}:
        return False
    return None


def _parse_float(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        parsed = float(value)
    except ValueError:
        return None
    return parsed if math.isfinite(parsed) else None
