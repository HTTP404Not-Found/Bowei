# STATUS.md — tasks 1.31 / 1.32 / 1.33 / 1.34 / 1.35 / 1.38 / 1.39 / 1.43d / 1.53 / 1.54 / 1.62

日期：2026-12-16。范围：`/home/ubuntu/hwyuan/hwyuan-portal/backend/`（骨架＋核心逻辑＋测试）。
**本檔時點**：骨架期記錄＋工作包 L／AK 回填；**WORKPKG-DW（2026-12-16）已回填 1.34 PG 快取、1.40 logs/terminal/attach 現況與測試基線 291 passed**（見各節標注）；【WORKPKG-JZ 時點註記（17:33）】測試基線已演進至 **420 passed**（HM 16:35 實測 352；291 為 DW 時點舊值），詳見「## 测试」節。

## 1.31 portal-api 骨架

| DoD 項目 | 狀態 | 說明 |
|---|---|---|
| FastAPI | ✅ | `app/main.py`，`create_app()` + lifespan；uvicorn 可啟動 |
| Cognito JWT 驗證 | ✅（骨架） | `app/auth.py`：JWKS 驗證 + audience 检查；`require_operator` 守卫 admin 路由。未配置 Cognito 时本地开发用 `X-Test-Sub`（`APP_ENV=production` 时禁用）。**未对接真实 Cognito pool 实测** |
| Alembic migration | ✅ | `alembic.ini` + `alembic/env.py`（URL 取自 `DATABASE_URL`）+ 初始 revision `alembic/versions/bdc3ee42025f_initial_schema_tasks_1_31_1_43d_1_53_1_.py`（autogenerate，13 張表；`alembic upgrade head` 實跑通過）。骨架期 startup 仍直接 `create_all` |
| 健康檢查 | ✅ | `GET /health`，有测试 |
| 每租戶與每 IP 限流中介層 | ✅（in-memory） | `app/middleware.py` 滑动窗口；生产应改共享存储（ALB/WAF 已挡一层）。有中介层但**无专门限流测试** |
| CI 推 ECR 並由 Argo CD 部署 | ❌ 未做 | 超出本任务范围（不得动 AWS）；需要 CI 配置文件时另做 |

## 1.32 資料模型

| DoD 項目 | 狀態 |
|---|---|
| tenants（含信任等級） | ✅ `TrustLevel`（new/standard/trusted）+ quota 欄位 |
| apps（含 os、mode、runOptions） | ✅ `AppOS`、`AppMode`、`run_options` JSON |
| subdomains（unique＋保留字＋回收時間） | ✅ unique index、`RESERVED_LABELS`、`released_at`/`recoverable_at` |
| registries | ✅（只存 `secret_ref`，明文进 Secrets Manager） |
| image_imports | ✅ |
| plans | ✅ |
| usage_records | ✅ |
| wallet | ✅（1:1 tenant） |
| audit_logs | ✅（app/registry 变更已写入） |
| abuse_reports | ✅ |

## 1.33 租戶建立流程

| DoD 項目 | 狀態 |
|---|---|
| 首次登入選用戶名稱 `[a-z0-9]{3,20}`、不得含 `-` | ✅ `validate_username()`，12 個參數化測試 |
| 建立租戶 | ✅ `POST /v1/tenants`；重复用户名/重复 cognito_sub 回 400 |
| namespace 與配額就緒 | ✅ `namespace = t-<username>`、預設配額（5 apps/2000m/2048MB）、wallet 一併建立；有测试 |
| 與真实 Cognito 首次登入串接 | ✅（2026-12-16 工作包 L）`app/auth.py` 接到 `CognitoJwtVerifier`（验签 RS256+kid、exp、iss）；設 `COGNITO_ISSUER`+`COGNITO_JWKS_URI` 即走真实路徑，否則维持 `X-Test-Sub` fallback。真实 pool 端到端仍未實測（無 Lab 憑證）；有 5 個注入式測試 |

## 1.34 Docker Hub 搜尋與快取

