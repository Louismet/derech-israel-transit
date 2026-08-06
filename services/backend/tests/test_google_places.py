import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from transit_backend.google_places import (
    FIELD_MASK,
    GooglePlacesGateway,
    PlaceSearchError,
    PlaceSearchRateLimitError,
)

NOW = datetime(2026, 8, 7, 9, tzinfo=UTC)
ACTOR = "device-search-token-" * 3
API_KEY = "google-server-key-for-unit-tests"


def _payload():
    return {
        "places": [
            {
                "id": "ChIJ-test-azrieli",
                "displayName": {"text": "מרכז עזריאלי", "languageCode": "he"},
                "formattedAddress": "דרך מנחם בגין 132, תל אביב-יפו",
                "location": {"latitude": 32.0741, "longitude": 34.7924},
                "primaryType": "shopping_mall",
            },
            {"id": "missing-location", "displayName": {"text": "לא תקין"}},
        ]
    }


def test_google_place_search_is_hebrew_restricted_cached_and_attributed(tmp_path) -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        body = json.loads(request.content)
        assert request.method == "POST"
        assert request.headers["X-Goog-Api-Key"] == API_KEY
        assert request.headers["X-Goog-FieldMask"] == FIELD_MASK
        assert body["languageCode"] == "he"
        assert body["regionCode"] == "IL"
        assert body["pageSize"] == 5
        assert body["locationRestriction"]["rectangle"]["low"]["latitude"] == 29.3
        return httpx.Response(200, json=_payload())

    path = tmp_path / "places.sqlite3"
    gateway = GooglePlacesGateway(
        API_KEY,
        path,
        transport=httpx.MockTransport(handler),
        clock=lambda: NOW,
        monotonic=lambda: 10,
    )
    first = gateway.search("  מרכז   עזריאלי  ", actor_token=ACTOR)
    second = gateway.search("מרכז עזריאלי", actor_token=ACTOR)

    assert first == second
    assert len(calls) == 1
    assert first.attribution == "Google Maps"
    assert first.results[0].label == "מרכז עזריאלי"
    assert first.results[0].id == "google:ChIJ-test-azrieli"
    assert first.results[0].coordinate.latitude == 32.0741
    assert len(first.results) == 1
    assert API_KEY.encode() not in path.read_bytes()


def test_google_place_search_cache_expires_within_thirty_days(tmp_path) -> None:
    now = [NOW]
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        del request
        calls += 1
        return httpx.Response(200, json=_payload())

    gateway = GooglePlacesGateway(
        API_KEY,
        tmp_path / "places.sqlite3",
        cache_days=30,
        transport=httpx.MockTransport(handler),
        clock=lambda: now[0],
        monotonic=lambda: 10,
    )
    gateway.search("עזריאלי", actor_token=ACTOR)
    now[0] += timedelta(days=30, seconds=1)
    gateway.search("התחנה המרכזית", actor_token=ACTOR)
    assert calls == 2
    with gateway._connect() as connection:
        queries = connection.execute(
            "SELECT query FROM google_place_search_cache ORDER BY query"
        ).fetchall()
    assert queries == [("התחנה המרכזית",)]


def test_google_place_search_limits_each_pseudonymous_device(tmp_path) -> None:
    monotonic = [10.0]
    gateway = GooglePlacesGateway(
        API_KEY,
        tmp_path / "places.sqlite3",
        maximum_searches_per_minute=1,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=_payload())),
        clock=lambda: NOW,
        monotonic=lambda: monotonic[0],
    )
    gateway.search("עזריאלי", actor_token=ACTOR)
    with pytest.raises(PlaceSearchRateLimitError):
        gateway.search("התחנה המרכזית", actor_token=ACTOR)
    monotonic[0] += 61
    gateway.search("התחנה המרכזית", actor_token=ACTOR)


def test_google_place_search_validates_query_actor_and_upstream_response(tmp_path) -> None:
    gateway = GooglePlacesGateway(
        API_KEY,
        tmp_path / "places.sqlite3",
        transport=httpx.MockTransport(lambda request: httpx.Response(503)),
        clock=lambda: NOW,
        monotonic=lambda: 10,
    )
    with pytest.raises(PlaceSearchError, match="2 to 100"):
        gateway.search("א", actor_token=ACTOR)
    with pytest.raises(PlaceSearchError, match="device search token"):
        gateway.search("עזריאלי", actor_token="short")
    with pytest.raises(PlaceSearchError, match="temporarily unavailable"):
        gateway.search("עזריאלי", actor_token=ACTOR)
