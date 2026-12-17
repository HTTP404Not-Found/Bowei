"""Catalog router: Docker Hub search + curated templates (tasks 1.34/1.35).

Wires the router surface to the already-implemented services:

- ``GET /v1/catalog/search``       → :class:`DockerHubSearchClient`
  (HTTP search with TTL cache, throttle and backoff; see
  ``app/services/dockerhub.py``). Per task 1.34 DoD the cache is
  PostgreSQL-backed by default (``catalog_cache_entries`` table); set
  ``CATALOG_CACHE_BACKEND=memory`` to fall back to the in-process dict
  cache (useful for unit tests / ephemeral environments).
- ``GET /v1/catalog/templates``    → :func:`get_catalog` list/filter.
- ``GET /v1/catalog/templates/{id}`` → single template lookup (404 if absent).

The search service is a lazily-created module singleton so tests can
monkeypatch ``_search_client`` with a fake (no real network access).
"""
from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query

from app.services.dockerhub import (
    DEFAULT_CACHE_TTL_S,
    DEFAULT_MAX_RESULTS,
    DockerHubError,
    DockerHubSearchClient,
    PostgresTTLCache,
    TTLCache,
)
from app.services import template_ports
from app.services.templates_data import (
    TemplateSchemaError,
    get_catalog,
)

router = APIRouter(prefix="/v1/catalog", tags=["catalog"])

# Lazily-created search service singleton; tests replace this via monkeypatch.
_search_client: Optional[DockerHubSearchClient] = None


def _build_search_client() -> DockerHubSearchClient:
    """Build the singleton with the configured cache backend (task 1.34)."""
    from app.config import settings

    backend = os.environ.get("CATALOG_CACHE_BACKEND", "postgres").lower()
    ttl_s = settings.catalog_cache_ttl_s
    if backend == "memory":
        cache = TTLCache(ttl_s=ttl_s)
    else:
        from app.db import SessionLocal  # lazy: keeps tests DB-free
        cache = PostgresTTLCache(SessionLocal, ttl_s=ttl_s)
        try:
            cache.purge_expired()  # opportunistic cleanup on startup
        except Exception:  # pragma: no cover - DB not ready yet
            pass
    return DockerHubSearchClient(cache=cache)


def get_search_client() -> DockerHubSearchClient:
    """Return the process-wide Docker Hub search client (lazy)."""
    global _search_client
    if _search_client is None:
        _search_client = _build_search_client()
    return _search_client


def _load_catalog_safe():
    """Load the template catalog; map load/validation problems to HTTP 500."""
    try:
        return get_catalog()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=500, detail=f"templates.yaml 未找到：{exc}")
    except TemplateSchemaError as exc:
        raise HTTPException(status_code=500, detail=f"templates.yaml 格式错误：{exc}")


@router.get("/search")
def catalog_search(
    q: str = Query("", description="Docker Hub 搜尋關鍵字"),
    limit: int = Query(DEFAULT_MAX_RESULTS, ge=1, le=100,
                       description="回傳筆數上限（1-100）"),
    use_cache: bool = Query(True, description="是否使用 TTL 快取"),
) -> Dict[str, Any]:
    """Docker Hub repository search backed by the cached search service."""
    try:
        result = get_search_client().search(q, limit=limit, use_cache=use_cache)
    except DockerHubError as exc:
        raise HTTPException(status_code=502, detail=f"Docker Hub 搜尋失敗：{exc}")
    return {
        "query": result["query"],
        "results": result["results"],
        "cached": result["cached"],
    }


@router.get("/templates")
def list_templates(
    q: str = Query("", description="free-text 比對 id/name/image/description"),
    category: Optional[str] = Query(None, description="web/database/queue/devops/tool"),
    plan: Optional[str] = Query(None, description="free/standard/pro"),
    resolve_ports: bool = Query(True, description="WORKPKG-BQ1: 動態解析 image config ExposedPorts（含 cache）；false 只回範本靜態欄位"),
) -> Dict[str, Any]:
    """List (optionally filtered) curated templates.

    WORKPKG-BQ1: ports 權威來源為 image config（ExposedPorts）動態解析
    （與 ``POST /v1/images/inspect`` 同一程式路徑，含 TTL 快取與失敗負快取）；
    ``templates.yaml`` 的 ports 只是 fallback。解析失敗 → ``ports_source=
    "template_fallback"`` 且 ``ports_error`` 明確標示原因——不默默用預設埠。
    """
    catalog = _load_catalog_safe()
    results: List[Dict[str, Any]] = catalog.search(q, category=category, plan=plan)
    if resolve_ports:
        results = template_ports.enrich_templates(results)
    return {"count": len(results), "templates": results}


@router.get("/templates/{template_id}")
def get_template(template_id: str) -> Dict[str, Any]:
    """Return one curated template by id; 404 when not found.

    WORKPKG-BQ1: ports 動態解析（image config 權威，含 cache）；解析失敗 →
    ``ports_source="template_fallback"`` ＋ ``ports_error``，不默默用預設埠。
    """
    catalog = _load_catalog_safe()
    template = catalog.get(template_id)
    if template is None:
        raise HTTPException(status_code=404, detail=f"template '{template_id}' 不存在")
    return template_ports.enrich_template(template)