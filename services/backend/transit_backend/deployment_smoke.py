import argparse
import hashlib
import json
import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Literal
from urllib.parse import quote, urlparse
from zoneinfo import ZoneInfo

import httpx

from .release_contracts import (
    DATA_ENVIRONMENT_HEADER,
    OFFICIAL_DATA_ENVIRONMENT,
    PRODUCTION_SMOKE_VERSION,
)
from .release_readiness import configure_utf8_console

TransitProbeMode = Literal["bus", "rail"]
RouteProbeMode = Literal["walk", "bus", "rail", "light_rail"]
SMOKE_VERSION = PRODUCTION_SMOKE_VERSION
ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")


@dataclass(frozen=True)
class SmokeProbe:
    name: str
    latitude: float
    longitude: float
    radius_meters: int = 2500


@dataclass(frozen=True)
class RouteProbe:
    name: str
    origin_latitude: float
    origin_longitude: float
    destination_latitude: float
    destination_longitude: float
    required_mode: RouteProbeMode
    max_walking_meters: int = 800


DEFAULT_PROBES = (
    SmokeProbe("תל אביב — סבידור", 32.0834, 34.7982),
    SmokeProbe("ירושלים — התחנה המרכזית", 31.7891, 35.2030),
    SmokeProbe("חיפה — מרכזית המפרץ", 32.7938, 35.0370),
    SmokeProbe("באר שבע — תחנה מרכזית", 31.2436, 34.7982),
)

DEFAULT_ROUTE_PROBES = (
    RouteProbe("walk_tel_aviv", 32.0729, 34.7795, 32.0753, 34.7754, "walk", 1500),
    RouteProbe("bus_beer_sheva", 31.2436, 34.7982, 31.2690, 34.8070, "bus"),
    RouteProbe("rail_tel_aviv_haifa", 32.0834, 34.7982, 32.7932, 34.9578, "rail"),
    RouteProbe("jerusalem_lrt", 31.7888, 35.2026, 31.7808, 35.2231, "light_rail"),
    RouteProbe("tel_aviv_lrt", 32.0840, 34.7980, 32.0550, 34.7590, "light_rail"),
)


@dataclass(frozen=True)
class DeploymentSmokeReceipt:
    verified_at: datetime
    expires_at: datetime
    evidence_ref: str
    gtfs_sha256: str
    trip_id_map_sha256: str
    siri_checked_at: datetime
    service_alert_checked_at: datetime
    service_alert_feed_timestamp: datetime
    service_alert_payload_hash: str
    service_alert_count: int
    probe_count: int
    live_mode_counts: dict[str, int]
    route_probe_at: datetime
    route_probe_results: dict[str, str]

    def as_evidence(self) -> dict[str, object]:
        return {
            "status": "passed",
            "verifiedAt": self.verified_at.isoformat(),
            "expiresAt": self.expires_at.isoformat(),
            "evidenceRef": self.evidence_ref,
            "details": {
                "smokeVersion": SMOKE_VERSION,
                "dataEnvironment": OFFICIAL_DATA_ENVIRONMENT,
                "gtfsSha256": self.gtfs_sha256,
                "tripIdMapSha256": self.trip_id_map_sha256,
                "siriCheckedAt": self.siri_checked_at.isoformat(),
                "probeCount": self.probe_count,
                "liveModeCounts": self.live_mode_counts,
            },
        }

    def as_service_alert_evidence(self) -> dict[str, object]:
        return {
            "status": "passed",
            "verifiedAt": self.verified_at.isoformat(),
            "expiresAt": self.expires_at.isoformat(),
            "evidenceRef": self.evidence_ref.replace(
                "smoke/siri/", "smoke/service-alerts/", 1
            ),
            "details": {
                "smokeVersion": SMOKE_VERSION,
                "dataEnvironment": OFFICIAL_DATA_ENVIRONMENT,
                "checkedAt": self.service_alert_checked_at.isoformat(),
                "feedTimestamp": self.service_alert_feed_timestamp.isoformat(),
                "payloadHash": self.service_alert_payload_hash,
                "currentAlerts": self.service_alert_count,
            },
        }

    def as_otp_evidence(self) -> dict[str, object]:
        return {
            "status": "passed",
            "verifiedAt": self.verified_at.isoformat(),
            "expiresAt": self.expires_at.isoformat(),
            "evidenceRef": self.evidence_ref.replace("smoke/siri/", "smoke/otp/", 1),
            "details": {
                "smokeVersion": SMOKE_VERSION,
                "dataEnvironment": OFFICIAL_DATA_ENVIRONMENT,
                "gtfsSha256": self.gtfs_sha256,
                "tripIdMapSha256": self.trip_id_map_sha256,
                "routeProbeAt": self.route_probe_at.isoformat(),
                "routeProbeResults": self.route_probe_results,
            },
        }


