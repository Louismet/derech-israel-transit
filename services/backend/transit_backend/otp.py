import math
from collections.abc import Callable
from datetime import date, datetime
from itertools import pairwise
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from .models import NavigationPlanRequest

ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")

PLAN_QUERY = """
query DerechPlan {
  planConnection(
    first: 8
    origin: { location: { coordinate: { latitude: %(origin_lat).7f, longitude: %(origin_lon).7f } } }
    destination: { location: { coordinate: { latitude: %(destination_lat).7f, longitude: %(destination_lon).7f } } }
    dateTime: { %(date_time_field)s: "%(departure)s" }
    locale: "he"
    modes: {
      direct: [WALK]
      transit: { transit: [{ mode: BUS }, { mode: RAIL }, { mode: TRAM }, { mode: SUBWAY }] }
    }
    preferences: {
      accessibility: { wheelchair: { enabled: %(wheelchair_enabled)s } }
      transit: { transfer: { slack: "%(transfer_slack)s" } }
    }
  ) {
    edges {
      node {
        start
        end
        accessibilityScore
        generalizedCost
        numberOfTransfers
        walkDistance
        legs {
          mode
          duration
          distance
          headsign
          realTime
          realtimeState
          interlineWithPreviousLeg
          serviceDate
          trip { gtfsId }
          from {
            name
            lat
            lon
            departure { scheduledTime estimated { time delay } }
            stop { gtfsId platformCode }
          }
          to {
            name
            lat
            lon
            arrival { scheduledTime estimated { time delay } }
            stop { platformCode }
          }
          route { gtfsId shortName longName color mode }
          legGeometry { points }
          steps { distance streetName relativeDirection absoluteDirection lat lon }
          stopCalls {
            stopLocation {
              ... on Stop { gtfsId name platformCode }
            }
          }
        }
      }
    }
  }
}
"""

JourneyPointResolver = Callable[[str, str, date, datetime], str | None]