| DoD 項目 | 狀態 | 說明 |
|---|---|---|
| 搜尋服務（cache/throttle/backoff） | ✅ | `app/services/dockerhub.py`：TTL cache、滑動視限流、429/5xx 指數退避；injectable client，测试用 mock 不連網；`tests/test_catalog_templates.py` 14 個测试 |
| `GET /v1/catalog/search` 接線 | ✅ | `app/routers/catalog.py` 呼叫搜尋服務；上游錯誤→502；`tests/test_catalog_router.py` 涵蓋正規化、快取命中、502、limit 422 |
| PostgreSQL 持久快取 | ✅ 已做（WORKPKG-AK） | ~~骨架用 in-memory TTLCache【推定】~~ → AK 包已實作 `PostgresTTLCache`（PG 表＋TTL＋purge＋跨實例共用），`app/routers/catalog.py` 預設 `CATALOG_CACHE_BACKEND=postgres`、可退回 `memory`；新增 7 個測試（roundtrip、TTL 過期、purge、跨實例共用、service 層命中、router 預設型別、端到端 cached 旗標）。DW 2026-12-16 實地驗證：`catalog.py` 已 import `PostgresTTLCache`。（runtime 是否已套用 migration 仍待環境佐證） |

## 1.35 精選範本（36 筆）

| DoD 項目 | 狀態 | 說明 |
|---|---|---|
| `data/templates.yaml` 36 筆＋schema 验证 | ✅ | `app/services/templates_data.py`（validate/load/查询）；database 類强制 `persistent: true` |
| `GET /v1/catalog/templates`（列表＋過濾） | ✅ | 支援 `q`/`category`/`plan`；YAML 错误→500；有测试 |
| `GET /v1/catalog/templates/{id}`（單筆） | ✅ | 不存在回 404；有测试 |

## 1.38 應用 CRUD 與 app-reconciler

| DoD 項目 | 狀態 |
|---|---|
| 建立應用 | ✅ `POST /v1/apps`：配額检查、子网域分配、audit log；有测试 |
| 修改應用 | ✅ `PATCH /v1/apps/{id}`（run_options、replicas、資源）；有测试 |
| 刪除應用 | ✅ `DELETE /v1/apps/{id}`：软删除 + 子网域进入回收期；有测试 |
| 查询 | ✅ `GET /v1/apps`、`GET /v1/apps/{id}`；有测试 |
| Argo CD Application 同步 | ❌ 未做（需要丛集存取；本任务范围外） |
| DB 與叢集不一致自動修正 | ✅ 由独立元件 `hwyuan-operators/app-reconciler/` 實作（14 tests 通過）；本骨架僅保留路由位置 |
| restart / run / metrics / placement | ❌ 未做（路由表已留位置） |
| logs / terminal / attach | 🔶 部分（WORKPKG-AK 已做）：`app/routers/streams.py` 提供 REST 日誌快照（`GET /v1/apps/{id}/logs`，tail/since/container，kubectl 後端失敗回 502）、WS logs／terminal（session 授權＋租戶隔離）、attach 端點（授權＋audit；真實 k8s exec／SPDY 未接線→回 501 並寫明）。`K8S_LOG_BACKEND=kubectl` 可切 `KubectlLogStreamer`（工作包 L）。DW 2026-12-16 實地驗證端點存在。 |

## 1.39 子網域分配

| DoD 項目 | 狀態 |
|---|---|
| 依〈介面定義 1〉產生 | ✅ `<app>-<user>` 格式、应用名规则、63 字元上限、保留字拒绝 |
| 保證唯一 | ✅ DB unique index（有 IntegrityError 测试）+ 分配时检查 |
| 衝突時自動加後綴 | ✅ `-2`、`-3`…（有测试） |
| 刪除後進入回收期 | ✅ 30 天（`SUBDOMAIN_RELEASE_DAYS` 可調；计划标注[待确认]天数）；期内不可用、期满可重用（有测试） |
| Route 53 / external-dns 实际写入 | ❌ 未做（万用 DNS 不需要 per-label 纪录；TCP zone 属其他任务） |

## 1.43d 事件串流與營運權限（SSE）

| DoD 項目 | 狀態 | 說明 |
|---|---|---|
| `GET /v1/events/stream`（租戶） | ✅ | `app/routers/events.py` + `app/services/events.py`；只推送本租戶事件，payload 經 `sanitize_payload()` 去除節點相關欄位（node/node_name/hostname/host/instance_id/node_ip）；有测试 |
| `GET /v1/admin/events/stream`（營運者） | ✅ | `require_operator` 守卫；推送全部事件且保留節點欄位；有測試（含 403） |
| 20 秒心跳 | ✅ | `SSE_HEARTBEAT_SECONDS`（預設 20）；`: heartbeat` 註解帧；有測試（monkeypatch 縮短間隔） |
| 生產多 replica fan-out | ❌ 未做 | in-memory bus 为骨架設計【推定】；生产需共享 store（如 Redis），interface 已预留 |

