"""WORKPKG-BQ1：template ports 動態解析＋通用主埠選擇（image config 權威）。

原則（使用者指定，2026-12-17）：

- ports 一律由 image config（``ExposedPorts``）動態取得——通用做法，
  **不做任何 per-image 特例**；``templates.yaml`` 的 ``ports`` 只是
  fallback（建議／說明），仅在解析失敗時使用並明確標示。
- 主埠選擇規則通用：HTTP 候選埠優先（:data:`HTTP_PRIMARY_CANDIDATES`）
  → 第一個非 SSH 埠 → 只有 SSH 埠時回 ``None``（呼叫端報錯／提醒，
  不得默默挑 SSH 對外）。
- 解析走既有 :mod:`app.services.image_registry` 路徑（與
  ``POST /v1/images/inspect`` 同一程式碼），加 TTL cache＋失敗负快取，
  避免 catalog 請求每次打 registry。

快取（env 可調）：

- ``TEMPLATE_PORTS_CACHE_TTL_S``：成功解析 TTL（預設 3600s）。
- ``TEMPLATE_PORTS_NEGATIVE_TTL_S``：失敗负快取 TTL（預設 900s，
  避免死引用／registry 限流時每次請求重試）。
- ``TEMPLATE_PORTS_TIMEOUT_S``：單映像 inspect timeout（預設 8s）。
- ``TEMPLATE_PORTS_WORKERS``：批次解析並行數（預設 10）。
"""
from __future__ import annotations

import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, List, Optional, Sequence

from app.services import image_registry

# 通用主埠候選（HTTP 服務埠，依優先序）。通用清單——非 per-image 特例。
HTTP_PRIMARY_CANDIDATES: tuple[int, ...] = (80, 8080, 8000, 3000, 8081, 443, 8443)

# 本質為 SSH 的埠：不得作為對外主埠（通用規則，非特例）。
SSH_PORTS: frozenset[int] = frozenset({22})

DEFAULT_TTL_S = 3600.0
DEFAULT_NEGATIVE_TTL_S = 900.0
DEFAULT_TIMEOUT_S = 8.0
DEFAULT_WORKERS = 10

# 解析結果來源標記（API 欄位 ``ports_source``）。
SOURCE_IMAGE_CONFIG = "image_config"
SOURCE_TEMPLATE_FALLBACK = "template_fallback"


def select_primary_port(ports: Sequence[Any]) -> Optional[int]:
    """通用主埠選擇：HTTP 候選優先 → 第一個非 SSH 埠 → None。

    - ``ports`` 可含 int 或 ``{"port": ...}`` dict；非数字項忽略。
    - 依 :data:`HTTP_PRIMARY_CANDIDATES` 順序取第一個存在的候選；
    - 無候選時取升序第一個非 :data:`SSH_PORTS` 的埠；
    - 空清單或只剩 SSH 埠（如 gitea 只暴露 22 的極端情況）回 ``None``，
      由呼叫端報錯／提醒——**不**默默回 SSH 埠。
    """
    nums: set[int] = set()
    for p in ports or []:
        if isinstance(p, dict):
            p = p.get("port")
        try:
            nums.add(int(p))
        except (TypeError, ValueError):
            continue
    for cand in HTTP_PRIMARY_CANDIDATES:
        if cand in nums:
            return cand
    for n in sorted(nums):
        if n not in SSH_PORTS:
            return n
    return None


def resolve_primary_port(ports: Sequence[Any], explicit: Any = None) -> Optional[int]:
    """含使用者覆寫的主埠：``explicit``（須在 ports 內且非 SSH）優先，
    否則走通用規則 :func:`select_primary_port`。

    helm／direct 兩條部署路徑共用（單一實作、無 per-image 特例）。
    ``explicit`` 為 None／非法值／不在清單內——一律忽略，回落通用規則。
    """
    if explicit is not None:
        try:
            exp: Optional[int] = int(explicit)
        except (TypeError, ValueError):
            exp = None
        if exp is not None and exp not in SSH_PORTS:
            nums: set[int] = set()
            for p in ports or []:
                if isinstance(p, dict):
                    p = p.get("port")
                try:
                    nums.add(int(p))
                except (TypeError, ValueError):
                    continue
            if exp in nums:
                return exp
    return select_primary_port(ports)


def parse_exposed_ports(exposed: Any) -> List[Dict[str, Any]]:
    """image_inspector 的 ``exposed_ports``（``{"22/tcp": {...}}``）→ 升序清單。

    回傳 ``[{"port": int, "protocol": "tcp"|"udp"}]``；同埠多協定各自保留
    （如 caddy 443/tcp＋443/udp）。非 ``数字/協定`` 格式的 key 忽略。
    """
    out: List[Dict[str, Any]] = []
    seen: set[tuple[int, str]] = set()
    for key in exposed or {}:
        part, _, proto = str(key).partition("/")
        if not part.isdigit():
            continue
        port = int(part)
        protocol = (proto or "tcp").lower()
        if (port, protocol) in seen:
            continue
        seen.add((port, protocol))
        out.append({"port": port, "protocol": protocol})
    out.sort(key=lambda p: (p["port"], p["protocol"]))
    return out