class OtpPlanError(RuntimeError):
    def __init__(self, message: str, *, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


class OtpClient:
    def __init__(
        self,
        endpoint: str,
        *,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.endpoint = endpoint
        self.client = client

    async def plan(
        self,
        request: NavigationPlanRequest,
        *,
        journey_point_resolver: JourneyPointResolver | None = None,
    ) -> dict[str, Any]:
        departure = request.departureAt or datetime.now(ISRAEL_TZ)
        if departure.tzinfo is None:
            departure = departure.replace(tzinfo=ISRAEL_TZ)
        query = PLAN_QUERY % {
            "origin_lat": request.origin.latitude,
            "origin_lon": request.origin.longitude,
            "destination_lat": request.destination.latitude,
            "destination_lon": request.destination.longitude,
            "departure": departure.isoformat(),
            "date_time_field": "latestArrival" if request.arriveBy else "earliestDeparture",
            "wheelchair_enabled": str(request.accessible).lower(),
            "transfer_slack": "PT6M" if request.accessible else "PT3M",
        }
        owns_client = self.client is None
        http = self.client or httpx.AsyncClient(timeout=30)
        try:
            try:
                response = await http.post(
                    self.endpoint,
                    json={"query": query, "operationName": "DerechPlan"},
                    headers={"OTPTimeout": "25000"},
                )
                response.raise_for_status()
                payload = response.json()
                if errors := payload.get("errors"):
                    message = errors[0].get("message", "OpenTripPlanner query failed")
                    raise OtpPlanError(message)
                edges = payload.get("data", {}).get("planConnection", {}).get("edges", [])
                if not edges:
                    raise OtpPlanError(
                        "לא נמצא מסלול בתחבורה הציבורית לבקשה הזו", status_code=422
                    )
                return _map_plan(
                    edges,
                    request.maxWalkingMeters,
                    preference=request.preference.value,
                    accessible=request.accessible,
                    journey_point_resolver=journey_point_resolver,
                )
            except httpx.HTTPError as error:
                raise OtpPlanError("שירות תכנון המסלול אינו זמין כרגע", status_code=503) from error
        finally:
            if owns_client:
                await http.aclose()


PREFERENCE_ORDER = (
    "recommended",
    "fastest",
    "fewest_transfers",
    "least_walking",
    "accessible",
)

STANDARD_TRANSFER_SAFETY_MINUTES = 3
ACCESSIBLE_TRANSFER_SAFETY_MINUTES = 6
TRANSFER_RISK_ORDER = {"low": 0, "medium": 1, "high": 2}


def _map_plan(
    edges: list[dict[str, Any]],
    max_walking_meters: int,
    *,
    preference: str = "recommended",
    accessible: bool = False,
    journey_point_resolver: JourneyPointResolver | None = None,
) -> dict[str, Any]:
    candidates = [
        _map_itinerary(
            edge["node"],
            index,
            accessible=accessible,
            journey_point_resolver=journey_point_resolver,
        )
        for index, edge in enumerate(edges)
    ]
    walking_eligible = [
        itinerary
        for itinerary in candidates
        if itinerary["_walkingMeters"] <= max_walking_meters
    ]
    if not walking_eligible:
        raise OtpPlanError("לא נמצא מסלול שעומד במגבלת ההליכה שבחרת", status_code=422)
    transfer_eligible = [
        itinerary for itinerary in walking_eligible if not itinerary["_unsafeTransfer"]
    ]
    if not transfer_eligible:
        raise OtpPlanError(
            "לא נמצא מסלול עם זמן בטוח מספיק לביצוע ההחלפות",
            status_code=422,
        )

    filtered = []
    signatures = set()
    for itinerary in transfer_eligible:
        signature = _itinerary_signature(itinerary)
        if signature in signatures:
            continue
        signatures.add(signature)
        filtered.append(itinerary)

    winners = {
        "recommended": min(filtered, key=lambda item: item["_otpCost"]),
        "fastest": min(filtered, key=lambda item: (item["durationMinutes"], item["transfers"])),
        "fewest_transfers": min(
            filtered,
            key=lambda item: (item["transfers"], item["durationMinutes"]),
        ),
        "least_walking": min(
            filtered,
            key=lambda item: (item["_walkingMeters"], item["durationMinutes"]),
        ),
    }
    scored_accessible = [
        item for item in filtered if item.get("accessibilityScore") is not None
    ]
    if accessible and scored_accessible:
        winners["accessible"] = max(
            scored_accessible,
            key=lambda item: (
                item["accessibilityScore"],
                -item["durationMinutes"],
            ),
        )
    for quality, winner in winners.items():
        winner["_highlights"].append(quality)

    requested = preference if preference in PREFERENCE_ORDER else "recommended"
    quality_order = tuple(dict.fromkeys((requested, *PREFERENCE_ORDER)))
    selected = []
    selected_ids = set()
    for quality in quality_order:
        winner = winners.get(quality)
        if winner and winner["id"] not in selected_ids:
            selected.append(winner)
            selected_ids.add(winner["id"])
    for candidate in sorted(filtered, key=lambda item: _preference_key(item, requested)):
        if candidate["id"] in selected_ids:
            continue
        selected.append(candidate)
        selected_ids.add(candidate["id"])
    itineraries = [_public_itinerary(item, requested) for item in selected[:5]]
    generated_at = datetime.now(ISRAEL_TZ).isoformat()
    return {
        "generatedAt": generated_at,
        "sourceHealth": "healthy",
        "itineraries": itineraries,
    }


def _map_itinerary(
    node: dict[str, Any],
    index: int,
    *,
    accessible: bool = False,
    journey_point_resolver: JourneyPointResolver | None = None,
) -> dict[str, Any]:
    legs = [
        _map_leg(
            leg,
            leg_index,
            journey_point_resolver=journey_point_resolver,
        )
        for leg_index, leg in enumerate(node["legs"])
    ]
    transit_legs = sum(leg["mode"] != "walk" for leg in legs)
    walking_minutes = sum(leg["durationMinutes"] for leg in legs if leg["mode"] == "walk")
    walking_meters = round(sum(leg.get("walkingMeters", 0) for leg in legs))
    duration = max(1, math.ceil((_parse_time(node["end"]) - _parse_time(node["start"])).total_seconds() / 60))
    transfers = node.get("numberOfTransfers")
    if not isinstance(transfers, int):
        transfers = max(0, transit_legs - 1)
    transfer_margins, transfer_risk, unsafe_transfer = _transfer_profile(
        node["legs"],
        legs,
        declared_transfers=transfers,
        safety_minutes=(
            ACCESSIBLE_TRANSFER_SAFETY_MINUTES
            if accessible
            else STANDARD_TRANSFER_SAFETY_MINUTES
        ),
    )
    otp_cost = node.get("generalizedCost")
    if not isinstance(otp_cost, (int, float)):
        otp_cost = duration * 60 + walking_minutes * 30 + transfers * 600
    itinerary = {
        "id": f"otp-{index}-{int(_parse_time(node['start']).timestamp())}",
        "departureAt": node["start"],
        "arrivalAt": node["end"],
        "durationMinutes": duration,
        "walkingMinutes": walking_minutes,
        "transfers": transfers,
        "transferRisk": transfer_risk,
        "legs": legs,
        "_walkingMeters": walking_meters,
        "_otpCost": float(otp_cost),
        "_highlights": [],
        "_unsafeTransfer": unsafe_transfer,
    }
    if transfer_margins:
        itinerary["transferMargins"] = transfer_margins
        itinerary["minimumTransferSlackMinutes"] = min(
            margin["slackMinutes"] for margin in transfer_margins
        )
    score = node.get("accessibilityScore")
    if isinstance(score, (int, float)) and 0 <= score <= 1:
        itinerary["accessibilityScore"] = round(float(score), 3)
    return itinerary


def _transfer_profile(
    raw_legs: list[dict[str, Any]],
    mapped_legs: list[dict[str, Any]],
    *,
    declared_transfers: int,
    safety_minutes: int,
) -> tuple[list[dict[str, Any]], str, bool]:
    transit_indexes = [
        index for index, leg in enumerate(mapped_legs) if leg["mode"] != "walk"
    ]
    expected_connections = []
    for from_index, to_index in pairwise(transit_indexes):
        if raw_legs[to_index].get("interlineWithPreviousLeg"):
            continue
        expected_connections.append((from_index, to_index))

    if declared_transfers == 0 and not expected_connections:
        return [], "low", False
    if declared_transfers != len(expected_connections):
        return [], "unknown", True

    margins = []
    for from_index, to_index in expected_connections:
        margin = _transfer_margin(
            raw_legs,
            mapped_legs,
            from_index=from_index,
            to_index=to_index,
            safety_minutes=safety_minutes,
        )
        if margin is None:
            return [], "unknown", True
        margins.append(margin)
    unsafe = any(margin["slackMinutes"] < 0 for margin in margins)
    risk = max(
        (margin["risk"] for margin in margins),
        key=lambda value: TRANSFER_RISK_ORDER[value],
        default="low",
    )
    return margins, risk, unsafe


def _transfer_margin(
    raw_legs: list[dict[str, Any]],
    mapped_legs: list[dict[str, Any]],
    *,
    from_index: int,
    to_index: int,
    safety_minutes: int,
) -> dict[str, Any] | None:
    try:
        arrival = _parse_time(mapped_legs[from_index]["arrivalAt"])
        departure = _parse_time(mapped_legs[to_index]["departureAt"])
        available_seconds = (departure - arrival).total_seconds()
    except (KeyError, TypeError, ValueError):
        return None
    if not math.isfinite(available_seconds):
        return None
    available_minutes = math.floor(available_seconds / 60)
    walking_seconds = sum(
        max(0.0, float(raw_legs[index].get("duration") or 0))
        for index in range(from_index + 1, to_index)
        if mapped_legs[index]["mode"] == "walk"
    )
    walking_minutes = math.ceil(walking_seconds / 60)
    slack_minutes = available_minutes - walking_minutes - safety_minutes
    risk = "high" if slack_minutes <= 1 else "medium" if slack_minutes <= 4 else "low"
    return {
        "fromLegId": mapped_legs[from_index]["id"],
        "toLegId": mapped_legs[to_index]["id"],
        "availableMinutes": available_minutes,
        "walkingMinutes": walking_minutes,
        "safetyBufferMinutes": safety_minutes,
        "slackMinutes": slack_minutes,
        "risk": risk,
    }


def _itinerary_signature(itinerary: dict[str, Any]) -> tuple[Any, ...]:
    return (
        itinerary["departureAt"],
        itinerary["arrivalAt"],
        tuple(
            (leg["mode"], leg.get("line"), leg["from"], leg["to"])
            for leg in itinerary["legs"]
        ),
    )


def _preference_key(itinerary: dict[str, Any], preference: str) -> tuple[float, ...]:
    if preference == "fastest":
        return (itinerary["durationMinutes"], itinerary["transfers"], itinerary["_walkingMeters"])
    if preference == "fewest_transfers":
        return (itinerary["transfers"], itinerary["durationMinutes"], itinerary["_walkingMeters"])
    if preference == "least_walking":
        return (itinerary["_walkingMeters"], itinerary["durationMinutes"], itinerary["transfers"])
    if preference == "accessible":
        score = itinerary.get("accessibilityScore")
        return (-(score if score is not None else -1), itinerary["transfers"], itinerary["durationMinutes"])
    return (itinerary["_otpCost"], itinerary["durationMinutes"], itinerary["transfers"])


def _public_itinerary(itinerary: dict[str, Any], requested: str) -> dict[str, Any]:
    highlights = tuple(
        quality for quality in PREFERENCE_ORDER if quality in itinerary["_highlights"]
    )
    label = requested if requested in highlights else (highlights[0] if highlights else "recommended")
    public = {
        key: value for key, value in itinerary.items() if not key.startswith("_")
    }
    public["label"] = label
    public["highlights"] = list(highlights)
    public["reason"] = _reason(highlights)
    return public


def _reason(highlights: tuple[str, ...]) -> str:
    copy = {
        "recommended": "האיזון הטוב ביותר בין זמן, הליכה והחלפות",
        "fastest": "זמן הנסיעה הקצר ביותר מבין החלופות",
        "fewest_transfers": "מספר ההחלפות הנמוך ביותר",
        "least_walking": "מרחק ההליכה הקצר ביותר",
        "accessible": "ציון הנגישות היחסי הגבוה ביותר בנתוני המסלול",
    }
    if not highlights:
        return "חלופה נוספת שמנוע התחבורה מצא"
    return " · ".join(copy[item] for item in highlights[:2])


def _map_leg(
    leg: dict[str, Any],
    index: int,
    *,
    journey_point_resolver: JourneyPointResolver | None = None,
) -> dict[str, Any]:
    mode = _map_mode(leg["mode"])
    route = leg.get("route") or {}
    departure = _best_time(leg["from"].get("departure"))
    arrival = _best_time(leg["to"].get("arrival"))
    line = route.get("shortName") or route.get("longName")
    status = "live" if mode != "walk" and leg.get("realTime") else "scheduled_only"
    mapped: dict[str, Any] = {
        "id": f"leg-{index}-{route.get('gtfsId', mode)}",
        "mode": mode,
        "from": _place_name(leg["from"].get("name"), "נקודת מוצא"),
        "to": _place_name(leg["to"].get("name"), "יעד"),
        "departureAt": departure,
        "arrivalAt": arrival,
        "durationMinutes": max(1, math.ceil(float(leg.get("duration") or 0) / 60)),
        "status": status,
        "instruction": _instruction(mode, line, leg.get("headsign"), leg["to"].get("name")),
    }
    if line:
        mapped["line"] = line
    if color := route.get("color"):
        mapped["color"] = f"#{color.lstrip('#')}"
    if headsign := leg.get("headsign"):
        mapped["direction"] = headsign
    if mode == "walk" and leg.get("distance") is not None:
        mapped["walkingMeters"] = round(float(leg["distance"]))
    if platform := (leg["from"].get("stop") or {}).get("platformCode"):
        mapped["platform"] = platform
    if journey_point_id := _resolve_journey_point(leg, journey_point_resolver):
        mapped["journeyPointId"] = journey_point_id
    if points := (leg.get("legGeometry") or {}).get("points"):
        mapped["geometry"] = decode_polyline(points)
    steps = [_map_step(step) for step in leg.get("steps") or []]
    if steps:
        mapped["steps"] = steps
    stops = _map_stop_calls(leg.get("stopCalls"))
    if mode != "walk" and len(stops) >= 2:
        mapped["stops"] = stops
    return mapped


def _map_stop_calls(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    mapped: list[dict[str, str]] = []
    for raw_call in value[:200]:
        if not isinstance(raw_call, dict):
            continue
        location = raw_call.get("stopLocation")
        if not isinstance(location, dict):
            continue
        name = location.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        stop: dict[str, str] = {"name": name.strip()[:160]}
        if stop_id := _unscoped_gtfs_id(location.get("gtfsId")):
            stop["id"] = stop_id[:128]
        platform = location.get("platformCode")
        if isinstance(platform, str) and platform.strip():
            stop["platform"] = platform.strip()[:32]
        if mapped and _same_stop(mapped[-1], stop):
            continue
        mapped.append(stop)
        if len(mapped) >= 100:
            break
    return mapped


def _same_stop(first: dict[str, str], second: dict[str, str]) -> bool:
    if first.get("id") and second.get("id"):
        return first["id"] == second["id"]
    return first["name"] == second["name"] and first.get("platform") == second.get("platform")


def _resolve_journey_point(
    leg: dict[str, Any],
    resolver: JourneyPointResolver | None,
) -> str | None:
    if resolver is None or _map_mode(leg.get("mode")) == "walk":
        return None
    trip_ref = _unscoped_gtfs_id((leg.get("trip") or {}).get("gtfsId"))
    stop_ref = _unscoped_gtfs_id(
        ((leg.get("from") or {}).get("stop") or {}).get("gtfsId")
    )
    service_date = _parse_service_date(leg.get("serviceDate"))
    scheduled_value = ((leg.get("from") or {}).get("departure") or {}).get(
        "scheduledTime"
    )
    if not trip_ref or not stop_ref or service_date is None or not scheduled_value:
        return None
    try:
        scheduled_at = datetime.fromisoformat(scheduled_value)
    except ValueError:
        return None
    return resolver(trip_ref, stop_ref, service_date, scheduled_at)


def _parse_service_date(value: Any) -> date | None:
    if (
        not isinstance(value, str)
        or len(value) != 8
        or not value.isascii()
        or not value.isdigit()
    ):
        return None
    try:
        return date(int(value[0:4]), int(value[4:6]), int(value[6:8]))
    except ValueError:
        return None


def _unscoped_gtfs_id(value: Any) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    _feed, separator, local_id = value.partition(":")
    return local_id if separator and local_id else value


def _map_step(step: dict[str, Any]) -> dict[str, Any]:
    street = step.get("streetName") or "הדרך"
    direction = {
        "LEFT": "פנו שמאלה",
        "RIGHT": "פנו ימינה",
        "CONTINUE": "המשיכו ישר",
        "DEPART": "צאו לדרך",
        "CIRCLE_CLOCKWISE": "היכנסו לכיכר",
        "CIRCLE_COUNTERCLOCKWISE": "היכנסו לכיכר",
    }.get(step.get("relativeDirection"), "המשיכו")
    mapped: dict[str, Any] = {
        "instruction": f"{direction} אל {street}",
        "distanceMeters": round(float(step.get("distance") or 0)),
    }
    if step.get("lat") is not None and step.get("lon") is not None:
        mapped["coordinate"] = {"latitude": step["lat"], "longitude": step["lon"]}
    return mapped


def _instruction(mode: str, line: str | None, headsign: str | None, destination: str | None) -> str:
    if mode == "walk":
        return f"לכו אל {destination or 'התחנה'}"
    if mode == "rail":
        return f"עלו לרכבת לכיוון {headsign or destination or 'היעד'}"
    if mode == "light_rail":
        return f"עלו לרכבת הקלה {line or ''} לכיוון {headsign or destination or 'היעד'}".replace("  ", " ")
    return f"עלו על קו {line or ''} לכיוון {headsign or destination or 'היעד'}".replace("  ", " ")


def _map_mode(mode: str) -> str:
    if mode == "WALK":
        return "walk"
    if mode in {"RAIL", "COACH"}:
        return "rail"
    if mode in {"TRAM", "SUBWAY", "CABLE_CAR", "FUNICULAR", "GONDOLA"}:
        return "light_rail"
    return "bus"


def _place_name(value: str | None, fallback: str) -> str:
    if not value or value in {"Origin", "Destination"}:
        return fallback
    return value


def _best_time(value: dict[str, Any] | None) -> str:
    if not value:
        return datetime.now(ISRAEL_TZ).isoformat()
    estimated = value.get("estimated") or {}
    return estimated.get("time") or value["scheduledTime"]


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value)


def decode_polyline(encoded: str) -> list[dict[str, float]]:
    coordinates: list[dict[str, float]] = []
    index = latitude = longitude = 0
    while index < len(encoded):
        latitude_delta, index = _decode_value(encoded, index)
        longitude_delta, index = _decode_value(encoded, index)
        latitude += latitude_delta
        longitude += longitude_delta
        coordinates.append(
            {"latitude": latitude / 100_000, "longitude": longitude / 100_000}
        )
    return coordinates


def _decode_value(encoded: str, index: int) -> tuple[int, int]:
    result = shift = 0
    while True:
        if index >= len(encoded):
            raise ValueError("Invalid encoded polyline")
        value = ord(encoded[index]) - 63
        index += 1
        result |= (value & 0x1F) << shift
        shift += 5
        if value < 0x20:
            break
    return (~(result >> 1) if result & 1 else result >> 1), index
