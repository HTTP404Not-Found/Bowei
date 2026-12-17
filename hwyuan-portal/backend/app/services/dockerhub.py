"""Docker Hub search service with TTL cache and rate limiting (task 1.34).

Design goals (per task 1.34 DoD):
- HTTP GET against the Docker Hub search API
  (``https://hub.docker.com/v2/search/repositories``), no auth required.
- The HTTP client is injectable (duck-typed: any object with a ``get(url,
  params=...)`` method returning an object with ``.status_code`` and
  ``.json()``), so unit tests use a mock client and never touch the network.
- Results are cached with a TTL. Two cache backends implement the same
  ``get/set`` interface: :class:`TTLCache` (plain ``dict``, kept for
  unit tests) and :class:`PostgresTTLCache` (the production backend per the
  1.34 DoD：快取於 PostgreSQL — rows live in ``catalog_cache_entries`` so
  they survive restarts and are shared across portal-api replicas).
- A simple sliding-window minimum-interval throttle protects the upstream,
  and 429/5xx responses trigger exponential backoff with jitter.

This module intentionally avoids importing ``httpx`` at module load so tests
can inject fakes; :class:`DockerHubSearchClient` builds a real httpx client
lazily only when one is actually needed.
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Protocol, Tuple

from app.models import CatalogCacheEntry

DOCKER_HUB_SEARCH_URL = "https://hub.docker.com/v2/search/repositories"

DEFAULT_TIMEOUT_S = 10.0
DEFAULT_CACHE_TTL_S = 300.0
DEFAULT_MAX_RESULTS = 20
DEFAULT_MIN_INTERVAL_S = 1.0      # at most 1 upstream call per second
DEFAULT_MAX_RETRIES = 3           # retries after the first attempt
DEFAULT_BACKOFF_BASE_S = 0.5      # exponential backoff base
DEFAULT_BACKOFF_CAP_S = 8.0


class HttpClient(Protocol):
    """Minimal HTTP client interface used by the search service."""

    def get(self, url: str, params: Dict[str, Any], timeout: float = ...) -> "HttpResponse":  # pragma: no cover
        ...


class HttpResponse(Protocol):
    status_code: int

    def json(self) -> Any:
        ...


class DockerHubError(Exception):
    """Base error for the Docker Hub search service."""


class DockerHubUpstreamError(DockerHubError):
    """Upstream returned an unexpected status after all retries."""

    def __init__(self, status_code: int, message: str = "") -> None:
        self.status_code = status_code
        super().__init__(f"Docker Hub upstream error {status_code}: {message}")


@dataclass
class CacheEntry:
    value: List[Dict[str, Any]]
    expires_at: float


class TTLCache:
    """Plain-dict cache with per-key TTL. ``now`` is injectable for tests."""

    def __init__(self, ttl_s: float = DEFAULT_CACHE_TTL_S,
                 now: Callable[[], float] = time.monotonic,
                 max_entries: int = 256) -> None:
        self.ttl_s = ttl_s
        self._now = now
        self._max_entries = max_entries
        self._data: Dict[Tuple[str, int], CacheEntry] = {}

    def get(self, key: Tuple[str, int]) -> Optional[List[Dict[str, Any]]]:
        entry = self._data.get(key)
        if entry is None:
            return None
        if entry.expires_at <= self._now():
            del self._data[key]
            return None
        return entry.value

    def set(self, key: Tuple[str, int], value: List[Dict[str, Any]]) -> None:
        if len(self._data) >= self._max_entries:
            # evict expired entries first, then oldest
            now = self._now()
            expired = [k for k, e in self._data.items() if e.expires_at <= now]
            for k in expired:
                del self._data[k]
            if len(self._data) >= self._max_entries:
                oldest = min(self._data, key=lambda k: self._data[k].expires_at)
                del self._data[oldest]
        self._data[key] = CacheEntry(value=value, expires_at=self._now() + self.ttl_s)

    def clear(self) -> None:
        self._data.clear()

    def __len__(self) -> int:
        return len(self._data)


def _cache_key_str(key: Tuple[str, int]) -> str:
    """Stable string form of a (query, limit) cache key for the DB backend."""
    query, limit = key
    return f"{query}|{limit}"


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalize a DB datetime to aware UTC.

    SQLite drops tzinfo on round-trip (returns naive datetimes) while
    PostgreSQL ``timestamptz`` returns aware ones; comparisons must not mix
    the two. Naive values are interpreted as UTC (what we always store).
    """
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class PostgresTTLCache:
    """PostgreSQL-backed TTL cache (task 1.34 DoD：結果快取於 PostgreSQL).

    Same ``get``/``set``/``clear`` surface as :class:`TTLCache`, but rows live
    in ``catalog_cache_entries`` so the cache survives process restarts and is
    shared across portal-api replicas. Expired rows are deleted lazily on read
    and evicted by ``purge_expired`` (call it from a periodic job or on write).

    ``session_factory`` must be a zero-arg callable returning a SQLAlchemy
    ``Session`` (e.g. ``app.db.SessionLocal``); each operation opens and closes
    its own session so the cache works from both sync and async callers.
    ``now`` returns a POSIX timestamp and is injectable for tests.
    """

    def __init__(self, session_factory: Callable[[], Any],
                 ttl_s: float = DEFAULT_CACHE_TTL_S,
                 now: Callable[[], float] = time.time) -> None:
        self.ttl_s = ttl_s
        self._session_factory = session_factory
        self._now = now

    @staticmethod
    def _row_to_value(row: CatalogCacheEntry) -> List[Dict[str, Any]]:
        return list(row.results or [])

    def get(self, key: Tuple[str, int]) -> Optional[List[Dict[str, Any]]]:
        cache_key = _cache_key_str(key)
        session = self._session_factory()
        try:
            row = (
                session.query(CatalogCacheEntry)
                .filter(CatalogCacheEntry.cache_key == cache_key)
                .one_or_none()
            )
            if row is None:
                return None
            if (_as_utc(row.expires_at) or row.expires_at).timestamp() <= self._now():
                session.delete(row)
                session.commit()
                return None
            return self._row_to_value(row)
        finally:
            session.close()

    def set(self, key: Tuple[str, int], value: List[Dict[str, Any]]) -> None:
        cache_key = _cache_key_str(key)
        query, limit = key
        now = self._now()
        expires = datetime.fromtimestamp(now + self.ttl_s, tz=timezone.utc)
        session = self._session_factory()
        try:
            row = (
                session.query(CatalogCacheEntry)
                .filter(CatalogCacheEntry.cache_key == cache_key)
                .one_or_none()
            )
            if row is None:
                row = CatalogCacheEntry(
                    cache_key=cache_key, query=query, result_limit=limit,
                    results=value, expires_at=expires,
                )
                session.add(row)
            else:
                row.query = query
                row.result_limit = limit
                row.results = value
                row.expires_at = expires
            session.commit()
        finally:
            session.close()

    def clear(self) -> None:
        session = self._session_factory()
        try:
            session.query(CatalogCacheEntry).delete()
            session.commit()
        finally:
            session.close()

    def purge_expired(self) -> int:
        """Delete all expired rows; returns the number deleted."""
        cutoff = datetime.fromtimestamp(self._now(), tz=timezone.utc)
        session = self._session_factory()
        try:
            deleted = (
                session.query(CatalogCacheEntry)
                .filter(CatalogCacheEntry.expires_at <= cutoff)
                .delete(synchronize_session=False)
            )
            session.commit()
            return int(deleted or 0)
        finally:
            session.close()

    def __len__(self) -> int:
        session = self._session_factory()
        try:
            return int(session.query(CatalogCacheEntry).count())
        finally:
            session.close()


