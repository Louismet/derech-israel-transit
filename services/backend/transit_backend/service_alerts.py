import asyncio
import hashlib
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal, Protocol
from urllib.parse import urlparse

import httpx
from google.protobuf.message import DecodeError
from google.transit import gtfs_realtime_pb2

logger = logging.getLogger(__name__)

MAX_PAYLOAD_BYTES = 10 * 1024 * 1024
MAX_ALERTS = 100_000
MAX_PERIODS_PER_ALERT = 64
MAX_SELECTORS_PER_ALERT = 256
MAX_EXTENSION_COMMANDS_PER_ALERT = 256
IDENTIFIER_PATTERN = re.compile(r"^[^\x00-\x1f\x7f]{1,128}$")
TRIP_TIME_PATTERN = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d$")

AlertHealth = Literal["healthy", "delayed", "outage"]


class ServiceAlertError(RuntimeError):
    pass


class ServiceAlertTransportError(ServiceAlertError):
    pass


class ServiceAlertProtocolError(ServiceAlertError):
    pass


@dataclass(frozen=True)
class ServiceAlertPeriod:
    start_at: datetime
    end_at: datetime


@dataclass(frozen=True)
class ServiceAlertSelector:
    agency_id: str | None = None
    route_id: str | None = None
    stop_id: str | None = None
    trip_id: str | None = None
    trip_route_id: str | None = None
    trip_relationship: str | None = None
    trip_start_time: str | None = None


@dataclass(frozen=True)
class ServiceAlert:
    alert_id: str
    cause: str
    effect: str
    header_he: str
    description_he: str
    url_he: str | None
    periods: tuple[ServiceAlertPeriod, ...]
    selectors: tuple[ServiceAlertSelector, ...]
    extension_commands: tuple[str, ...] = ()


@dataclass(frozen=True)
class ServiceAlertSnapshot:
    feed_timestamp: datetime
    received_at: datetime
    payload_hash: str
    alerts: tuple[ServiceAlert, ...]
    raw_payload: bytes = field(repr=False, compare=False)


@dataclass(frozen=True)
class ServiceAlertResult:
    health: AlertHealth
    snapshot: ServiceAlertSnapshot | None
    cached: bool
    error_code: str | None = None


class ServiceAlertSnapshotSink(Protocol):
    def save(self, snapshot: ServiceAlertSnapshot, health: AlertHealth) -> None: ...

    def record_failure(self, error_code: str, checked_at: datetime) -> None: ...


