# WORKPKG-PG1（唯讀探查）：把租戶 c8818350d02170d02680 切到 shared-std

> 狀態：**唯讀探查完成，未改任何資料**。本文件僅為變更方案＋風險＋回退步骤，實際執行待 owner 核准。
> 探查時間：2026-12-18。租戶：`username=c8818350d02170d02680`、`namespace=t-c8818350d02170d02680`、tenant id `9d7f21a063c648f791541c4bb8ea541e`、trust_level=**new**、plan_id=**NULL**、quota_apps=5、quota_cpu=2000、quota_memory_mb=2048、现有 apps=4（未刪除）。
> DB：backend pod `backend-55fd6bfb7b-vlp6t`（ns `hwyuan-portal`）內 `/data/app.db`（SQLite）。

---

## 1. `plan_id` 怎麼被設置？有没有 API 可改？

**結論：没有任何 API／function 可以改既有租戶的方案（無 `assign_plan` 之类）；只能直接改 DB。**

- `tenant.plan_id` 只在租戶建立時被設置一次：`app/services/tenants.py` `create_tenant()`（L37–46）查 DB `plans` 表 `code='shared-mini'` 的列，把它的 `id`（UUID）填進 `plan_id`，並把該 plan 的 `quota_apps/quota_cpu/quota_memory_mb` 副本到 tenant 欄位；查不到就留 NULL＋硬編碼 fallback（5/2000/2048）。
- ** Production DB 的 `plans` 表是空的**（實查：`SELECT * FROM plans` → 0 列），所以所有租戶的 `plan_id` 都是 NULL。
- Router 面：`app/routers/tenants.py` 只有 POST（建立）／GET（me、by username）；`app/routers/admin.py` 有 `GET /v1/admin/tenants`（列表）但**沒有**任何改 tenant 方案／配額／trust 的端點。全 codebase 無 `assign_plan`、無 tenant PATCH/PUT。
- SQLite 的 FK  enforcement 是關的（實查 `PRAGMA foreign_keys` → 0），所以 `plan_id` 指向不存在的 plans 列不會被擋——但見 §5 的建議做法（先補 plans 列）。

### ⚠️ 關鍵語意：`plan_id` 該填什麼值
`app/services/quotas.py` `resolve_plan_id()`（L51–53）回傳 `tenant.plan_id or "shared-mini"`，然後直接丟給 `plans_data.get_plan()`——**那是查 `data/plans.yaml` 的 id（字串如 `shared-std`），不是查 DB plans 表**。`port_validation.py` L40 註解也明說「tenant.plan_id 通常是 DB Plan.id（UUID，不在 plans.yaml）→ get_plan 找不到」。而 `quotas.get_plan_limits()`／`check_app_count()` 在 get_plan 回 None 時是**直接擲 QuotaViolation（API→422/500），不 fallback**（只有 port_validation 會 fallback）。

→ **所以 `plan_id` 必须填 `plans.yaml` 的 id 字串 `shared-std`**，不能填隨機 UUID，否則 `GET /v1/quotas/limits`、`POST /v1/apps`（不帶 body.plan 時）都會噴錯。

## 2. 切方案時要同步改哪些欄位

Tenant 三個 quota 欄位是 **DB 層獨立檢查**（`apps.py` L126：`app_count >= tenant.quota_apps` → 403；L290–292 preview：used cpu/mem vs `quota_cpu`/`quota_memory_mb`），與 plans.yaml 的檢查（L132 `check_app_count`，422）**兩道並行**。 plans.yaml 是方案權威，但 DB 欄位不会自动跟隨——要手动同步：

| Tenant 欄位 | 現值 | 對應 plans.yaml shared-std | 改成 |
|---|---|---|---|
| `plan_id` | NULL | `id: shared-std` | `'shared-std'`（字串） |
| `quota_apps` | 5 | `max_apps: 10` | **10** |
| `quota_cpu` | 2000 | `quota.requests_cpu: "2"` ＝2000 millicores | **2000（不變）** |
| `quota_memory_mb` | 2048 | `quota.requests_memory_mib: 6144` | **6144** |

shared-std 其他放寬（自動生效，因為 resolve 後直接讀 plans.yaml，不需改 tenant）：image_max_size_mb 512→1024、volume_max_size_gib 5→20、max_external_ports 0→5、max_custom_domains 2→10、requests_storage_gib 1→20。

（可选、建议）在 `plans` 表補一列 `id='shared-std'`，讓 FK 不懸空、且 `usage.py` L75–76（账单頁 plan_code／月費顯示）查得到：`price_cents=0`（plans.yaml 全部 null，誠實原则）、`min_trust_level` 無任何 enforcement 程式碼（全 codebase 只在 models.py 出現），填 `standard` 不影響行為。

## 3. ⚠️ 關鍵風險：`requires_verification: true` × `trust_level=new`

**結論：改了 shared-std 但 trust_level 還是 new 的话，這個租戶用部署精靈建 app 會收到 403，必须列為未解決、回報 owner。**

機制（`app/routers/apps.py` L105–116，POST /v1/apps）：
- 仅当请求带 `body.plan` 时检查；`plan_entry["requires_verification"] and tenant.trust_level == TrustLevel.NEW` → **403**「方案「共享池・標準」需完成身分／付款驗證後才能使用（新帳號僅可使用 shared-mini）」。
- 前端 `DeployWizard.tsx`：L207–219 會從 `GET /v1/quotas/limits` 取 `plan_id` 並**預選**它（L217，不看是否可選）；L249–251 `planSelectable()` 對 trust=new 把 shared-std 標為不可選，但**預選仍會落在 shared-std**，送出時（L595 `plan: selectedPlanId`）→ 後端 403。使用者要每次手動改選 shared-mini 才能過——體驗上是「切方案＝建不了 app」。
- 不带 `body.plan` 的 API 呼叫不会触发 403，但精靈 always 送 plan，所以实质等于挡住。