## 1.53 手動調整資源 API（:preview）

| DoD 項目 | 狀態 | 說明 |
|---|---|---|
| `PATCH /v1/apps/{id}:preview` | ✅ | `app/routers/apps.py::preview_app`（PATCH/POST 皆受理）；回費用變化（`CostDelta`）與三項配額檢查（cpu/memory/apps）；不寫入 DB；有測試 |
| 超過配額拒絕 | ✅ | 403「變更超出配額：…」；有測試 |
| HPA 開啟時不收手動副本數 | ✅ | `run_options.autoscaling.enabled` 为真且改 replicas → 400；有測試。【推定】HPA 旗標藏在 `run_options` JSON（`RunOptions` schema 尚無 autoscaling 欄位） |
| 費用單價 | 【推定】 | `PRICE_CPU_CORE_HOUR_CENTS`（2）/`PRICE_MEMORY_GB_HOUR_CENTS`（1）/`HOURS_PER_MONTH`（730），env 可覆寫；真實費率應由 billing 服務提供 |

## 1.54 營運 API：節點、ASG、重新平衡

| DoD 項目 | 狀態 | 說明 |
|---|---|---|
| `GET /v1/admin/nodes` | ✅ | `app/routers/admin.py` + `Node` model（nodes 表）；有測試（含 403） |
| `GET/PATCH /v1/admin/autoscaling/groups/{asg_name}` | ✅ | `AutoscalingGroup` model；PATCH 寫入 `audit_logs`（`admin.asg.update`，含 desired_size from/to）；有測試 |
| `POST /v1/admin/rebalance` | ✅ | 排除 draining 節點、可依 asg_name 縮範圍；只回傳計劃、寫入 `audit_logs`（`admin.rebalance`）；有測試。【推定】實作只產計劃不實際遷移節點 |
| 节点/ASG 資料來源 | ❌ 未做 | 骨架期由 portal 自建記錄【推定】；生产应自 cluster/ASG 同步 |

## 1.62 堆疊 API

| DoD 項目 | 狀態 | 說明 |
|---|---|---|
| `POST /v1/stacks:convert` | ✅ | `app/routers/stacks.py`；compose JSON → stack definition（services/volumes）；拒绝重复服务名与未知 depends_on；有測試 |
| `POST/GET /v1/stacks`、`GET /v1/stacks/{id}` | ✅ | `Stack` model（definition JSON）；租戶隔離；有測試 |
| `PATCH /v1/stacks/{id}:update` | ✅ | 寫入 `audit_logs`（`stack.update`）；有測試 |
| `POST /v1/stacks/{id}:diff` | ✅ | added/removed/changed services + volume 增減；有測試 |
| 匯出 compose | ✅ | `GET /v1/stacks/{id}/compose.yaml`（PyYAML safe_dump）；有測試 |
| delete 含持久卷確認 | ✅ | 有 persistent volume 時未帶 `confirm_persistent_volumes=true` → 409；软删除 + `audit_logs`；有測試 |
| 部署到丛集 | ❌ 未做 | 属 reconciler/1.57 compose-converter 范围 |

## 测试

> **目前測試基線（WORKPKG-HM 2026-12-16 16:35 實跑；WORKPKG-JZ 2026-12-16 17:33 重跑）**：`.venv/bin/python -m pytest -q` → **420 passed, 1 warning**（sqlite in-memory；HM 時點為 352 passed，其後平行工作包【WORKPKG-JL】等新增測試）。
> 歷史基線演進（不同時點、不同子集，非互斥）：114（骨架）→ 129（＋Cognito JWT）→ 148（TEST-SUMMARY 引用）→ 215（工作包 L 後）→ 267（phase2 Z 包後）→ 291（DW 實測，含 AK/V/Z 等後續包）→ 352（HM 實測）→ **420（JZ 重跑，含 JL／retention 等後續包新增測試）**。本節以下為骨架期舊記錄，仅供演進追溯。【WORKPKG-JZ 時點註記】原記「291 passed（WORKPKG-DW）」係 DW 包時點基線，保留於演進鏈；測試數隨平行工作包滾動成長，引用時請註明時點。

