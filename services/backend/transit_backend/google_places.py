import hashlib
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from .models import Coordinate, PlaceSearchItem, PlaceSearchResponse
from .sqlite_runtime import sqlite_connection

GOOGLE_TEXT_SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
ISRAEL_VIEWPORT = {
    "low": {"latitude": 29.3, "longitude": 34.2},
    "high": {"latitude": 33.5, "longitude": 35.9},
}
FIELD_MASK = (
    "places.id,places.displayName,places.formattedAddress,"
    "places.location,places.primaryType"
)


class PlaceSearchError(RuntimeError):
    pass


class PlaceSearchRateLimitError(PlaceSearchError):
    pass


class GooglePlacesGateway:
    def __init__(
        self,
        api_key: str,
        cache_path: str | Path,
        *,
        timeout_seconds: float = 12,
        cache_days: int = 30,
        maximum_searches_per_minute: int = 12,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], datetime] | None = None,
        monotonic: Callable[[], float] | None = None,
    ) -> None:
        if len(api_key) < 20:
            raise ValueError("Google Places API key is not configured")
        self.api_key = api_key
        self.cache_days = cache_days
        self.maximum_searches_per_minute = maximum_searches_per_minute
        self.clock = clock or (lambda: datetime.now(UTC))
        self.monotonic = monotonic or time.monotonic
        self.client = httpx.Client(timeout=timeout_seconds, transport=transport)
        self.path = Path(cache_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._rate_lock = threading.Lock()
        self._actor_windows: dict[str, deque[float]] = defaultdict(deque)
        self._initialize()

    def search(self, query: str, *, actor_token: str) -> PlaceSearchResponse:
        normalized = _normalize_query(query)
        if not 2 <= len(normalized) <= 100:
            raise PlaceSearchError("Search query must contain 2 to 100 characters")
        self._check_rate(actor_token)
        now = self.clock().astimezone(UTC)
        self._purge_expired(now=now)
        cached = self._read_cache(normalized, now=now)
        if cached is not None:
            return cached
        response = self.client.post(
            GOOGLE_TEXT_SEARCH_URL,
            headers={
                "Content-Type": "application/json",
                "X-Goog-Api-Key": self.api_key,
                "X-Goog-FieldMask": FIELD_MASK,
            },
            json={
                "textQuery": normalized,
                "languageCode": "he",
                "regionCode": "IL",
                "pageSize": 5,
                "locationRestriction": {"rectangle": ISRAEL_VIEWPORT},
            },
        )
        try:
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise PlaceSearchError("Google place search is temporarily unavailable") from error
        result = _map_response(normalized, payload, generated_at=now)
        self._write_cache(normalized, result, now=now)
        return result

    def _check_rate(self, actor_token: str) -> None:
        if not 32 <= len(actor_token) <= 256:
            raise PlaceSearchError("A valid device search token is required")
        actor = hashlib.sha256(actor_token.encode()).hexdigest()
        current = self.monotonic()
        with self._rate_lock:
            window = self._actor_windows[actor]
            while window and window[0] <= current - 60:
                window.popleft()
            if len(window) >= self.maximum_searches_per_minute:
                raise PlaceSearchRateLimitError("Too many place searches")
            window.append(current)

    def _read_cache(self, query: str, *, now: datetime) -> PlaceSearchResponse | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT payload FROM google_place_search_cache WHERE query = ? AND expires_at > ?",
                (query, now.isoformat()),
            ).fetchone()
        return PlaceSearchResponse.model_validate_json(row[0]) if row else None

    def _write_cache(
        self,
        query: str,
        response: PlaceSearchResponse,
        *,
        now: datetime,
    ) -> None:
        expires_at = now + timedelta(days=self.cache_days)
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO google_place_search_cache(query, payload, fetched_at, expires_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(query) DO UPDATE SET
                  payload = excluded.payload,
                  fetched_at = excluded.fetched_at,
                  expires_at = excluded.expires_at
                """,
                (
                    query,
                    response.model_dump_json(),
                    now.isoformat(),
                    expires_at.isoformat(),
                ),
            )

    def _purge_expired(self, *, now: datetime) -> None:
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM google_place_search_cache WHERE expires_at <= ?",
                (now.isoformat(),),
            )

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS google_place_search_cache(
                  query TEXT PRIMARY KEY,
                  payload TEXT NOT NULL,
                  fetched_at TEXT NOT NULL,
                  expires_at TEXT NOT NULL
                )
                """
            )

    def _connect(self):
        return sqlite_connection(self.path, timeout=10)


def _normalize_query(query: str) -> str:
    return " ".join(query.strip().split())


def _map_response(query: str, payload: dict[str, Any], *, generated_at: datetime) -> PlaceSearchResponse:
    results: list[PlaceSearchItem] = []
    for place in payload.get("places") or []:
        location = place.get("location") or {}
        display_name = place.get("displayName") or {}
        if not place.get("id") or location.get("latitude") is None or location.get("longitude") is None:
            continue
        label = str(display_name.get("text") or place.get("formattedAddress") or "").strip()
        if not label:
            continue
        results.append(
            PlaceSearchItem(
                id=f"google:{place['id']}",
                label=label,
                address=place.get("formattedAddress") or label,
                coordinate=Coordinate(
                    latitude=float(location["latitude"]),
                    longitude=float(location["longitude"]),
                ),
                primaryType=place.get("primaryType"),
            )
        )
    return PlaceSearchResponse(
        query=query,
        results=results,
        attribution="Google Maps",
        generatedAt=generated_at,
    )