**解法（三選一，owner 决定）：**
- **(a) 合法路：把手機驗證走完** → `POST /v1/account/verification/phone/start` ＋ `/phone/verify`（`abuse.py` `verify_phone_code()` L327–328 會把 trust_level new→standard 並同步 namespace 標籤）。注意：目前 SMS 是 `MockSmsSender`（骨架，不真送簡訊），驗證碼怎么給使用者要確認——這可能是另一个未解決項。
- **(b) DB 直接把 trust_level 改 `standard`**（跳過付款／手機驗證＝绕过商業規則，需 owner 明確核准）。
- **(c) 只改 plan、trust 留 new** → 如上，精靈建 app 會 403。**不建議**。

## 4. 要不要重套 ResourceQuota／LimitRange？

**結論：不用、也没有任何 backend 机制会做。**
- Namespace `t-c8818350d02170d02680` 目前**没有任何 ResourceQuota／LimitRange**（實查 `kubectl get resourcequota,limitrange -n t-c8818350d02170d02680` → No resources found）。
- Backend 没有套用的程式路徑：`plans_data.py` 註解寫「供 reconciler／API 在方案變更時套用 ResourceQuota／LimitRange 使用」，但全 codebase 沒有實際 apply 的程式碼；`WORKPKG-UA8.md` L31 明言「ResourceQuota 自動套用由 plan-controller（WORKPKG-CJ／EN／GW／KJ）與 gitops 側承擔，非 backend」。`app_reconciler` 只管 ArgoCD Application（app 層），不碰 namespace 配額物件。
- 所以切方案後**集群側無动作需要做、也無 trigger 可觸發**；若要集群層配額，是 gitops／operators 的另一个工作包。

## 5. 精確變更步骤（待核准後執行）

前置：備份 DB（例如 `kubectl -n hwyuan-portal cp backend-55fd6bfb7b-vlp6t:/data/app.db ./app.db.bak`，或 pod 內 python `sqlite3 .backup`；本包唯讀所以未做）。

### 变更 SQL（在 backend pod 內對 `/data/app.db`）
```sql
-- 1) 補 plans 列（FK 不懸空＋账单頁顯示用；冪等：先查再插）
INSERT INTO plans (id, code, name, price_cents, quota_apps, quota_cpu, quota_memory_mb, min_trust_level, windows_supported)
VALUES ('shared-std', 'shared-std', '共享池・標準', 0, 10, 2000, 6144, 'standard', 0);

-- 2) 切租戶方案＋同步 DB 配額欄位
UPDATE tenants
SET plan_id = 'shared-std',
    quota_apps = 10,
    quota_memory_mb = 6144
    -- quota_cpu 維持 2000（＝shared-std requests_cpu "2"），不需改
WHERE id = '9d7f21a063c648f791541c4bb8ea541e';
```
- 预期受影响列数：`plans` +1 列、`tenants` 1 列（`changes()`=1）。
- 执行方式範例：`kubectl -n hwyuan-portal exec -i backend-55fd6bfb7b-vlp6t -- python3 -c "<sqlite3 executescript>"`（pod 內無 sqlite3 CLI，用 python3）。
- 不需要重啟 backend（每请求讀 DB；plans.yaml 也是惰性載入但未被改）。

### 回退 SQL（還原原值）
```sql
UPDATE tenants
SET plan_id = NULL,
    quota_apps = 5,
    quota_memory_mb = 2048
    -- quota_cpu 原值即 2000，不變
WHERE id = '9d7f21a063c648f791541c4bb8ea541e';

DELETE FROM plans WHERE id = 'shared-std';
```
回退後租戶回到「未绑定方案→預設 shared-mini」語意（`resolve_plan_id` fallback），与变更前完全等價。

### 驗證方法
1. DB：`SELECT plan_id, quota_apps, quota_cpu, quota_memory_mb, trust_level FROM tenants WHERE id='9d7f...'` → `shared-std / 10 / 2000 / 6144 / new`（或 standard，若做 §3）。
2. API（用該租戶 token）：`GET /v1/quotas/limits` → `plan_id="shared-std"`、`image_max_size_mb=1024`、`volume_max_size_gib=20`、`requests_storage_gib=20`（不再 422/500）。
3. 公開端點：`GET /v1/plans/shared-std` → 200。
4. 风险确认：以 trust=new 呼叫 `POST /v1/apps` 带 `plan:"shared-std"` → 应得 403（這就是 §3 未解決項的直接證據）；trust 升級後再測应 201/正常流程。
5. 账单頁：`GET /v1/usage/summary` → `plan_code="shared-std"`、`plan_base_price_cents=0`。

## 6. 未解決／需 owner 决定

1. **trust_level=new × shared-std 的 403**（§3）：選 (a) 走手機驗證（且需確認 MockSmsSender 下驗證碼取得方式）、(b) 直接 DB 升 standard、还是 (c) 维持现状（精靈建 app 会 403）。**在决定前不建议执行变更**——切了之后该租户实际上建不了新 app。
2. `plans` 表要不要補列（建议補，见 §5；不補则 FK 懸空但 SQLite 不擋、且账单頁 plan_code 顯示為空）。
3. 集群層 ResourceQuota／LimitRange 是否要在這個 namespace 落地（目前完全没有；屬 gitops／operators 侧，非本包）。
