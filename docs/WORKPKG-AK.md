# 工作包 AK：後端三遺留 — 1.34 catalog PG 快取／1.40 日誌・終端・attach／1.38 app-reconciler 接線（2026-12-16）

> 任務：把 plan/docs/tasks.md 中三個後端遺留項目推到可驗收狀態。
> 範圍：只寫 `hwyuan-portal/backend/`（app/、tests/、alembic/versions/）與本檔。未改 frontend、hwyuan-gitops、STATUS-MATRIX.md、docs/INDEX.md。
> 環境限制：**未呼叫 aws CLI、未呼叫 kubectl、未連任何叢集**；全部本機（in-memory SQLite 模擬 PostgreSQL、mock HTTP client、in-memory Argo CD client）。
> 全域規則：繁體中文臺灣用字；不寫金鑰；不做對外動作（未 push）。

## 一、狀態總表

| 任務 | DoD 原文 | 本包完成度 | 状态 |
|---|---|---|---|
| 1.34 catalog：Docker Hub 搜尋與快取 | 以平台帳號查詢；結果快取於 PostgreSQL；有速率限制與退避 | 快取層改 PostgreSQL 表＋TTL＋migration；速率限制／退避沿用既有實作 | ✅ 本機可驗收（`[待確認 Docker 條款]` 旗標未動，屬任務文件職責） |
| 1.40 日誌、網頁終端、attach | WebSocket 串流日誌；網頁終端只能 exec 進自己的 Pod；interactive 模式可 attach | REST 日誌快照、WS logs／terminal（既有骨架，租戶隔離）、attach 端點（授權＋audit＋501） | 🔶 部分（真實 k8s exec/SPDY 未接線，回 501 並寫明；見未解決事項） |
| 1.38 應用 CRUD 與 app-reconciler | 建立／修改／刪除應用時 Argo CD Application 同步；DB 與叢集不一致時自動修正 | CRUD 三鉤子接 `sync_app`；`reconcile_all` 全量漂移修正；diff 語意與 operators 侧一致 | 🔶 部分（同步後端為 in-memory client；真實 Argo CD API client 待接線，協定已预留） |

測試：基線 **267 passed** → 本包後 **291 passed, 1 warning**（新增 24 測試 ≥ 驗收標準 12）。

## 二、1.34 — catalog 快取改 PostgreSQL

變更檔：
- `app/models.py`：新增 `CatalogCacheEntry`（表 `catalog_cache_entries`）— `id`、`cache_key`（`"<query>|<limit>"`，unique＋index）、`query`、`result_limit`、`results`（JSON）、`expires_at`（index）、`created_at`、`updated_at`。
- `app/config.py`：新增 `catalog_cache_ttl_s`（env `CATALOG_CACHE_TTL_S`，預設 300 秒，對齊原 in-memory `DEFAULT_CACHE_TTL_S`）。
- `alembic/versions/a1c0e5f9d2b4_catalog_cache_entries_1_34.py`：新 revision（down_revision `bdc3ee42025f`），建表＋兩個 index；已用 `alembic upgrade head` 對 scratch SQLite 實跑驗證（表存在、upgrade/downgrade 可執行）。
- `app/services/dockerhub.py`：新增 `PostgresTTLCache`（與原 `TTLCache` 同 `get/set/clear` 介面，另加 `purge_expired`）＋`_as_utc()` 時區正規化（SQLite 回傳 naive、PostgreSQL 回傳 aware，比較前統一為 aware UTC）。原 `TTLCache`／`SlidingWindowThrottle`／退避邏輯保留未動。
- `app/routers/catalog.py`：`get_search_client()` 改為 `_build_search_client()` — 預設 backend `postgres`（用 `app.db.SessionLocal`，啟動時 best-effort `purge_expired()`）；env `CATALOG_CACHE_BACKEND=memory` 可退回 in-memory（測試／短命環境用）。TTL 取自 `settings.catalog_cache_ttl_s`。

設計要點：
- 快取列跨進程重啟存活、多副本共用（DoD「快取於 PostgreSQL」的核心訴求）；過期列lazy delete（讀時）＋主動 purge（啟動時）。
- 既有 14 個 catalog 測試全數未改、全過（`test_search_uses_cache_on_second_call` 等仍走注入的 `TTLCache`，介面相容）。
- 新增測試 7 個：roundtrip、TTL 過期刪除、purge、跨實例共用（模擬重啟）、service 層 DB 快取命中（upstream 只打一次）、router 預設 backend 型別、router 端到端 cached 旗標＋列數。

## 三、1.40 — 日誌／終端／attach API

變更檔：`app/routers/streams.py`（prefix `/v1/apps` 不變）。

新增端點：
1. **`GET /v1/apps/{app_id}/logs`**（REST 日誌快照）：走 `k8s_exec.get_log_streamer()`（`K8S_LOG_BACKEND` 切換 mock／kubectl），收集 frames 一次回傳 `{app_id, count, lines:[{timestamp,line,stream}]}`；參數 `tail`（0–5000）、`since`、`container`；REST 語意下 `follow` 恆 false。kubectl 後端失敗（`KubectlCommandError`）回 502。授權：401 未認證、404 應用不存在／非本租戶／租戶尚未建立。
2. **`POST /v1/apps/{app_id}/attach`**：interactive 模式attach入口 —
   - 授權檢查完整執行（401／404 語意同上）。
   - 非 `mode=INTERACTIVE` 的應用回 **400**（DoD：attach 限 interactive 模式）。
   - 意圖寫入 audit（action `app.attach`，含 container／command／`implemented:false`）。
   - 真實 k8s exec（`pods/exec`，SPDY `v4.channel.k8s.io` 四通道）尚未接線（`get_exec_client()` 回 `NotImplementedExecClient`），故授權通過後回 **501**，detail 写明「真實 k8s exec/attach 尚未接線」。接線真實 exec 後此端點改回 200 並開啟 session，路由協定不變。
