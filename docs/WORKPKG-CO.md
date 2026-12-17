# 工作包 CO：1.33 首次登入建租戶／1.39 Route 53 介面／1.53、1.54 rebalance 語義／1.62 stack API

> 產生日期：2026-12-16。依據：`plan/docs/tasks.md` 行 196（1.33）、214（1.39）、256（1.53）、258（1.54）、276（1.62）；`docs/architecture.md` §`*.apps.hwyuan.uk` 萬用記錄。
> 範圍聲明：只寫 `hwyuan-portal/backend/`（`app/`、`tests/`、`alembic/versions/`）與本檔；未改前端、未改 `hwyuan-gitops`、未改其他 `WORKPKG-*.md`；未刪除或搬移任何檔案；未寫入任何金鑰（Route 53 採可插拔 client，正式環境由 IAM role 注入 boto3 client）。
> 測試基線：本包前 **291 passed** → 本包後 **310 passed**（新增 19 個測試，舊測試零破壞）。重現：`cd hwyuan-portal/backend && .venv/bin/python -m pytest -q`。

## 一、任務 1.33 首次登入 → 建立租戶

**DoD 原文**（tasks.md:197）：「首次登入選用戶名稱（`[a-z0-9]{3,20}`，不得含 `-`）→ 建立租戶 → namespace 與配額就緒」

| DoD 項目 | 後端落點 | 測試 |
|---|---|---|
| 選用戶名稱並建立租戶 | `POST /v1/tenants`（`app/routers/tenants.py` `register_tenant`，取 `CurrentPrincipal`）→ `app/services/tenants.py` `create_tenant` | 2 個 |
| 配額就緒（依方案） | `create_tenant` 新增查 `Plan.code == "shared-mini"`：`plan_id` 與 `quota_apps`／`quota_cpu`／`quota_memory_mb` 自方案取值；查無方案列時 fallback 5／2000／2048（`main.py` lifespan 僅 `create_all`、不 seeding 方案，測試環境靠 fallback） | （同上，含方案與無方案兩路徑） |
| namespace 就緒 | `namespace = f"t-{username}"`（既有行為，測試斷言） | （同上） |

## 二、任務 1.39 Route 53 介面

**DoD 原文**（tasks.md:214）：「依〈介面定義 1〉產生並保證唯一；刪除後進入回收期；衝突時自動加後綴」（子網域配置本體在 `services/subdomains.py`，本包補 Route 53 這一層；〈介面定義 1〉表格原文未能取得，以既有的三個委派網域＋萬用記錄語義實作【不確定：若有額外欄位約定需再對照】）

| DoD 項目 | 後端落點 | 測試 |
|---|---|---|
| 委派網域與萬用記錄 | 新增 `app/services/route53.py`：`DELEGATED_ZONES = ("apps.hwyuan.uk", "tcp.hwyuan.uk", "node.hwyuan.uk")`、`WILDCARD_ZONES = ("apps.hwyuan.uk",)`、`Route53Error`、`DNSRecord`、`Route53Client` Protocol、`InMemoryRoute53Client`、`set/get/reset_route53_client()`、`ensure_wildcard_record`、`subdomain_needs_dns_record`、`upsert_subdomain_record`、`delete_subdomain_record` | 4 個（萬用記錄、tcp per-label 增刪、apps 不建 per-label、非委派網域拒絕） |
| 記錄管理 API | 新增 `app/routers/dns.py`（`prefix="/v1/dns"`）：`GET /zones`、`GET /records`、`POST /records`、`DELETE /records`；全部 `Depends(require_operator)`；變更寫 `AuditLog`（`dns.record.upsert`／`dns.record.delete`，`target` 為 FQDN）；`main.py` 註冊 `dns.router` | 3 個（zones 回應、非 operator 403、upsert→list→delete＋audit） |

## 三、任務 1.53 應用更新語義（PATCH /v1/apps/{id}）

**DoD 原文**（tasks.md:256）：「`PATCH /v1/apps/{id}` 支援 `replicas`、`resources`、`autoscaling`、`rebalance`；`:preview` 回傳費用變化與配額檢查；超過方案配額被拒；開啟 HPA 時不接受手動副本數」

| DoD 項目 | 後端落點 | 測試 |
|---|---|---|
| 支援 `autoscaling`／`rebalance` | `app/schemas.py` 新增 `AppAutoscaling`、`AppUpdate.autoscaling`／`rebalance`；`app/routers/apps.py` `update_app` 把 `autoscaling` 寫入 `run_options["autoscaling"]`，audit detail 記 `{"fields": [...], "rebalance": bool}` | 2 個（HPA 開啟＋run_options 落盤、rebalance 旗標寫 audit） |
| 超過方案配額被拒 | `update_app` 重算 `used_cpu`／`used_memory`（排除自身後再加候選值），超標回 **403**「變更超出配額：…」（沿用 `:preview` 語義） | 1 個（cpu 3000 > 2000 配額） |
| 開啟 HPA 時不接受手動副本數 | `update_app` 檢查 `run_options["autoscaling"]["enabled"]` 或本次 `body.autoscaling.enabled`，且有變更 `replicas` → **400**「HPA 已開啟，不接受手動副本數調整」 | （同上第 1 個） |
| `:preview` 費用變化與配額檢查 | 既有 `preview_app`，本包未改 | 既有測試 |