class DeploymentSmokeError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def run_production_siri_smoke(
    base_url: str,
    *,
    probes: tuple[SmokeProbe, ...] = DEFAULT_PROBES,
    route_probes: tuple[RouteProbe, ...] = DEFAULT_ROUTE_PROBES,
    route_probe_at: datetime | None = None,
    now: datetime | None = None,
    timeout_seconds: float = 30,
    transport: httpx.BaseTransport | None = None,
) -> DeploymentSmokeReceipt:
    instant = _aware_utc(now or datetime.now(UTC))
    normalized_url = _production_base_url(base_url)
    if not probes:
        raise ValueError("נדרשת לפחות נקודת בדיקה ציבורית קבועה אחת")
    if not 1 <= len(probes) <= 20:
        raise ValueError("מספר נקודות הבדיקה חייב להיות בין 1 ל-20")
    if not 1 <= len(route_probes) <= 10:
        raise ValueError("מספר בדיקות המסלול חייב להיות בין 1 ל-10")
    if not 1 <= timeout_seconds <= 60:
        raise ValueError("זמן ההמתנה חייב להיות בין שנייה אחת ל-60 שניות")
    routing_instant = (
        _aware_utc(route_probe_at)
        if route_probe_at is not None
        else _next_israel_service_probe_time(instant)
    )

    with httpx.Client(
        base_url=normalized_url,
        timeout=timeout_seconds,
        follow_redirects=False,
        transport=transport,
        headers={"User-Agent": f"DerechReleaseSmoke/{SMOKE_VERSION}"},
    ) as client:
        health = _get_json(client, "/v1/health")
        _validate_health(health, now=instant)
        gtfs = _get_json(client, "/v1/meta/feeds/gtfs")
        gtfs_sha256, trip_id_map_sha256 = _validate_gtfs(gtfs, now=instant)
        capabilities = _get_json(client, "/v1/meta/capabilities")
        _validate_capabilities(capabilities)
        route_results = {
            probe.name: _validate_route_probe(
                _post_json(
                    client,
                    "/v1/navigation/plan",
                    json={
                        "origin": {
                            "latitude": probe.origin_latitude,
                            "longitude": probe.origin_longitude,
                        },
                        "destination": {
                            "latitude": probe.destination_latitude,
                            "longitude": probe.destination_longitude,
                        },
                        "departureAt": routing_instant.isoformat(),
                        "arriveBy": False,
                        "accessible": False,
                        "maxWalkingMeters": probe.max_walking_meters,
                        "preference": "recommended",
                    },
                ),
                probe,
            )
            for probe in route_probes
        }
        nearby_payloads = [
            _get_json(
                client,
                "/v1/nearby",
                params={
                    "latitude": probe.latitude,
                    "longitude": probe.longitude,
                    "radius_meters": probe.radius_meters,
                },
            )
            for probe in probes
        ]
        siri = _get_json(client, "/v1/meta/feeds/siri")
        siri_checked_at, maximum_age_seconds = _validate_siri(siri, now=instant)
        service_alerts = _get_json(client, "/v1/meta/feeds/service-alerts")
        (
            service_alert_checked_at,
            service_alert_feed_timestamp,
            service_alert_payload_hash,
            service_alert_count,
        ) = _validate_service_alerts(service_alerts, now=instant)
        counts, live_refs = _validate_live_modes(
            nearby_payloads,
            now=instant,
            maximum_age_seconds=maximum_age_seconds,
        )
        exact_reference = min(live_refs)
        exact_payload = _get_json(
            client,
            f"/v1/journey-points/{quote(exact_reference, safe='')}",
        )
        _validate_exact_journey_point(exact_payload, exact_reference)
    digest_payload = json.dumps(
        {
            "version": SMOKE_VERSION,
            "dataEnvironment": OFFICIAL_DATA_ENVIRONMENT,
            "verifiedAt": instant.isoformat(),
            "gtfsSha256": gtfs_sha256,
            "tripIdMapSha256": trip_id_map_sha256,
            "siriCheckedAt": siri_checked_at.isoformat(),
            "serviceAlertCheckedAt": service_alert_checked_at.isoformat(),
            "serviceAlertFeedTimestamp": service_alert_feed_timestamp.isoformat(),
            "serviceAlertPayloadHash": service_alert_payload_hash,
            "serviceAlertCount": service_alert_count,
            "routeProbeAt": routing_instant.isoformat(),
            "routeProbeResults": route_results,
            "liveModeCounts": counts,
            "liveRefs": sorted(live_refs),
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    digest = hashlib.sha256(digest_payload).hexdigest()[:16]
    reference_time = instant.strftime("%Y%m%dT%H%M%SZ")
    return DeploymentSmokeReceipt(
        verified_at=instant,
        expires_at=instant + timedelta(days=7),
        evidence_ref=f"smoke/siri/{reference_time}-{digest}",
        gtfs_sha256=gtfs_sha256,
        trip_id_map_sha256=trip_id_map_sha256,
        siri_checked_at=siri_checked_at,
        service_alert_checked_at=service_alert_checked_at,
        service_alert_feed_timestamp=service_alert_feed_timestamp,
        service_alert_payload_hash=service_alert_payload_hash,
        service_alert_count=service_alert_count,
        probe_count=len(probes),
        live_mode_counts=counts,
        route_probe_at=routing_instant,
        route_probe_results=route_results,
    )


def write_siri_evidence(path: str | Path, receipt: DeploymentSmokeReceipt) -> None:
    destination = Path(path)
    if destination.exists():
        try:
            payload = json.loads(destination.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            raise DeploymentSmokeError(
                "evidence_invalid",
                "קובץ קבלות האימות הקיים אינו תקין ולכן לא שונה.",
            ) from error
        if (
            not isinstance(payload, dict)
            or payload.get("schemaVersion") != 1
            or not isinstance(payload.get("checks"), dict)
        ):
            raise DeploymentSmokeError(
                "evidence_invalid",
                "קובץ קבלות האימות הקיים אינו תקין ולכן לא שונה.",
            )
    else:
        payload = {"schemaVersion": 1, "checks": {}}

    checks = payload["checks"]
    assert isinstance(checks, dict)
    checks["siri_authorized_live"] = receipt.as_evidence()
    checks["service_alerts_authorized_feed"] = receipt.as_service_alert_evidence()
    checks["otp_national_graph"] = receipt.as_otp_evidence()
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.{os.getpid()}.tmp")
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(destination)
    except OSError as error:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise DeploymentSmokeError(
            "evidence_write_failed",
            "לא ניתן היה לשמור את קבלת האימות באופן אטומי.",
        ) from error


def main(argv: list[str] | None = None) -> int:
    configure_utf8_console()
    parser = argparse.ArgumentParser(
        description="בדיקת smoke לשרת דרך שיוצרת קבלת SIRI רק מנתוני production חיים",
    )
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--probe",
        action="append",
        type=_parse_probe,
        help="נקודה נוספת בפורמט name,latitude,longitude[,radius]",
    )
    parser.add_argument("--timeout-seconds", type=float, default=30)
    parser.add_argument(
        "--route-probe-at",
        type=_parse_probe_time,
        help="זמן ISO מפורש לבדיקות OTP; ברירת המחדל היא בוקר השירות הישראלי הבא",
    )
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)
    probes = tuple(args.probe) if args.probe else DEFAULT_PROBES
    try:
        receipt = run_production_siri_smoke(
            args.base_url,
            probes=probes,
            route_probe_at=args.route_probe_at,
            timeout_seconds=args.timeout_seconds,
        )
        write_siri_evidence(args.output, receipt)
    except (DeploymentSmokeError, ValueError) as error:
        code = error.code if isinstance(error, DeploymentSmokeError) else "invalid_input"
        if args.as_json:
            print(
                json.dumps(
                    {"status": "failed", "code": code, "message": str(error)},
                    ensure_ascii=False,
                )
            )
        else:
            print(f"[✗] {error}")
        return 1

    result = {
        "status": "passed",
        "evidenceRef": receipt.evidence_ref,
        "verifiedAt": receipt.verified_at.isoformat(),
        "expiresAt": receipt.expires_at.isoformat(),
        "probeCount": receipt.probe_count,
        "liveModeCounts": receipt.live_mode_counts,
        "routeProbeAt": receipt.route_probe_at.isoformat(),
        "routeProbeResults": receipt.route_probe_results,
    }
    if args.as_json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(
            "[✓] SIRI אומת מול אוטובוסים ורכבת ישראל; "
            f"הקבלה תקפה עד {receipt.expires_at.isoformat()}."
        )
    return 0


def _get_json(
    client: httpx.Client,
    path: str,
    *,
    params: dict[str, object] | None = None,
) -> object:
    return _request_json(client, "GET", path, params=params)


def _post_json(
    client: httpx.Client,
    path: str,
    *,
    json: dict[str, object],
) -> object:
    return _request_json(client, "POST", path, json=json)


def _request_json(
    client: httpx.Client,
    method: str,
    path: str,
    **kwargs: object,
) -> object:
    try:
        response = client.request(method, path, **kwargs)
    except httpx.HTTPError as error:
        raise DeploymentSmokeError(
            "transport_failed",
            "לא ניתן היה להגיע לשרת ה-production.",
        ) from error
    if response.status_code != 200:
        raise DeploymentSmokeError(
            "unexpected_http_status",
            "אחת מבדיקות השרת לא החזירה תשובת 200 תקינה.",
        )
    if response.headers.get(DATA_ENVIRONMENT_HEADER) != OFFICIAL_DATA_ENVIRONMENT:
        raise DeploymentSmokeError(
            "data_environment_unverified",
            "השרת לא החזיר קבלה מפורשת של סביבת נתונים רשמית.",
        )
    try:
        return response.json()
    except ValueError as error:
        raise DeploymentSmokeError(
            "invalid_json",
            "אחת מבדיקות השרת החזירה תוכן שאינו JSON תקין.",
        ) from error


def _validate_route_probe(payload: object, probe: RouteProbe) -> str:
    if not isinstance(payload, dict) or payload.get("sourceHealth") != "healthy":
        raise _route_probe_error()
    itineraries = payload.get("itineraries")
    if not isinstance(itineraries, list) or not 1 <= len(itineraries) <= 5:
        raise _route_probe_error()

    for itinerary in itineraries:
        if not isinstance(itinerary, dict):
            continue
        departure_at = _parse_timestamp(itinerary.get("departureAt"))
        arrival_at = _parse_timestamp(itinerary.get("arrivalAt"))
        duration = itinerary.get("durationMinutes")
        legs = itinerary.get("legs")
        if (
            departure_at is None
            or arrival_at is None
            or arrival_at <= departure_at
            or not _is_number(duration)
            or duration <= 0
            or not isinstance(legs, list)
            or not legs
        ):
            continue
        matching_legs = [
            leg
            for leg in legs
            if isinstance(leg, dict) and leg.get("mode") == probe.required_mode
        ]
        if not matching_legs:
            continue
        if probe.required_mode == "walk" or any(
            isinstance(leg.get("journeyPointId"), str)
            and bool(leg["journeyPointId"].strip())
            for leg in matching_legs
        ):
            return probe.required_mode
    raise _route_probe_error()


def _route_probe_error() -> DeploymentSmokeError:
    return DeploymentSmokeError(
        "route_probe_failed",
        "בדיקת הניווט לא החזירה מסלול תקין במצב התחבורה הנדרש.",
    )


def _validate_health(payload: object, *, now: datetime) -> None:
    if not isinstance(payload, dict):
        raise _contract_error()
    required_true = (
        "gtfsConfigured",
        "siriConfigured",
        "siriEnabled",
        "siriRawAuditEncrypted",
        "serviceAlertsEnabled",
        "serviceAlertsConfigured",
        "otpConfigured",
        "scheduleIndexConfigured",
    )
    generated_at = _parse_timestamp(payload.get("generatedAt"))
    valid = (
        payload.get("status") == "ok"
        and payload.get("environment") == "production"
        and payload.get("fixtureMode") is False
        and all(payload.get(field) is True for field in required_true)
        and _fresh(generated_at, now=now, maximum_age_seconds=120)
    )
    if not valid:
        raise DeploymentSmokeError(
            "production_health_failed",
            "השרת אינו מצהיר על production מלא ללא fixture ועם GTFS, OTP, SIRI והתראות רשמיות פעילים.",
        )


def _validate_gtfs(payload: object, *, now: datetime) -> tuple[str, str]:
    if not isinstance(payload, dict):
        raise _contract_error()
    fetched_at = _parse_timestamp(payload.get("fetchedAt"))
    sha256 = payload.get("sha256")
    counts = ("agencies", "routes", "stops", "trips", "stopTimes")
    route_types = payload.get("routeTypes")
    trip_id_map_fetched_at = _parse_timestamp(payload.get("tripIdMapFetchedAt"))
    trip_id_map_sha256 = payload.get("tripIdMapSha256")
    valid = (
        payload.get("available") is True
        and isinstance(sha256, str)
        and bool(re.fullmatch(r"[0-9a-f]{64}", sha256))
        and all(_is_positive_int(payload.get(field)) for field in counts)
        and isinstance(route_types, dict)
        and all(_is_positive_int(route_types.get(mode)) for mode in ("0", "2", "3"))
        and _fresh(fetched_at, now=now, maximum_age_seconds=72 * 3600)
        and payload.get("tripIdMapAvailable") is True
        and isinstance(trip_id_map_sha256, str)
        and bool(re.fullmatch(r"[0-9a-f]{64}", trip_id_map_sha256))
        and _is_positive_int(payload.get("tripIdMapRecords"))
        and _is_positive_int(payload.get("siriTripMappings"))
        and payload.get("tripIdMapIndexed") is True
        and _fresh(trip_id_map_fetched_at, now=now, maximum_age_seconds=72 * 3600)
    )
    if not valid:
        raise DeploymentSmokeError(
            "gtfs_not_current",
            "גרסת GTFS הארצית חסרה, ישנה או אינה כוללת אוטובוס, רכבת ורכבת קלה.",
        )
    return sha256, trip_id_map_sha256


def _validate_capabilities(payload: object) -> None:
    if not isinstance(payload, list) or not all(isinstance(item, dict) for item in payload):
        raise _contract_error()
    sources = {item.get("sourceId"): item for item in payload}
    bus = sources.get("mot-bus")
    rail = sources.get("israel-rail")
    light_rails = (sources.get("jerusalem-lrt"), sources.get("tel-aviv-lrt"))
    official_live_ok = all(
        source
        and source.get("feedHealth") == "healthy"
        and source.get("schedules") is True
        and source.get("positions") is True
        and source.get("tripUpdates") is True
        for source in (bus, rail)
    )
    light_rail_ok = all(
        source
        and source.get("schedules") is True
        and source.get("feedHealth") in {"healthy", "unsupported"}
        for source in light_rails
    )
    service_alerts_ok = all(
        source
        and source.get("serviceAlertsHealth") == "healthy"
        and source.get("cancellations") is True
        for source in (bus, rail, *light_rails)
    )
    if not official_live_ok or not light_rail_ok or not service_alerts_ok:
        raise DeploymentSmokeError(
            "capabilities_failed",
            "חוזה המקורות אינו מכסה אוטובוסים, רכבת ישראל ושתי מערכות הרכבת הקלה באופן כנה.",
        )


def _validate_siri(payload: object, *, now: datetime) -> tuple[datetime, float]:
    if not isinstance(payload, dict):
        raise _contract_error()
    checked_at = _parse_timestamp(payload.get("checkedAt"))
    maximum_age = payload.get("maxSourceAgeSeconds")
    valid_age = _is_number(maximum_age) and 30 <= maximum_age <= 300
    retention_days = payload.get("rawRetentionDays")
    minimum_interval = payload.get("minimumRequestIntervalSeconds")
    valid = (
        payload.get("enabled") is True
        and payload.get("configured") is True
        and payload.get("health") == "healthy"
        and payload.get("errorCode") is None
        and payload.get("rawAuditEncrypted") is True
        and _is_positive_int(retention_days)
        and retention_days <= 30
        and _is_number(minimum_interval)
        and minimum_interval >= 1
        and valid_age
        and _fresh(
            checked_at,
            now=now,
            maximum_age_seconds=float(maximum_age) + 30 if valid_age else 0,
        )
    )
    if not valid or checked_at is None or not _is_number(maximum_age):
        raise DeploymentSmokeError(
            "siri_health_failed",
            "SIRI אינו בריא, טרי, מוצפן או עומד במדיניות השמירה והקצב.",
        )
    return checked_at, float(maximum_age)


def _validate_service_alerts(
    payload: object,
    *,
    now: datetime,
) -> tuple[datetime, datetime, str, int]:
    if not isinstance(payload, dict):
        raise _contract_error()
    checked_at = _parse_timestamp(payload.get("checkedAt"))
    feed_timestamp = _parse_timestamp(payload.get("feedTimestamp"))
    payload_hash = payload.get("payloadHash")
    current_alerts = payload.get("currentAlerts")
    minimum_interval = payload.get("minimumRequestIntervalSeconds")
    maximum_age = payload.get("maxSourceAgeSeconds")
    retention_days = payload.get("retentionDays")
    valid_limits = (
        _is_number(minimum_interval)
        and 300 <= minimum_interval <= 3600
        and _is_number(maximum_age)
        and 300 <= maximum_age <= 1800
        and _is_positive_int(retention_days)
        and 30 <= retention_days <= 730
    )
    freshness_limit = float(maximum_age) + 30 if _is_number(maximum_age) else 0
    check_limit = (
        max(float(minimum_interval), float(maximum_age)) + 90
        if _is_number(minimum_interval) and _is_number(maximum_age)
        else 0
    )
    valid = (
        payload.get("enabled") is True
        and payload.get("configured") is True
        and payload.get("health") == "healthy"
        and payload.get("errorCode") is None
        and isinstance(payload_hash, str)
        and bool(re.fullmatch(r"[0-9a-f]{64}", payload_hash))
        and _is_nonnegative_int(current_alerts)
        and valid_limits
        and _fresh(feed_timestamp, now=now, maximum_age_seconds=freshness_limit)
        and _fresh(checked_at, now=now, maximum_age_seconds=check_limit)
    )
    if (
        not valid
        or checked_at is None
        or feed_timestamp is None
        or not isinstance(payload_hash, str)
        or not isinstance(current_alerts, int)
    ):
        raise DeploymentSmokeError(
            "service_alert_health_failed",
            "חבילת התראות השירות הרשמית אינה בריאה, טרייה או עומדת במדיניות FULL_DATASET והקצב.",
        )
    return checked_at, feed_timestamp, payload_hash, current_alerts


def _validate_live_modes(
    payloads: list[object],
    *,
    now: datetime,
    maximum_age_seconds: float,
) -> tuple[dict[str, int], set[str]]:
    counts = {"bus": 0, "rail": 0}
    refs: set[str] = set()
    for payload in payloads:
        if not isinstance(payload, list):
            raise _contract_error()
        for point in payload:
            if not isinstance(point, dict) or not isinstance(point.get("arrivals"), list):
                raise _contract_error()
            for arrival in point["arrivals"]:
                if not isinstance(arrival, dict) or arrival.get("mode") not in counts:
                    continue
                observed_at = _parse_timestamp(arrival.get("observedAt"))
                reference = arrival.get("journeyPointId")
                if (
                    arrival.get("status") == "live"
                    and arrival.get("feedHealth") == "healthy"
                    and isinstance(reference, str)
                    and reference
                    and _fresh(
                        observed_at,
                        now=now,
                        maximum_age_seconds=maximum_age_seconds + 30,
                    )
                    and reference not in refs
                ):
                    refs.add(reference)
                    counts[arrival["mode"]] += 1
    missing = [mode for mode, count in counts.items() if count == 0]
    if missing:
        raise DeploymentSmokeError(
            "live_modes_missing",
            "לא נמצאה תצפית SIRI טרייה גם לאוטובוס וגם לרכבת ישראל בנקודות הבדיקה.",
        )
    return counts, refs


def _validate_exact_journey_point(payload: object, expected_reference: str) -> None:
    if not isinstance(payload, dict):
        raise _contract_error()
    point = payload.get("point")
    arrival = payload.get("arrival")
    coordinate = point.get("coordinate") if isinstance(point, dict) else None
    valid = (
        isinstance(point, dict)
        and isinstance(arrival, dict)
        and isinstance(point.get("id"), str)
        and bool(point.get("id"))
        and isinstance(point.get("name"), str)
        and bool(point.get("name"))
        and point.get("kind") in {"stop", "station"}
        and isinstance(coordinate, dict)
        and _is_number(coordinate.get("latitude"))
        and _is_number(coordinate.get("longitude"))
        and 29 <= coordinate["latitude"] <= 34
        and 34 <= coordinate["longitude"] <= 36
        and arrival.get("journeyPointId") == expected_reference
        and arrival.get("mode") in {"bus", "rail", "light_rail"}
        and isinstance(arrival.get("line"), str)
        and bool(arrival.get("line"))
        and isinstance(arrival.get("destination"), str)
        and bool(arrival.get("destination"))
        and _parse_timestamp(arrival.get("scheduledAt")) is not None
    )
    serialized_keys = set(_nested_keys(payload))
    forbidden = {
        "actor",
        "distanceMeters",
        "horizontalAccuracyMeters",
        "passenger",
        "proximityBucket",
    }
    if not valid or serialized_keys & forbidden:
        raise DeploymentSmokeError(
            "journey_point_failed",
            "השרת לא החזיר יעד דיווח רשמי, מדויק ונטול נתוני נוסע.",
        )


def _nested_keys(value: object):
    if isinstance(value, dict):
        for key, nested in value.items():
            yield str(key)
            yield from _nested_keys(nested)
    elif isinstance(value, list):
        for nested in value:
            yield from _nested_keys(nested)


def _parse_probe(value: str) -> SmokeProbe:
    parts = [part.strip() for part in value.split(",")]
    if len(parts) not in {3, 4} or not parts[0]:
        raise argparse.ArgumentTypeError("נדרש name,latitude,longitude[,radius]")
    try:
        latitude = float(parts[1])
        longitude = float(parts[2])
        radius = int(parts[3]) if len(parts) == 4 else 2500
    except ValueError as error:
        raise argparse.ArgumentTypeError("קואורדינטות הבדיקה אינן תקינות") from error
    if not 29 <= latitude <= 34 or not 34 <= longitude <= 36 or not 100 <= radius <= 5000:
        raise argparse.ArgumentTypeError("נקודת הבדיקה חייבת להיות בישראל וברדיוס 100–5000 מטר")
    return SmokeProbe(parts[0], latitude, longitude, radius)


def _parse_probe_time(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            "זמן בדיקת המסלול חייב להיות חותמת ISO תקינה עם אזור זמן"
        ) from error
    if parsed.tzinfo is None:
        raise argparse.ArgumentTypeError(
            "זמן בדיקת המסלול חייב לכלול אזור זמן"
        )
    return parsed.astimezone(UTC)


def _next_israel_service_probe_time(now: datetime) -> datetime:
    local_now = _aware_utc(now).astimezone(ISRAEL_TZ)
    earliest = local_now + timedelta(minutes=30)
    for offset in range(8):
        candidate_date = local_now.date() + timedelta(days=offset)
        if candidate_date.weekday() not in {0, 1, 2, 3, 6}:
            continue
        candidate = datetime.combine(
            candidate_date,
            time(hour=9, minute=30),
            tzinfo=ISRAEL_TZ,
        )
        if candidate > earliest:
            return candidate.astimezone(UTC)
    raise RuntimeError("לא נמצא בוקר שירות ישראלי מתאים לבדיקת המסלול")


def _production_base_url(value: str) -> str:
    parsed = urlparse(value.strip())
    if (
        parsed.scheme != "https"
        or not parsed.netloc
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("כתובת שרת ה-production חייבת להיות HTTPS וללא פרטי גישה או פרמטרים")
    return value.strip().rstrip("/")


def _parse_timestamp(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


def _fresh(
    value: datetime | None,
    *,
    now: datetime,
    maximum_age_seconds: float,
) -> bool:
    if value is None:
        return False
    age = (now - value).total_seconds()
    return -30 <= age <= maximum_age_seconds


def _contract_error() -> DeploymentSmokeError:
    return DeploymentSmokeError(
        "contract_failed",
        "אחת מתשובות השרת אינה תואמת לחוזה ה-API המצופה.",
    )


def _is_positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _is_nonnegative_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("חותמת הזמן חייבת לכלול אזור זמן")
    return value.astimezone(UTC)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
