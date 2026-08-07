import asyncio
import copy
import json
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

from transit_backend.models import NavigationPlanRequest
from transit_backend.otp import (
    OtpClient,
    OtpPlanError,
    _best_time,
    _instruction,
    _map_mode,
    _map_plan,
    _map_stop_calls,
    decode_polyline,
)


def _request() -> NavigationPlanRequest:
    return NavigationPlanRequest.model_validate(
        {
            "origin": {"latitude": 32.0853, "longitude": 34.7818},
            "destination": {"latitude": 31.7683, "longitude": 35.2137},
            "departureAt": "2026-08-07T08:00:00+03:00",
        }
    )


def _payload() -> dict:
    return {
        "data": {
            "planConnection": {
                "edges": [
                    {
                        "node": {
                            "start": "2026-08-07T08:00:00+03:00",
                            "end": "2026-08-07T09:05:00+03:00",
                            "legs": [
                                {
                                    "mode": "WALK",
                                    "duration": 300,
                                    "distance": 380.4,
                                    "headsign": None,
                                    "realTime": False,
                                    "realtimeState": "SCHEDULED",
                                    "from": {
                                        "name": "המיקום שלי",
                                        "lat": 32.0853,
                                        "lon": 34.7818,
                                        "departure": {
                                            "scheduledTime": "2026-08-07T08:00:00+03:00",
                                            "estimated": None,
                                        },
                                        "stop": None,
                                    },
                                    "to": {
                                        "name": "סבידור מרכז",
                                        "lat": 32.0839,
                                        "lon": 34.7981,
                                        "arrival": {
                                            "scheduledTime": "2026-08-07T08:05:00+03:00",
                                            "estimated": None,
                                        },
                                        "stop": None,
                                    },
                                    "route": None,
                                    "legGeometry": {"points": "_p~iF~ps|U_ulLnnqC_mqNvxq`@"},
                                    "steps": [
                                        {
                                            "distance": 80.2,
                                            "streetName": "דרך נמיר",
                                            "relativeDirection": "RIGHT",
                                            "absoluteDirection": "EAST",
                                            "lat": 32.085,
                                            "lon": 34.782,
                                        }
                                    ],
                                },
                                {
                                    "mode": "RAIL",
                                    "duration": 3300,
                                    "distance": 54000,
                                    "headsign": "ירושלים יצחק נבון",
                                    "realTime": True,
                                    "realtimeState": "UPDATED",
                                    "serviceDate": "20260807",
                                    "trip": {"gtfsId": "israel-mot:rail-trip"},
                                    "from": {
                                        "name": "תל אביב סבידור מרכז",
                                        "lat": 32.0839,
                                        "lon": 34.7981,
                                        "departure": {
                                            "scheduledTime": "2026-08-07T08:10:00+03:00",
                                            "estimated": {
                                                "time": "2026-08-07T08:12:00+03:00",
                                                "delay": 120,
                                            },
                                        },
                                        "stop": {
                                            "gtfsId": "israel-mot:station",
                                            "platformCode": "2",
                                        },
                                    },
                                    "to": {
                                        "name": "ירושלים יצחק נבון",
                                        "lat": 31.7886,
                                        "lon": 35.2024,
                                        "arrival": {
                                            "scheduledTime": "2026-08-07T09:03:00+03:00",
                                            "estimated": {
                                                "time": "2026-08-07T09:05:00+03:00",
                                                "delay": 120,
                                            },
                                        },
                                        "stop": {"platformCode": "3"},
                                    },
                                    "route": {
                                        "gtfsId": "israel-mot:rail-1",
                                        "shortName": "רכבת",
                                        "longName": "תל אביב — ירושלים",
                                        "color": "6D3FD1",
                                        "mode": "RAIL",
                                    },
                                    "legGeometry": None,
                                    "steps": [],
                                    "stopCalls": [
                                        {
                                            "stopLocation": {
                                                "gtfsId": "israel-mot:station",
                                                "name": "תל אביב סבידור מרכז",
                                                "platformCode": "2",
                                            }
                                        },
                                        {
                                            "stopLocation": {
                                                "gtfsId": "israel-mot:airport",
                                                "name": "נתב״ג",
                                                "platformCode": "1",
                                            }
                                        },
                                        {
                                            "stopLocation": {
                                                "gtfsId": "israel-mot:navon",
                                                "name": "ירושלים יצחק נבון",
                                                "platformCode": "3",
                                            }
                                        },
                                    ],
                                },
                            ],
                        }
                    }
                ]
            }
        }
    }


