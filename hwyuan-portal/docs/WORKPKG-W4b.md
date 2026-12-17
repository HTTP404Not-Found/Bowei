# WORKPKG-W4b — 1.53 租戶應用總量配額檢查（POST /v1/apps × plans.yaml `max_apps`）

日期：2026-12-17（CST）
範圍：小范围修补——只做 W4 拆出的 1.53 租戶維度總量配額一項（W4 原版因 repetition loop 失敗、未寫檔，本包重做）。
限制遵守：未改 STATUS-MATRIX.md；`routers/apps.py` 只加一小段（V1b／V4 等包已改過該檔，先讀最新版再動）；未大重寫任何檔。

## 一、問題描述

任務 1.53 的 quota checks 原本只驗「單項上限」（映像大小、卷大小、單副本 cpu/mem、自訂網域數量——見 `backend/app/services/quotas.py`），**沒有租戶維度的應用總量聚合**對照方案配額：

- `routers/apps.py` `create_app` 既有檢查只靠 DB 欄位 `Tenant.quota_apps`（default 5，建租户时從 Plan 表 seed），**不看 `plans.yaml` 權威來源**；方案若未 seed 到 DB（`tenant.plan_id=None` → resolve 为 shared-mini），方案層配額形同虛設。
- `plans.yaml` 6 個方案没有任何「應用總量」欄位。

## 二、改了哪些檔

### 後端

| 檔案 | 改動 |
|---|---|
| `backend/data/plans.yaml` | 每方案新增可選欄位 `max_apps`（整數＞0）：shared-mini **5**（＝Tenant.quota_apps 默认值）、shared-std **10**、shared-pro **20**、dedicated-linux **30**、dedicated-gpu **10**、dedicated-win2022 **10**。**全部【推定】值，待 owner 確認**（与 `volume_max_size_gib`／`max_custom_domains` 同一標注慣例）；檔頭欄位說明同步更新。 |
| `backend/app/services/plans_data.py` | `validate_plan` 新增可選欄位驗証：`max_apps` 存在時必須為整數＞0（与 `max_custom_domains` 同款模式；缺省不驗，向後相容）。 |
| `backend/app/services/quotas.py` | ① `PlanLimits` 新增 `max_apps: Optional[int] = None`（带默认值，不破既有构造）；② `get_plan_limits` 讀取 `plan.get("max_apps")`；③ 新增 `check_app_count(tenant, count, plan_id=None)`：`count` 为「含欲新增在內」的租戶現有應用總數（软删除不計），超過方案 `max_apps` 擲 `QuotaViolation(kind="租戶應用總量")`（API → 422）；`plan_id` 覆寫＝建立应用带 `body.plan` 时以所选方案为准，否则走 `resolve_plan_id`（未绑定回 shared-mini）；方案代号失效直接报错不猜測（与 `get_plan_limits` 同款）。`max_apps` 未設定時不限制（可選欄位、向後相容）。 |
| `backend/app/routers/apps.py` | `create_app` 在既有 `Tenant.quota_apps`（403）检查后**加一小段**：`quota_svc.check_app_count(tenant, app_count + 1, plan_id=body.plan)`，`QuotaViolation` → 422。其餘邏輯（高風險映像、方案验证、dispatch、subdomain、audit、event、reconciler）未動。 |
| `backend/tests/test_workpkg_w4b.py` | **新檔**，12 案例（見下）。 |

### 未動

- `preview_app`／`update_app` 的既有 quota checks（1.53 preview 已用 `tenant.quota_apps` 做 `apps` 維度檢查）——本包只補 **POST 建立路徑的方案層聚合**，不擴大範圍；若 owner 要 preview 也改吃 plans.yaml `max_apps`，屬后续工作。
- 前端、gitops、STATUS-MATRIX.md。

## 三、測試案例（test_workpkg_w4b.py，12 案例）

**資料層（3）**：6 方案全部声明有效 `max_apps`；`max_apps: 0` 拒绝（PlanSchemaError）；`max_apps: "many"`（非整數）拒绝。

**服務層（5）**：恰达上限（5＝shared-mini）通过；超限（6）擲 `QuotaViolation` 含 kind/limit/plan_id；`plan_id` 覆寫 shared-pro（20）——6 个通过、21 个拒绝；未知方案代号报错（kind="plan"）；`max_apps` 缺省时不限制（monkeypatch 模拟旧方案档，向後相容）。

**API 层（4）**：`tenant.quota_apps` 放大到 100 让方案层成为瓶颈——建满 5 个后第 6 个 POST → **422**「租戶應用總量」；软删除 1 个后总数回 4 → 新建通过（删除不占总额）；`body.plan=shared-pro`（trust=STANDARD）→ 以所选方案 20 为准，6 个全 201；回归——DB 层 `quota_apps=1` 时仍先回 **403**「已達應用數量配額」（403 先于 422 的既有语义不变）。

## 四、验证结果

- `pytest tests/test_workpkg_w4b.py`：**12 passed**（0.95s）。
- 全 suite `pytest -q`：**780 passed**（39s，无回归；plans.yaml 变更通过全部 `test_plans_data.py`／`test_plans_api.py` 既有验証）。
- 全离线：in-memory SQLite＋TestClient＋真实 plans.yaml，零集群呼叫、零網路。

## 五、遗留／待 owner

1. `max_apps` 六方案数值全部【推定】，待 owner 确认（尤其 shared-mini 5 是否与计费层定位一致）。
2. `Tenant.quota_apps`（DB）与 plans.yaml `max_apps`（权威）双轨并存：本包语义＝DB 层先挡（403）、方案层再验（422）；若要单一权威来源，需后续统一（影响面大，不在本包）。
3. preview／PATCH 路径是否也要改吃 `max_apps`：待 owner 决定。