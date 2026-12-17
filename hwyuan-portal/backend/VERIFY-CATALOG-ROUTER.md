# VERIFY-CATALOG-ROUTER.md — 1.34/1.35 catalog router 接線驗證

日期：2026-12-16。範圍：`app/routers/catalog.py`（改）＋ `tests/test_catalog_router.py`（新增）。

## 驗收條件

| 條件 | 結果 |
|---|---|
| pytest 總數 ≥ 105 且全過 | ✅ **114 passed**（原 105 ＋ 新 9，無失敗） |
| 三條新路由在 openapi | ✅ `/v1/catalog/search`、`/v1/catalog/templates`、`/v1/catalog/templates/{template_id}`（有專門測試 `test_openapi_exposes_three_catalog_routes`） |
| 不改其他檔（auth 相关除外） | ✅ 只改 `app/routers/catalog.py`、新增 `tests/test_catalog_router.py`，另加本文件與 STATUS.md 更新（交付要求） |

## 實際 pytest 輸出

```
$ .venv/bin/python -m pytest -q
..........................................                               [100%]
=============================== warnings summary ===============================
.venv/lib/python3.14/site-packages/fastapi/testclient.py:1: StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
    from starlette.testclient import TestClient as TestClient  # noqa

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
114 passed, 1 warning in 6.28s
```

## 接線內容

- `GET /v1/catalog/search`：呼叫 `DockerHubSearchClient.search()`（TTL cache ＋ throttle ＋ backoff，`app/services/dockerhub.py`）；上游錯誤映射為 HTTP 502。
- `GET /v1/catalog/templates`：`templates_data.get_catalog()` 列表，支援 `q`/`category`/`plan` 過濾；YAML 缺失或 schema 錯誤映射為 500。
- `GET /v1/catalog/templates/{template_id}`：單筆查询，不存在回 404。

## 測試策略（不真連網）

- monkeypatch `catalog_router._search_client` 為包著 MockClient 的真實 `DockerHubSearchClient`（快取/throttle 用 injectable clock，無 sleep）。
- 涵蓋：正規化結果、快取命中（第二次 `cached=true` 且上游只打一次）、503→502、limit 422、36 筆模板、category/persistent 檢核、單筆 404、openapi 路徑。