class _PortCache:
    """执行端 TTL cache（成功／失敗不同 TTL）；``now`` 可注入供測試。"""

    def __init__(self, ttl_s: float, negative_ttl_s: float,
                 now: Callable[[], float] = time.monotonic) -> None:
        self._ttl_s = ttl_s
        self._negative_ttl_s = negative_ttl_s
        self._now = now
        self._data: Dict[str, tuple[float, bool, Dict[str, Any]]] = {}
        self._lock = threading.Lock()

    def get(self, image: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            entry = self._data.get(image)
            if entry is None:
                return None
            expires_at, _negative, result = entry
            if self._now() >= expires_at:
                del self._data[image]
                return None
            return dict(result)

    def put(self, image: str, result: Dict[str, Any], negative: bool = False) -> None:
        ttl = self._negative_ttl_s if negative else self._ttl_s
        with self._lock:
            self._data[image] = (self._now() + ttl, negative, dict(result))


_cache: Optional[_PortCache] = None
_cache_lock = threading.Lock()


def _get_cache() -> _PortCache:
    global _cache
    with _cache_lock:
        if _cache is None:
            _cache = _PortCache(
                ttl_s=float(os.environ.get("TEMPLATE_PORTS_CACHE_TTL_S", DEFAULT_TTL_S)),
                negative_ttl_s=float(
                    os.environ.get("TEMPLATE_PORTS_NEGATIVE_TTL_S", DEFAULT_NEGATIVE_TTL_S)
                ),
            )
        return _cache


def reset_cache() -> None:
    """清空快取（測試用）。"""
    global _cache
    with _cache_lock:
        _cache = None


def resolve_image_ports(
    image: str,
    *,
    fallback_ports: Optional[List[Dict[str, Any]]] = None,
    timeout_s: Optional[float] = None,
    force: bool = False,
) -> Dict[str, Any]:
    """解析單一映像的真實 ports（cache 優先；失敗 fallback＋明確 error）。

    回傳::

        {"ports": [{"port": int, "protocol": str}],
         "source": "image_config" | "template_fallback",
         "error": str | None}

    - 成功：``source="image_config"``，``ports`` 為 image config ExposedPorts。
    - 失敗（死引用／私有／限流）：``source="template_fallback"``，``ports``
      為 ``fallback_ports``（templates.yaml 建議值，可為空），``error`` 带
      明確原因——呼叫端必須如實標示，不得默默用 80 之類默认值。
    """
    image = str(image or "").strip()
    cache = _get_cache()
    if image and not force:
        hit = cache.get(image)
        if hit is not None:
            return hit
    if not image:
        result = {
            "ports": list(fallback_ports or []),
            "source": SOURCE_TEMPLATE_FALLBACK,
            "error": "範本未提供映像引用，无法解析 image config",
        }
        cache.put(image, result, negative=True)
        return dict(result)
    if timeout_s is None:
        timeout_s = float(os.environ.get("TEMPLATE_PORTS_TIMEOUT_S", DEFAULT_TIMEOUT_S))
    try:
        info = image_registry.inspect_image(image, timeout_s=timeout_s)
        result = {
            "ports": parse_exposed_ports(info.get("exposed_ports") or {}),
            "source": SOURCE_IMAGE_CONFIG,
            "error": None,
        }
    except Exception as exc:  # noqa: BLE001 - registry 錯誤型別多，一律 fallback
        result = {
            "ports": list(fallback_ports or []),
            "source": SOURCE_TEMPLATE_FALLBACK,
            "error": f"映像 config 解析失敗：{exc}（沿用範本建議埠）",
        }
    cache.put(image, result, negative=result["source"] != SOURCE_IMAGE_CONFIG)
    return dict(result)


def enrich_template(template: Dict[str, Any], *, timeout_s: Optional[float] = None) -> Dict[str, Any]:
    """把解析結果加到單一範本（回傳新 dict，不改原物件——避免污染 catalog）。"""
    out = dict(template)
    fallback = [dict(p) for p in (template.get("ports") or [])]
    resolution = resolve_image_ports(
        template.get("image"), fallback_ports=fallback, timeout_s=timeout_s
    )
    out["resolved_ports"] = resolution["ports"]
    out["ports_source"] = resolution["source"]
    out["ports_error"] = resolution["error"]
    out["primary_port"] = select_primary_port(resolution["ports"])
    return out


def enrich_templates(
    templates: Sequence[Dict[str, Any]], *, timeout_s: Optional[float] = None
) -> List[Dict[str, Any]]:
    """批次平行解析（catalog 列表用）；順序與輸入一致。"""
    if not templates:
        return []
    workers = int(os.environ.get("TEMPLATE_PORTS_WORKERS", DEFAULT_WORKERS))
    workers = max(1, min(workers, len(templates)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(
            lambda t: enrich_template(t, timeout_s=timeout_s), templates
        ))