class SlidingWindowThrottle:
    """Minimum-interval throttle (single process). ``now``/``sleep`` injectable."""

    def __init__(self, min_interval_s: float = DEFAULT_MIN_INTERVAL_S,
                 now: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.min_interval_s = min_interval_s
        self._now = now
        self._sleep = sleep
        self._last_call: Optional[float] = None

    def wait(self) -> float:
        """Block until the next call is allowed; returns the waited seconds."""
        now = self._now()
        waited = 0.0
        if self._last_call is not None:
            delta = self._last_call + self.min_interval_s - now
            if delta > 0:
                self._sleep(delta)
                waited = delta
        self._last_call = self._now()
        return waited


class DockerHubSearchClient:
    """Searches Docker Hub repositories with cache + throttle + backoff.

    Parameters
    ----------
    client:
        Injectable HTTP client (must implement ``get(url, params=..., timeout=...)``).
        When omitted, a real ``httpx.Client`` is created lazily.
    cache / throttle / now / sleep:
        Injectable for deterministic unit tests. ``cache`` may be a
        :class:`TTLCache` (in-memory) or a :class:`PostgresTTLCache`
        (PostgreSQL-backed, task 1.34 production backend).
    """

    def __init__(
        self,
        client: Optional[Any] = None,
        cache: Optional[Any] = None,
        throttle: Optional[SlidingWindowThrottle] = None,
        now: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        rng: Optional[random.Random] = None,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        max_results: int = DEFAULT_MAX_RESULTS,
        max_retries: int = DEFAULT_MAX_RETRIES,
        backoff_base_s: float = DEFAULT_BACKOFF_BASE_S,
        backoff_cap_s: float = DEFAULT_BACKOFF_CAP_S,
    ) -> None:
        self._client = client
        self._client_owned = client is None
        self.cache = cache if cache is not None else TTLCache(now=now)
        self.throttle = throttle if throttle is not None else SlidingWindowThrottle(now=now, sleep=sleep)
        self._now = now
        self._sleep = sleep
        self._rng = rng if rng is not None else random.Random()
        self.timeout_s = timeout_s
        self.max_results = max_results
        self.max_retries = max_retries
        self.backoff_base_s = backoff_base_s
        self.backoff_cap_s = backoff_cap_s

    # -- client lifecycle -------------------------------------------------
    def _get_client(self) -> Any:
        if self._client is None:
            if self._client_owned:
                import httpx  # lazy import: tests never need it
                self._client = httpx.Client(timeout=self.timeout_s)
            else:
                raise DockerHubError("no client configured")
        return self._client

    def close(self) -> None:
        if self._client is not None and self._client_owned:
            self._client.close()
            self._client = None

    # -- search -----------------------------------------------------------
    def search(self, query: str, limit: Optional[int] = None,
               use_cache: bool = True) -> Dict[str, Any]:
        """Search Docker Hub. Returns ``{"query", "results", "cached"}``.

        Cached hits skip the upstream call entirely (``cached=True``).
        """
        q = (query or "").strip()
        limit = limit if limit is not None else self.max_results
        limit = max(1, min(int(limit), 100))
        key = (q.lower(), limit)

        if use_cache:
            hit = self.cache.get(key)
            if hit is not None:
                return {"query": q, "results": hit, "cached": True}

        results = self._fetch(q, limit)
        self.cache.set(key, results)
        return {"query": q, "results": results, "cached": False}

    def _fetch(self, query: str, limit: int) -> List[Dict[str, Any]]:
        params = {"query": query, "page_size": limit, "page": 1}
        last_status = None
        attempt = 0
        while True:
            self.throttle.wait()
            resp = self._get_client().get(DOCKER_HUB_SEARCH_URL, params=params,
                                          timeout=self.timeout_s)
            status = getattr(resp, "status_code", None)
            last_status = status
            if status == 200:
                payload = resp.json()
                return self._normalize(payload, limit)
            if status in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                delay = min(self.backoff_cap_s,
                            self.backoff_base_s * (2 ** attempt))
                # full jitter
                delay = self._rng.uniform(0, delay) if delay > 0 else 0.0
                self._sleep(delay)
                attempt += 1
                continue
            raise DockerHubUpstreamError(status if status is not None else -1)

    @staticmethod
    def _normalize(payload: Any, limit: int) -> List[Dict[str, Any]]:
        """Reduce the Hub payload to the fields the portal cares about."""
        results: List[Dict[str, Any]] = []
        if not isinstance(payload, dict):
            return results
        for item in payload.get("results", []) or []:
            if not isinstance(item, dict):
                continue
            repo = item.get("repo_name") or item.get("name") or ""
            results.append({
                "name": item.get("name", ""),
                "repo": repo,
                "description": (item.get("short_description") or "").strip(),
                "pull_count": item.get("pull_count", 0),
                "star_count": item.get("star_count", 0),
                "is_official": bool(item.get("is_official", False)),
            })
            if len(results) >= limit:
                break
        return results


@dataclass
class SearchStats:
    """Bookkeeping helper (optional, used by tests/monitoring)."""
    calls: int = 0
    cache_hits: int = 0
    fields: Dict[str, Any] = field(default_factory=dict)