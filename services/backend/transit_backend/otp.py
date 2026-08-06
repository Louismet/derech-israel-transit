import math
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from .models import NavigationPlanRequest

ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")

PLAN_QUERY = """
query DerechPlan {
  planConnection(
    first: 1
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
    }
  ) {
    edges {
      node {
        start
        end
        legs {
          mode
          duration
          distance
          headsign
          realTime
          realtimeState
          from {
            name
            lat
            lon
            departure { scheduledTime estimated { time delay } }
            stop { platformCode }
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
        }
      }
    }
  }
}
"""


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

    async def plan(self, request: NavigationPlanRequest) -> dict[str, Any]:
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
                return _map_plan(edges, request.maxWalkingMeters)
            except httpx.HTTPError as error:
                raise OtpPlanError("שירות תכנון המסלול אינו זמין כרגע", status_code=503) from error
        finally:
            if owns_client:
                await http.aclose()


def _map_plan(edges: list[dict[str, Any]], max_walking_meters: int) -> dict[str, Any]:
    candidates = [_map_itinerary(edge["node"], index) for index, edge in enumerate(edges)]
    itineraries = [
        itinerary
        for itinerary in candidates
        if sum(leg.get("walkingMeters", 0) for leg in itinerary["legs"])
        <= max_walking_meters
    ][:5]
    if not itineraries:
        raise OtpPlanError("לא נמצא מסלול שעומד במגבלת ההליכה שבחרת", status_code=422)
    generated_at = datetime.now(ISRAEL_TZ).isoformat()
    return {
        "generatedAt": generated_at,
        "sourceHealth": "healthy",
        "itineraries": itineraries,
    }


def _map_itinerary(node: dict[str, Any], index: int) -> dict[str, Any]:
    legs = [_map_leg(leg, leg_index) for leg_index, leg in enumerate(node["legs"])]
    transit_legs = sum(leg["mode"] != "walk" for leg in legs)
    walking_minutes = sum(leg["durationMinutes"] for leg in legs if leg["mode"] == "walk")
    duration = max(1, math.ceil((_parse_time(node["end"]) - _parse_time(node["start"])).total_seconds() / 60))
    return {
        "id": f"otp-{index}-{int(_parse_time(node['start']).timestamp())}",
        "label": "recommended" if index == 0 else "fastest",
        "departureAt": node["start"],
        "arrivalAt": node["end"],
        "durationMinutes": duration,
        "walkingMinutes": walking_minutes,
        "transfers": max(0, transit_legs - 1),
        "transferRisk": "unknown",
        "reason": "שקלול זמן, הליכה והחלפות מ-OpenTripPlanner",
        "legs": legs,
    }


def _map_leg(leg: dict[str, Any], index: int) -> dict[str, Any]:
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
    if points := (leg.get("legGeometry") or {}).get("points"):
        mapped["geometry"] = decode_polyline(points)
    steps = [_map_step(step) for step in leg.get("steps") or []]
    if steps:
        mapped["steps"] = steps
    return mapped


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