3. **WS `/{app_id}/logs`、`/{app_id}/terminal`**：既有骨架保留（4401／4403／4404 close code、session 檢查在 accept 之前、mock streamer／受控 echo），本包未改其行為；terminal「只能 exec 進自己的 Pod」的租戶隔離由既有 `_tenant_for`＋`_app_for` 檢查保證（跨租戶 4403）。

新增測試 9 個：REST 快照（行數／`[mock]` 前缀／stream 欄位）、`tail` 參數、401、跨租戶 404、不存在 404、attach 非 interactive 400、attach interactive 501、attach audit（command 解析＋implemented 旗標）、attach 401。

## 四、1.38 — app-reconciler 接線

變更檔：
- `app/services/app_reconciler.py`（新檔）：portal 端 reconciler 接線層。
  - 規格模型 `AppSpec`／`ActualApplication`／`DriftItem`／`Action`／`DiffReport` — **鏡像** `hwyuan-operators/app-reconciler/app_reconciler/models.py` 的 contract。
  - `diff_desired_vs_actual()` — 與 operators 侧 `reconciler.py` 相同語意：missing→create、orphan→delete、drift→update，追蹤欄位 `image/replicas/values`。
  - `InMemoryArgoCDClient`（記錄 `calls`）＋`get_argocd_client()` factory（env `ARGOCD_BACKEND`，預設 `memory`；其他值抛錯「尚未接線」）＋`set_argocd_client()` 測試注入。
  - `application_name(tenant, app)` = `"<tenant_username>--<app_name>"`（username 已驗證 `[a-z0-9]{3,20}`、组合後全域唯一且 DNS 安全）。
  - `spec_for(db, app)`：App 記錄→AppSpec（values 含 os／mode／run_options／cpu_millicores／memory_mb／persistent）。
  - `sync_app(db, app, operation)`：CRUD 鉤子，best-effort — Argo 同步失敗**不中斷 CRUD**，改寫 audit（`app.reconcile_failed`）。
  - `reconcile_all(db)`：全量漂移修正（DoD「DB 與叢集不一致時自動修正」），回傳 DiffReport dict。
- `app/routers/apps.py`：create／update／delete 三處 commit 後各加一行 `app_reconciler.sync_app(db, app, "create"/"update"/"delete")`。

為什麼在 portal 端鏡像而不是 import operators 套件：`app_reconciler` 未安裝進 portal venv（實測 `ModuleNotFoundError`），且其 pyproject 只為 pytest 設 pythonpath、無可安裝 package 定義；跨 repo import 違反部署邊界。兩邊共用相同欄位語意，`test_diff_semantics_match_operator` 確保行為一致。

新增測試 8 個：create→apply、update→apply×2、delete→remove＋delete call、同步失敗寫 audit 且 CRUD 仍 201、reconcile_all 修 drift、reconcile_all 删 orphan、diff 語意對照（missing／orphan／drift→三類 action＋summary）、in-sync 時 report 全空。

## 五、測試證據

```
基線：.venv/bin/python -m pytest -q → 267 passed, 1 warning in 13.38s
本包後：.venv/bin/python -m pytest -q → 291 passed, 1 warning in 14.92s
新檔：tests/test_workpkg_ak.py → 24 passed（7 個 1.34＋9 個 1.40＋8 個 1.38）
migration：DATABASE_URL=sqlite:////tmp/... alembic upgrade head → 两 revision 均套用、catalog_cache_entries 存在
```

warning 為既有 `StarletteDeprecationWarning`（httpx／starlette testclient），與本包無關。

## 六、未解決事項／【不確定】

1. **1.40 真實 exec／attach**：SPDY `v4.channel.k8s.io` 四通道未實作（本機無叢集、任務禁止連叢集）；attach 回 501 為刻意設計，detail 與 audit `implemented:false` 已寫明。`KubectlLogStreamer` 對真叢集未實跑驗證（【不確定】真叢集行為）。
2. **1.38 真實 Argo CD client**：`ARGOCD_BACKEND` 僅 `memory`；真實 Argo CD API／kubectl 端 client 待接線（factory 已预留切換點）。
3. **Docker Hub 條款**：tasks.md 1.34 的 `[待確認 Docker 條款]` 旗標未動 — 屬任務文件／使用者確認職責，本包未改 plan。
4. **Application 命名約定**：`<tenant_username>--<app_name>` 為本包自定；`docs/design-logs-terminal.md:152` 要求 namespace／label 約定與 app-reconciler 對齊後凍結，gitops repo 未見 Argo CD Application manifests 可交叉驗證【不確定】。
5. **migration 未對真 PostgreSQL 實跑**：本機只有 SQLite；`alembic upgrade head` 已對 SQLite 驗證，PostgreSQL `timestamptz` 行為【不確定】（`_as_utc()` 已考慮兩種回傳型別）。
6. **frontend 1.43**：日誌／終端／attach UI 未同步（範圍禁止寫 frontend）；REST logs 端點與 attach 501 語意需前端配合時另行開包。