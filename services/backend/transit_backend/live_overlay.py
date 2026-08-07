import math
from copy import deepcopy
from datetime import datetime
from typing import Any

from .siri import ISRAEL_TZ, SiriLiveResult, SiriStopVisit

MAX_OBSERVATION_AGE_SECONDS = 90
MAX_SCHEDULE_MATCH_SECONDS = 20 * 60


def apply_siri_overlay(
    points: list[dict[str, Any]],
    monitoring_refs: dict[str, str],
    live: SiriLiveResult,
    *,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    instant = _israel_time(now)
    overlaid = deepcopy(points)
    if live.health != "healthy":
        for point in overlaid:
            for arrival in point["arrivals"]:
                arrival["status"] = "data_unavailable"
                arrival["feedHealth"] = live.health
                arrival["sourceLabel"] = {
                    "outage": "לוח זמנים רשמי — מקור זמן אמת אינו זמין",
                    "unconfigured": "לוח זמנים רשמי — מקור זמן אמת טרם חובר",
                }.get(live.health, "לוח זמנים רשמי — מקור זמן אמת ישן")
        strip_siri_match_fields(overlaid)
        return overlaid

    visits_by_ref: dict[str, list[SiriStopVisit]] = {}
    for visit in live.visits:
        visits_by_ref.setdefault(visit.monitoring_ref, []).append(visit)

    for point in overlaid:
        monitoring_ref = monitoring_refs.get(point["id"])
        available = list(visits_by_ref.get(monitoring_ref or "", []))
        for arrival in sorted(point["arrivals"], key=lambda item: item["scheduledAt"]):
            match = _best_match(arrival, available, instant)
            if match is None:
                continue
            visit, exact_journey_match = match
            available.remove(visit)
            expected = visit.expected_arrival or visit.expected_departure
            recorded_at = visit.recorded_at
            if expected is None or recorded_at is None:  # guarded by _best_match
                continue
            age_seconds = max(0, (instant - recorded_at).total_seconds())
            arrival.update(
                {
                    "expectedAt": expected.isoformat(),
                    "minutes": max(0, math.ceil((expected - instant).total_seconds() / 60)),
                    "status": "live",
                    "feedHealth": "healthy",
                    "sourceLabel": "SIRI — משרד התחבורה",
                    "observedAt": recorded_at.isoformat(),
                    "confidence": round(
                        max(
                            0.90 if exact_journey_match else 0.70,
                            (0.99 if exact_journey_match else 0.90)
                            - age_seconds / 300,
                        ),
                        2,
                    ),
                }
            )
    strip_siri_match_fields(overlaid)
    return overlaid


def _best_match(
    arrival: dict[str, Any], candidates: list[SiriStopVisit], instant: datetime
) -> tuple[SiriStopVisit, bool] | None:
    scheduled = _parse_datetime(arrival["scheduledAt"])
    line = _normalize_line(arrival.get("line"))
    official_trip_ref = _normalize_trip_ref(arrival.get("siriJourneyRef"))
    fallback_trip_ref = _normalize_trip_ref(arrival.get("tripRef"))
    match_policy = arrival.get("siriMatchPolicy")
    if match_policy == "exact_unresolved":
        return None
    exact_required = match_policy == "exact" or bool(official_trip_ref)
    trip_ref = official_trip_ref or fallback_trip_ref
    ranked: list[tuple[int, float, SiriStopVisit]] = []
    for visit in candidates:
        journey_match = bool(
            trip_ref and _normalize_trip_ref(visit.journey_ref) == trip_ref
        )
        if exact_required and not journey_match:
            continue
        if not journey_match and _normalize_line(visit.line_ref) != line:
            continue
        if visit.recorded_at is None:
            continue
        age = (instant - visit.recorded_at).total_seconds()
        if age < -30 or age > MAX_OBSERVATION_AGE_SECONDS:
            continue
        expected = visit.expected_arrival or visit.expected_departure
        aimed = visit.aimed_arrival or visit.aimed_departure or expected
        if expected is None or aimed is None:
            continue
        schedule_delta = abs((aimed - scheduled).total_seconds())
        if schedule_delta <= MAX_SCHEDULE_MATCH_SECONDS:
            ranked.append((0 if journey_match else 1, schedule_delta, visit))
    if not ranked:
        return None
    best = min(ranked, key=lambda candidate: candidate[:2])
    return best[2], best[0] == 0


def strip_siri_match_fields(points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    for point in points:
        for arrival in point.get("arrivals", []):
            arrival.pop("siriJourneyRef", None)
            arrival.pop("siriMatchPolicy", None)
    return points


def _normalize_line(value: object) -> str:
    return "".join(str(value or "").casefold().split())


def _normalize_trip_ref(value: object) -> str:
    return str(value or "").strip().casefold()


def _parse_datetime(value: str) -> datetime:
    return _israel_time(datetime.fromisoformat(value))


def _israel_time(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(ISRAEL_TZ)
    if value.tzinfo is None:
        return value.replace(tzinfo=ISRAEL_TZ)
    return value.astimezone(ISRAEL_TZ)