def test_maps_multimodal_otp_plan_with_evidence_and_steps():
    captured: dict = {}
    resolved: list[tuple] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return httpx.Response(200, json=_payload())

    async def run_plan():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await OtpClient("https://otp.test/otp/gtfs/v1", client=client).plan(
                _request(),
                journey_point_resolver=lambda *parts: (
                    resolved.append(parts) or "jp:2026-08-07:rail-trip:1"
                ),
            )

    plan = asyncio.run(run_plan())
    itinerary = plan["itineraries"][0]

    assert captured["operationName"] == "DerechPlan"
    assert "first: 8" in captured["query"]
    assert 'locale: "he"' in captured["query"]
    assert "wheelchair: { enabled: false }" in captured["query"]
    assert 'transfer: { slack: "PT3M" }' in captured["query"]
    assert "mode: TRAM" in captured["query"]
    assert "trip { gtfsId }" in captured["query"]
    assert "stopCalls" in captured["query"]
    assert itinerary["durationMinutes"] == 65
    assert itinerary["walkingMinutes"] == 5
    assert itinerary["transfers"] == 0
    assert itinerary["legs"][0]["steps"][0]["instruction"] == "פנו ימינה אל דרך נמיר"
    assert "stops" not in itinerary["legs"][0]
    assert itinerary["legs"][1]["platform"] == "2"
    assert itinerary["legs"][1]["stops"] == [
        {"id": "station", "name": "תל אביב סבידור מרכז", "platform": "2"},
        {"id": "airport", "name": "נתב״ג", "platform": "1"},
        {"id": "navon", "name": "ירושלים יצחק נבון", "platform": "3"},
    ]
    assert itinerary["legs"][1]["journeyPointId"] == "jp:2026-08-07:rail-trip:1"
    assert resolved[0][0:3] == ("rail-trip", "station", date(2026, 8, 7))
    assert resolved[0][3].isoformat() == "2026-08-07T08:10:00+03:00"
    assert itinerary["legs"][1]["status"] == "live"
    assert plan["sourceHealth"] == "healthy"


def test_stop_calls_are_bounded_deduplicated_and_ignore_non_stop_locations():
    raw = [
        None,
        {"stopLocation": {}},
        {
            "stopLocation": {
                "gtfsId": "feed:one",
                "name": " תחנה ראשונה ",
                "platformCode": " 2 ",
            }
        },
        {
            "stopLocation": {
                "gtfsId": "feed:one",
                "name": "שם כפול",
                "platformCode": "3",
            }
        },
        {"stopLocation": {"name": "תחנה אחרונה"}},
    ]

    assert _map_stop_calls(raw) == [
        {"id": "one", "name": "תחנה ראשונה", "platform": "2"},
        {"name": "תחנה אחרונה"},
    ]
    many = [
        {"stopLocation": {"gtfsId": f"feed:{index}", "name": f"תחנה {index}"}}
        for index in range(250)
    ]
    assert len(_map_stop_calls(many)) == 100