- `tests/`：114 个测试全过（sqlite in-memory）：原有 56 个（health、路由盘点、租户、子网域、app CRUD、registry、billing、abuse、admin）＋新增 58 个：
  - `test_catalog_templates.py`：1.34/1.35 服务层（Docker Hub mock client、cache、throttle、schema 验证）
  - `test_catalog_router.py`：1.34/1.35 router 接線（search/templates 路由、502/404/422、openapi 盘点）
  - `test_events.py`：SSE 单元（sanitize、heartbeat、bus fanout）＋HTTP（401/403/404、租戶只收自己事件且去节點欄位）
  - `test_preview.py`：零变化、扩容 delta、不写 DB、超配额 403、HPA 400、404
  - `test_admin_ops.py`：nodes/ASG/rebalance 权限与 audit_logs
  - `test_stacks.py`：convert/CRUD/diff/update/compose 汇出/持久卷确认删除
- 跑法：`.venv/bin/python -m pytest -q`

## 未解決 / 待確認

1. 子网域回收天数 30 天在计划中标注 `[待确认]`（tasks.md 1.0 决策项）。
2. 保留字清单只列了计划点名的 www/api/console/admin/mail「等」，其余为推定补充（smtp、grafana、argocd 等），需要运营确认完整清单。
3. Cognito 真实对接、ECR/Argo CD CI、app-reconciler 均不在本骨架范围。**Alembic 初始 revision 已补**（`bdc3ee42025f`）。
4. `TrustLevel` 三阶（new/standard/trusted）为推定命名；计划未给出等级名称，只要求「含信任等级」。
5. plan 原文 `tasks.md`（hwyuan-cloud-plan v0.11）在本机找不到；1.43d/1.53/1.54/1.62 的实作依据为 `STATUS-MATRIX.md` 的任务标题＋委派说明，DoD 逐字比对未完成（不確定）。
6. 1.53 费用单价、HPA 旗标位置、1.54 rebalance 语义均为【推定】（见上表），需与 plan 原文或运营确认。
7. SSE bus 为 single-process in-memory【推定】；多 replica 部署需改共享 store。`RateLimitMiddleware` 对长连 SSE 的计数影响未实测。

## Cognito JWT 驗証模組（2026-12-16 新增）

- ✅ `app/cognito_jwt.py`＋`tests/test_cognito_jwt.py`（15 測試全過；全套 129 passed）：RS256+kid 验章、exp/iss、AccessToken 無 aud→verify_aud 关、JWKS fetch 可注入；`app/auth.py` 加 `COGNITO_JWKS_URI` hook。詳見 `VERIFY-COGNITO-JWT.md`。

## 工作包 L 收尾（2026-12-16）

詳見 `/home/ubuntu/hwyuan/docs/WORKPKG-L.md`。重點：

- **1.36b registry 憑證**：新增 `app/services/secrets_manager.py`（Protocol＋InMemory/AWS 後端，boto3 延遲 import）＋ `app/routers/registry_credentials.py`（`PUT/GET/DELETE /v1/registries/{id}/credentials`）。明文只進 Secrets Manager；DB 只存 `secret_ref`；回應绝不含明文；DELETE=revoke（删 SM secret＋清空 ref＋audit log，冪等）；`resolve_credential()` 为拉取路徑 enforcement point，刪除後抛 `CredentialUnavailable`。
- **1.33 Cognito 真实接線**：`app/auth.py` 設 `COGNITO_ISSUER`+`COGNITO_JWKS_URI` 時改用 `CognitoJwtVerifier`（补上骨架版 `verify_iss=False` 的缺口）；测试可 `set_cognito_verifier()` 注入。
- **1.40 下一步**：`app/services/k8s_exec.py` 新增 `build_kubectl_logs_command()`＋`KubectlLogStreamer`（runner 可注入；解析 `--timestamps`）＋ `K8S_LOG_BACKEND=kubectl` factory 切換；router 協定不變，預設仍 mock。exec/attach 仍为 stub。
- **测试**：新增 `tests/test_workpkg_l.py`（16 測試）。全套 **215 passed**（`.venv/bin/python -m pytest -q`）。
- 未動：`registries.py` 骨架 CRUD、frontend、既有路由檔（仅 `main.py` 加一行 include）。