class ServiceAlertsClient:
    def __init__(
        self,
        endpoint: str,
        *,
        timeout_seconds: float = 20,
        client: httpx.AsyncClient | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        parsed = urlparse(endpoint)
        if (
            parsed.scheme != "https"
            or not parsed.netloc
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("Service Alerts endpoint must be a credential-free HTTPS URL")
        self.endpoint = endpoint
        self.timeout_seconds = timeout_seconds
        self.client = client
        self.clock = clock or (lambda: datetime.now(UTC))

    async def fetch(self) -> ServiceAlertSnapshot:
        owns_client = self.client is None
        http = self.client or httpx.AsyncClient(
            timeout=self.timeout_seconds,
            follow_redirects=False,
        )
        try:
            try:
                response = await http.get(
                    self.endpoint,
                    headers={
                        "Accept": "application/x-protobuf, application/octet-stream",
                        "Accept-Encoding": "gzip",
                    },
                )
                response.raise_for_status()
            except httpx.HTTPError as error:
                raise ServiceAlertTransportError(
                    "Service Alerts transport request failed"
                ) from error
            if len(response.content) > MAX_PAYLOAD_BYTES:
                raise ServiceAlertProtocolError("Service Alerts payload exceeds size limit")
            return parse_service_alerts(
                response.content,
                received_at=_aware_utc(self.clock()),
            )
        finally:
            if owns_client:
                await http.aclose()


class ServiceAlertsGateway:
    def __init__(
        self,
        client: ServiceAlertsClient,
        *,
        sink: ServiceAlertSnapshotSink | None = None,
        minimum_request_interval_seconds: float = 300,
        maximum_source_age_seconds: float = 600,
        clock: Callable[[], datetime] | None = None,
        monotonic: Callable[[], float] | None = None,
    ) -> None:
        if minimum_request_interval_seconds < 300:
            raise ValueError("Service Alerts may not be requested more than 12 times per hour")
        self.client = client
        self.sink = sink
        self.minimum_request_interval_seconds = minimum_request_interval_seconds
        self.maximum_source_age_seconds = maximum_source_age_seconds
        self.clock = clock or (lambda: datetime.now(UTC))
        self.monotonic = monotonic or time.monotonic
        self._last_request_at: float | None = None
        self._latest_result: ServiceAlertResult | None = None
        self._lock = asyncio.Lock()

    async def get(self) -> ServiceAlertResult:
        if cached := self._cached_before_next_request():
            return cached
        async with self._lock:
            if cached := self._cached_before_next_request():
                return cached
            self._last_request_at = self.monotonic()
            try:
                snapshot = await self.client.fetch()
            except ServiceAlertError as error:
                checked_at = _aware_utc(self.clock())
                code = type(error).__name__
                result = ServiceAlertResult(
                    health="outage",
                    snapshot=None,
                    cached=False,
                    error_code=code,
                )
                self._latest_result = result
                if self.sink:
                    try:
                        await asyncio.to_thread(self.sink.record_failure, code, checked_at)
                    except Exception:  # pragma: no cover - defensive audit isolation
                        logger.exception("Could not persist Service Alerts source failure")
                return result

            age_seconds = (
                _aware_utc(self.clock()) - snapshot.feed_timestamp
            ).total_seconds()
            health: AlertHealth = (
                "healthy"
                if -60 <= age_seconds <= self.maximum_source_age_seconds
                else "delayed"
            )
            result = ServiceAlertResult(health=health, snapshot=snapshot, cached=False)
            self._latest_result = result
            if self.sink:
                try:
                    await asyncio.to_thread(self.sink.save, snapshot, health)
                except Exception:  # pragma: no cover - defensive audit isolation
                    logger.exception("Could not persist Service Alerts snapshot")
            return result

    def _cached_before_next_request(self) -> ServiceAlertResult | None:
        if self._last_request_at is None or self._latest_result is None:
            return None
        elapsed = self.monotonic() - self._last_request_at
        if elapsed >= self.minimum_request_interval_seconds:
            return None
        return ServiceAlertResult(
            health=self._latest_result.health,
            snapshot=self._latest_result.snapshot,
            cached=True,
            error_code=self._latest_result.error_code,
        )


def parse_service_alerts(
    payload: bytes,
    *,
    received_at: datetime | None = None,
) -> ServiceAlertSnapshot:
    if not payload:
        raise ServiceAlertProtocolError("Service Alerts payload is empty")
    if len(payload) > MAX_PAYLOAD_BYTES:
        raise ServiceAlertProtocolError("Service Alerts payload exceeds size limit")
    message = gtfs_realtime_pb2.FeedMessage()
    try:
        message.ParseFromString(payload)
    except DecodeError as error:
        raise ServiceAlertProtocolError("Service Alerts payload is not valid Protobuf") from error
    if not message.IsInitialized():
        raise ServiceAlertProtocolError("Service Alerts payload is missing required fields")
    if message.header.gtfs_realtime_version != "2.0":
        raise ServiceAlertProtocolError("Service Alerts feed must use GTFS-Realtime 2.0")
    if message.header.incrementality != gtfs_realtime_pb2.FeedHeader.FULL_DATASET:
        raise ServiceAlertProtocolError("Service Alerts feed must be a full dataset")
    if not message.header.HasField("timestamp") or message.header.timestamp <= 0:
        raise ServiceAlertProtocolError("Service Alerts feed timestamp is missing")
    if len(message.entity) > MAX_ALERTS:
        raise ServiceAlertProtocolError("Service Alerts feed contains too many entities")

    alert_ids: set[str] = set()
    alerts: list[ServiceAlert] = []
    for entity in message.entity:
        alert_id = _identifier(entity.id, field_name="alert ID")
        if alert_id in alert_ids:
            raise ServiceAlertProtocolError("Service Alerts feed contains duplicate IDs")
        alert_ids.add(alert_id)
        if entity.is_deleted or not entity.HasField("alert"):
            raise ServiceAlertProtocolError(
                "Service Alerts full dataset contains a deleted or non-alert entity"
            )
        alerts.append(_normalize_alert(alert_id, entity.alert))

    try:
        feed_timestamp = datetime.fromtimestamp(message.header.timestamp, UTC)
    except (OverflowError, OSError, ValueError) as error:
        raise ServiceAlertProtocolError("Service Alerts feed timestamp is invalid") from error
    return ServiceAlertSnapshot(
        feed_timestamp=feed_timestamp,
        received_at=_aware_utc(received_at or datetime.now(UTC)),
        payload_hash=hashlib.sha256(payload).hexdigest(),
        alerts=tuple(alerts),
        raw_payload=payload,
    )


def _normalize_alert(alert_id: str, value: gtfs_realtime_pb2.Alert) -> ServiceAlert:
    if not 1 <= len(value.active_period) <= MAX_PERIODS_PER_ALERT:
        raise ServiceAlertProtocolError("Service Alert has an invalid active period count")
    periods = tuple(_normalize_period(period) for period in value.active_period)
    if not 1 <= len(value.informed_entity) <= MAX_SELECTORS_PER_ALERT:
        raise ServiceAlertProtocolError("Service Alert has an invalid selector count")
    selectors = tuple(_normalize_selector(selector) for selector in value.informed_entity)
    header_he = _required_translation(value.header_text, "he", maximum_length=160)
    description_he = _required_translation(
        value.description_text,
        "he",
        maximum_length=2000,
    )
    return ServiceAlert(
        alert_id=alert_id,
        cause=gtfs_realtime_pb2.Alert.Cause.Name(value.cause),
        effect=gtfs_realtime_pb2.Alert.Effect.Name(value.effect),
        header_he=header_he,
        description_he=description_he,
        url_he=_optional_url(value.url, "he"),
        periods=periods,
        selectors=selectors,
        extension_commands=_extension_commands(value.description_text),
    )


def _normalize_period(value: gtfs_realtime_pb2.TimeRange) -> ServiceAlertPeriod:
    if not value.HasField("start") or not value.HasField("end"):
        raise ServiceAlertProtocolError("Service Alert period must include start and end")
    try:
        start = datetime.fromtimestamp(value.start, UTC)
        end = datetime.fromtimestamp(value.end, UTC)
    except (OverflowError, OSError, ValueError) as error:
        raise ServiceAlertProtocolError("Service Alert period is invalid") from error
    if end <= start:
        raise ServiceAlertProtocolError("Service Alert period end must follow start")
    return ServiceAlertPeriod(start_at=start, end_at=end)


def _normalize_selector(
    value: gtfs_realtime_pb2.EntitySelector,
) -> ServiceAlertSelector:
    agency_id = _optional_identifier(value.agency_id, "agency ID")
    route_id = _optional_identifier(value.route_id, "route ID")
    stop_id = _optional_identifier(value.stop_id, "stop ID")
    trip_id: str | None = None
    trip_route_id: str | None = None
    relationship: str | None = None
    start_time: str | None = None
    if value.HasField("trip"):
        trip_id = _optional_identifier(value.trip.trip_id, "trip ID")
        trip_route_id = _optional_identifier(value.trip.route_id, "trip route ID")
        if value.trip.HasField("schedule_relationship"):
            relationship = gtfs_realtime_pb2.TripDescriptor.ScheduleRelationship.Name(
                value.trip.schedule_relationship
            )
            if relationship not in {"ADDED", "CANCELED"}:
                raise ServiceAlertProtocolError(
                    "Service Alert trip relationship must be ADDED or CANCELED"
                )
        start_time = value.trip.start_time.strip() or None
        if start_time and not TRIP_TIME_PATTERN.fullmatch(start_time):
            raise ServiceAlertProtocolError("Service Alert trip start time is invalid")
        if value.trip.start_date:
            raise ServiceAlertProtocolError("Service Alert trip start date must be omitted")
        if relationship == "CANCELED" and (not trip_id or not trip_route_id):
            raise ServiceAlertProtocolError(
                "Canceled Service Alert trip requires TripIdToDate ID and route"
            )
        if relationship == "ADDED" and (
            trip_id != "0" or not trip_route_id or not start_time
        ):
            raise ServiceAlertProtocolError(
                "Added Service Alert trip requires ID 0, route and start time"
            )
    if not any((agency_id, route_id, stop_id, trip_id, trip_route_id)):
        raise ServiceAlertProtocolError("Service Alert selector is empty")
    return ServiceAlertSelector(
        agency_id=agency_id,
        route_id=route_id,
        stop_id=stop_id,
        trip_id=trip_id,
        trip_route_id=trip_route_id,
        trip_relationship=relationship,
        trip_start_time=start_time,
    )


def _required_translation(value: object, language: str, *, maximum_length: int) -> str:
    text = _translation(value, language)
    if not text or len(text) > maximum_length:
        raise ServiceAlertProtocolError(
            f"Service Alert {language} text is missing or too long"
        )
    return text


def _optional_url(value: object, language: str) -> str | None:
    text = _translation(value, language)
    if not text:
        return None
    parsed = urlparse(text)
    if len(text) > 2048 or parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ServiceAlertProtocolError("Service Alert URL is invalid")
    return text


def _translation(value: object, language: str) -> str | None:
    for item in getattr(value, "translation", ()):
        if item.language == language:
            return item.text.strip() or None
    return None


def _extension_commands(value: object) -> tuple[str, ...]:
    commands: list[str] = []
    for item in getattr(value, "translation", ()):
        if item.language != "oar":
            continue
        for command in item.text.split(";"):
            normalized = command.strip()
            if not normalized:
                continue
            if any(character.isspace() for character in normalized) or len(normalized) > 4096:
                raise ServiceAlertProtocolError("Service Alert extension command is invalid")
            commands.append(normalized)
            if len(commands) > MAX_EXTENSION_COMMANDS_PER_ALERT:
                raise ServiceAlertProtocolError(
                    "Service Alert contains too many extension commands"
                )
    return tuple(commands)


def _identifier(value: str, *, field_name: str) -> str:
    normalized = value.strip()
    if not IDENTIFIER_PATTERN.fullmatch(normalized):
        raise ServiceAlertProtocolError(f"Service Alert {field_name} is invalid")
    return normalized


def _optional_identifier(value: str, field_name: str) -> str | None:
    return _identifier(value, field_name=field_name) if value.strip() else None


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("Service Alerts clocks must be timezone-aware")
    return value.astimezone(UTC)
