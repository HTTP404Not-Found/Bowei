"""WORKPKG-CF1：Docker Hub 同名映像建議（查詢式，非硬碼 alias 表）。

使用者只填短名（例 ``n8n``）而 ``library/n8n`` 不存在時，本模組用
Docker Hub search API（與 ``/v1/catalog/search`` 同一個 client、同一套
cache/throttle）找同名／最流行的映像，回傳「你是不是要找」建議
（例 ``n8nio/n8n``，1396 stars）。

設計原則：
- **查詢式、不硬碼**：沒有 n8n→n8nio/n8n 的 alias 表；任何短名都走
  同一條 search 路徑，天然通用於所有 Docker Hub 映像。
- **best-effort**：搜尋失敗／逾時／停用時一律回空字串，絕不阻塞主
  錯誤路徑（「找不到映像」的訊息本身必須照常擲出）。
- **測試零網路**：``APP_IMAGE_SUGGEST_ENABLED=0``（conftest autouse
  預設計入）時完全跳過查詢；production 預設開啟。
- **只建議 Docker Hub**：ghcr.io／ECR／私有 registry 沒有公開搜尋
  API，直接回空。
"""
from __future__ import annotations

import logging
import os

from app.services import image_registry

logger = logging.getLogger(__name__)

DEFAULT_LIMIT = 10        # search 擷取筆數（取足夠candidate再排序）
MAX_SUGGESTIONS = 2       # 訊息中最多顯示幾個建議
MIN_KEYWORD_LEN = 2       # 太短的關鍵字雜訊太大，不查


def _enabled() -> bool:
    """環境開關：預設开启；``APP_IMAGE_SUGGEST_ENABLED=0`` 關閉（測試用）。"""
    return os.environ.get("APP_IMAGE_SUGGEST_ENABLED", "1") != "0"


def _get_search_client():
    """Lazy import：避免模組載入期的循環依賴；測試可 monkeypatch 此函式。"""
    from app.routers.catalog import get_search_client
    return get_search_client()


def _keyword_for(repo: str) -> str:
    """取 repo 路徑末段作為搜尋關鍵字（``library/n8n`` → ``n8n``）。"""
    return repo.rsplit("/", 1)[-1].strip().lower()


def suggest_for(image: str) -> list[str]:
    """回傳映像引用的建議 repo 清單（空清單＝無建議）。

    排序：同名末段 ＞ 官方 ＞ star 數 ＞ pull 數；排除使用者已輸入的
    repo 本身（避免「建議」他刚刚填错的东西）。
    """
    if not _enabled():
        return []
    try:
        host, repo, _tag, _digest = image_registry.parse_image_ref(image)
    except image_registry.ImageRefError:
        return []
    if host != image_registry.DEFAULT_REGISTRY:
        return []  # 非 Docker Hub：無公開搜尋 API
    keyword = _keyword_for(repo)
    if len(keyword) < MIN_KEYWORD_LEN:
        return []
    tried = {repo.lower(), f"library/{keyword}"}
    try:
        data = _get_search_client().search(keyword, limit=DEFAULT_LIMIT,
                                           use_cache=True)
        results = data.get("results") or []
    except Exception as exc:  # noqa: BLE001 — 建議是 best-effort，任何失敗都降級為無建議
        logger.warning("Docker Hub 建議搜尋失敗（%s）：%s", keyword, exc)
        return []
    candidates = []
    for item in results:
        r = str(item.get("repo") or "").strip()
        if not r or r.lower() in tried:
            continue
        same_name = _keyword_for(r) == keyword
        candidates.append((
            same_name,
            bool(item.get("is_official")),
            int(item.get("star_count") or 0),
            int(item.get("pull_count") or 0),
            r,
        ))
    candidates.sort(key=lambda t: (t[0], t[1], t[2], t[3]), reverse=True)
    out: list[str] = []
    seen: set[str] = set()
    for _sn, _off, _star, _pull, r in candidates:
        if r.lower() in seen:
            continue
        seen.add(r.lower())
        out.append(r)
        if len(out) >= MAX_SUGGESTIONS:
            break
    return out


def suggestion_hint(image: str) -> str:
    """組出「你是不是要找：X？」提示；無建議或搜尋失敗回空字串。

    例：``suggestion_hint("n8n")`` → ``"你是不是要找：n8nio/n8n？"``
    """
    repos = suggest_for(image)
    if not repos:
        return ""
    return "你是不是要找：" + "、".join(repos) + "？"