def test_multiple_itineraries_are_distinct_honest_and_sorted_by_preference():
    base = _payload()["data"]["planConnection"]["edges"][0]["node"]

    def alternative(
        *,
        duration: int,
        walk: float,
        transfers: int,
        cost: int,
        accessibility: float,
        line: str,
    ) -> dict:
        node = copy.deepcopy(base)
        start = datetime.fromisoformat(node["start"])
        node["end"] = (start + timedelta(minutes=duration)).isoformat()
        node["legs"][0]["distance"] = walk
        first_departure = start + timedelta(minutes=10)
        transfer_gap = 10
        riding_minutes = duration - 10 - transfers * transfer_gap
        leg_count = transfers + 1
        transit_legs = []
        cursor = first_departure
        template = node["legs"][1]
        for leg_index in range(leg_count):
            transit_leg = copy.deepcopy(template)
            remaining_legs = leg_count - leg_index
            if leg_index == leg_count - 1:
                arrival = start + timedelta(minutes=duration)
            else:
                segment = max(1, riding_minutes // remaining_legs)
                arrival = cursor + timedelta(minutes=segment)
            transit_leg["duration"] = (arrival - cursor).total_seconds()
            transit_leg["realTime"] = False
            transit_leg["from"]["name"] = f"תחנה {leg_index + 1}"
            transit_leg["from"]["departure"] = {
                "scheduledTime": cursor.isoformat(),
                "estimated": None,
            }
            transit_leg["to"]["name"] = f"תחנה {leg_index + 2}"
            transit_leg["to"]["arrival"] = {
                "scheduledTime": arrival.isoformat(),
                "estimated": None,
            }
            transit_leg["route"]["shortName"] = (
                line if leg_index == 0 else f"{line}-{leg_index + 1}"
            )
            transit_leg["trip"] = {"gtfsId": f"israel-mot:{line}-{leg_index}"}
            transit_leg["interlineWithPreviousLeg"] = False
            transit_legs.append(transit_leg)
            cursor = arrival + timedelta(minutes=transfer_gap)
        node["legs"] = [node["legs"][0], *transit_legs]
        node["numberOfTransfers"] = transfers
        node["generalizedCost"] = cost
        node["accessibilityScore"] = accessibility
        return {"node": node}

    edges = [
        alternative(duration=65, walk=380, transfers=1, cost=2200, accessibility=0.70, line="A"),
        alternative(duration=52, walk=900, transfers=2, cost=3100, accessibility=0.55, line="B"),
        alternative(duration=75, walk=100, transfers=2, cost=3400, accessibility=0.94, line="C"),
        alternative(duration=80, walk=500, transfers=0, cost=2800, accessibility=0.80, line="D"),
    ]

    plan = _map_plan(edges, 1200, preference="least_walking", accessible=True)
    itineraries = plan["itineraries"]

    assert len(itineraries) == 4
    assert len({item["id"] for item in itineraries}) == 4
    assert itineraries[0]["legs"][1]["line"] == "C"
    assert itineraries[0]["label"] == "least_walking"
    assert itineraries[0]["highlights"] == ["least_walking", "accessible"]
    assert next(item for item in itineraries if item["label"] == "fastest")["durationMinutes"] == 52
    assert next(item for item in itineraries if item["label"] == "fewest_transfers")["transfers"] == 0
    assert next(item for item in itineraries if item["label"] == "recommended")["legs"][1]["line"] == "A"
    accessible_route = itineraries[0]
    assert accessible_route["transferRisk"] == "medium"
    assert accessible_route["minimumTransferSlackMinutes"] == 4
    assert len(accessible_route["transferMargins"]) == 2
    assert all(
        margin["safetyBufferMinutes"] == 6
        for margin in accessible_route["transferMargins"]
    )


def test_transfer_margin_subtracts_walking_and_rejects_below_safety_buffer():
    node = copy.deepcopy(_payload()["data"]["planConnection"]["edges"][0]["node"])
    first_transit = node["legs"][1]
    first_transit["to"]["arrival"] = {
        "scheduledTime": "2026-08-07T08:30:00+03:00",
        "estimated": None,
    }
    first_transit["duration"] = 18 * 60

    transfer_walk = copy.deepcopy(node["legs"][0])
    transfer_walk["from"]["name"] = "רציף 2"
    transfer_walk["to"]["name"] = "רציף 5"
    transfer_walk["from"]["departure"] = {
        "scheduledTime": "2026-08-07T08:30:00+03:00",
        "estimated": None,
    }
    transfer_walk["to"]["arrival"] = {
        "scheduledTime": "2026-08-07T08:34:00+03:00",
        "estimated": None,
    }
    transfer_walk["duration"] = 4 * 60

    second_transit = copy.deepcopy(first_transit)
    second_transit["from"]["name"] = "רציף 5"
    second_transit["from"]["departure"] = {
        "scheduledTime": "2026-08-07T08:40:00+03:00",
        "estimated": None,
    }
    second_transit["to"]["name"] = "היעד"
    second_transit["to"]["arrival"] = {
        "scheduledTime": "2026-08-07T09:00:00+03:00",
        "estimated": None,
    }
    second_transit["duration"] = 20 * 60
    second_transit["route"]["shortName"] = "רכבת המשך"
    second_transit["interlineWithPreviousLeg"] = False

    node["legs"] = [node["legs"][0], first_transit, transfer_walk, second_transit]
    node["numberOfTransfers"] = 1
    node["end"] = "2026-08-07T09:00:00+03:00"
    itinerary = _map_plan([{"node": node}], 1200)["itineraries"][0]
    assert itinerary["transferRisk"] == "medium"
    assert itinerary["transferMargins"] == [
        {
            "fromLegId": "leg-1-israel-mot:rail-1",
            "toLegId": "leg-3-israel-mot:rail-1",
            "availableMinutes": 10,
            "walkingMinutes": 4,
            "safetyBufferMinutes": 3,
            "slackMinutes": 3,
            "risk": "medium",
        }
    ]

    unsafe = copy.deepcopy(node)
    unsafe["legs"][3]["from"]["departure"]["scheduledTime"] = (
        "2026-08-07T08:36:00+03:00"
    )
    duplicate_result = _map_plan(
        [{"node": unsafe}, {"node": node}],
        1200,
    )
    assert duplicate_result["itineraries"][0]["minimumTransferSlackMinutes"] == 3

    with pytest.raises(OtpPlanError, match="זמן בטוח מספיק") as error:
        _map_plan([{"node": unsafe}], 1200)
    assert error.value.status_code == 422


def test_accessible_highlight_is_not_claimed_without_accessibility_search():
    node = copy.deepcopy(_payload()["data"]["planConnection"]["edges"][0]["node"])
    node["accessibilityScore"] = 0.9
    plan = _map_plan([{"node": node}], 1200, accessible=False)
    assert "accessible" not in plan["itineraries"][0]["highlights"]


def test_graphql_errors_and_empty_plans_are_not_silently_replaced_with_fixtures():
    responses = [
        httpx.Response(200, json={"errors": [{"message": "graph unavailable"}]}),
        httpx.Response(200, json={"data": {"planConnection": {"edges": []}}}),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return responses.pop(0)

    async def run_plan(client: httpx.AsyncClient):
        return await OtpClient("https://otp.test/otp/gtfs/v1", client=client).plan(_request())

    async def run_both():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(OtpPlanError, match="graph unavailable"):
                await run_plan(client)
            with pytest.raises(OtpPlanError, match="לא נמצא מסלול") as error:
                await run_plan(client)
            assert error.value.status_code == 422

    asyncio.run(run_both())


def test_polyline_decoder_and_naive_departure_are_supported():
    points = decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@")
    assert points[0] == {"latitude": 38.5, "longitude": -120.2}

    request = _request()
    request.departureAt = datetime(2026, 8, 7, 8, 0, tzinfo=UTC).replace(tzinfo=None)

    async def handler(request: httpx.Request) -> httpx.Response:
        assert "+03:00" in json.loads(request.content)["query"]
        return httpx.Response(200, json=_payload())

    async def run_plan():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await OtpClient("https://otp.test", client=client).plan(request)

    asyncio.run(run_plan())


def test_arrive_by_accessibility_and_walking_limit_are_enforced():
    payload = _payload()
    payload["data"]["planConnection"]["edges"][0]["node"]["legs"][0]["distance"] = 1300

    def handler(request: httpx.Request) -> httpx.Response:
        query = json.loads(request.content)["query"]
        assert "latestArrival" in query
        assert "wheelchair: { enabled: true }" in query
        assert 'transfer: { slack: "PT6M" }' in query
        return httpx.Response(200, json=payload)

    request = _request()
    request.arriveBy = True
    request.accessible = True
    request.maxWalkingMeters = 1200

    async def run_plan():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await OtpClient("https://otp.test", client=client).plan(request)

    with pytest.raises(OtpPlanError, match="מגבלת ההליכה"):
        asyncio.run(run_plan())


def test_invalid_polyline_is_rejected():
    with pytest.raises(ValueError, match="Invalid encoded polyline"):
        decode_polyline("_")


def test_http_failure_is_reported_as_service_unavailable():
    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(503)

    async def run_plan():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await OtpClient("https://otp.test", client=client).plan(_request())

    with pytest.raises(OtpPlanError, match="אינו זמין") as error:
        asyncio.run(run_plan())
    assert error.value.status_code == 503


def test_all_supported_modes_receive_hebrew_instructions():
    assert _map_mode("TRAM") == "light_rail"
    assert _map_mode("BUS") == "bus"
    assert "רכבת הקלה 1" in _instruction("light_rail", "1", "בת ים", None)
    assert "קו 480" in _instruction("bus", "480", None, "ירושלים")
    assert datetime.fromisoformat(_best_time(None)).tzinfo is not None