## 四、任務 1.54 節點操作與 rebalance

**DoD 原文**（tasks.md:258）：「`/v1/admin/nodes`（要求與實際用量、Pod 分佈）、cordon、drain；`/v1/admin/autoscaling/groups/{asg}` 修改最少／最多後 CA 採用新值；`/v1/admin/rebalance` 改門檻、立即執行、暫停與恢復；全部寫入 audit_logs」

| DoD 項目 | 後端落點 | 測試 |
|---|---|---|
| 要求與實際用量、Pod 分佈 | `app/models.py` `Node` 新增 `cpu_used_millicores`／`memory_used_mb`／`pod_count`；`NodeOut` 帶出三欄；遷移 `alembic/versions/d4e5f6a1540b_nodes_usage_and_rebalance_state_1_54.py` | 1 個 |
| cordon／drain | `app/routers/admin.py` 新增 `POST /nodes/{id}:cordon`（僅 active → cordoned）、`:uncordon`（僅 cordoned → active）、`:drain`（active\|cordoned → draining）；每次寫 `admin.node.cordon`／`.uncordon`／`.drain` AuditLog | 1 個（cordon→drain→拒絕非法轉移） |
| rebalance 改門檻、立即執行、暫停與恢復 | `RebalanceState` 表（`scope` 唯一；`"global"` 或 ASG 名）；`RebalanceRequest.action`（`plan`／`execute`／`pause`／`resume`，預設 plan 保向後相容）、`threshold_percent`；暫停時 plan／execute 回 **409**；audit action `admin.rebalance`（plan）／`.execute`／`.pause`／`.resume`，detail 記候選與門檻 | 3 個（pause→409→resume→plan、門檻持久化＋audit、execute 寫 `admin.rebalance.execute`） |
| `/v1/admin/autoscaling/groups/{asg}` 改最少／最多 | 既有端點，本包未改 | 既有測試 |

## 五、任務 1.62 stack API（`:update`／`:diff` 語義補強）

**DoD 原文**（tasks.md:276）：「`/v1/stacks:convert`、`/v1/stacks`、`:diff`、`:update`、匯出 compose、刪除（持久卷另外確認）；更新時只同步有變動的服务，具名卷資料保留；所有操作寫入 audit_logs」

| DoD 項目 | 後端落點 | 測試 |
|---|---|---|
| 只同步有變動的服務 | `app/routers/stacks.py` `:update` 比對新舊 services，分類 `added`／`removed`／`changed`／`unchanged` 寫入 audit detail（既有 `:update`／`:diff` 本體不動） | 1 個（web 改映像、db 未改、cache 新增） |
| 具名卷資料保留 | `:update` 中被移除且 `persistent` 的卷名寫入 `definition["retained_volumes"]`（聯集，不覆蓋）與 audit detail `retained_volumes`，不實際清除資料 | 1 個（移除 pgdata 後 retained_volumes 含 pgdata） |
| 其餘（convert／diff／匯出／刪除） | 既有實作，本包未改 | 既有測試 |

## 六、新增／修改檔案

- 新增：`app/services/route53.py`、`app/routers/dns.py`、`alembic/versions/d4e5f6a1540b_nodes_usage_and_rebalance_state_1_54.py`、`tests/test_workpkg_co.py`（19 個測試）
- 修改：`app/models.py`（`Node` 用量三欄＋`RebalanceState`）、`app/schemas.py`（`AppAutoscaling`／`AppUpdate`／`NodeOut`／`RebalanceRequest`／`RebalanceOut`）、`app/routers/apps.py`（`update_app` 守則＋audit detail）、`app/routers/stacks.py`（`:update` 差異分類＋卷保留）、`app/routers/admin.py`（cordon／uncordon／drain＋rebalance 四動作與門檻持久化）、`app/services/tenants.py`（配額取自 `Plan`）、`app/main.py`（註冊 `dns.router`）

## 七、未解決／【不確定】

- **新 alembic 遷移尚未對實際 PostgreSQL 執行**：只寫入檔案，未跑 `alembic upgrade head`（【不確定】能否直接在 prod `dev.db`／PostgreSQL 套用）。
- **〈介面定義 1〉表格原文未取得**：1.39 以三個委派網域＋`*.apps.hwyuan.uk` 萬用記錄語義實作，若該表另有欄位約定需再補。
- **Route 53 正式 client 未接**：目前預設 in-memory，正式 boto3 client 待基礎設施（IAM role）就緒後以 `set_route53_client()` 注入。
- **1.54 `/v1/admin/autoscaling/groups/{asg}` 改最少／最多後 CA 採用新值**：後端端點為既有實作，CA 實際採用未驗（叢集層，範圍外）。
- 本包前基線 291 passed、本包後 310 passed（+19，零破壞）；測試雜訊僅 Starlette `httpx2` 棄用警告，與本包無關。
