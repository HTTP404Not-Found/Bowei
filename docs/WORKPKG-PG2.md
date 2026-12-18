# WORKPKG-PG2：租戶 c8818350d02170d02680 升最高權限（trust_level→TRUSTED＋quota 拉到 shared-pro 級）

日期：2026-12-18　範圍：portal backend DB（`/data/app.db`，backend pod `backend-55fd6bfb7b-vlp6t`）。
来源：使用者明確要求「直接給我最高權限」；本包只改 tenants 一列＋補一筆 audit_logs，未動程式碼／集群。

## 1. 做了什麼

### 1.1 備份（先做）

- `kubectl -n hwyuan-portal exec deploy/backend -- cp /data/app.db /data/app.db.bak-pg2`
- 備份完成後才動 DB（兩檔同 size 626688 bytes）。

### 1.2 UPDATE tenants（python sqlite3，backend pod 內執行）

```sql
UPDATE tenants SET trust_level='TRUSTED', quota_apps=20, quota_cpu=4000, quota_memory_mb=12288
WHERE id='9d7f21a063c648f791541c4bb8ea541e'
```

- `rows_affected: 1`；值取自 plans.yaml `shared-pro`（max_apps 20；requests_cpu 4 → 4000m；requests_memory_mib 12288）。
- **plan_id 刻意未碰**：DB `plans` 表 0 列，plan_id 有 FK 約束；實際方案是 per-app `run_options.plan`，受 trust_level 限制（`requires_verification` × TRUSTED 已解除，routers/apps.py L109 的 403 不再觸發）。
- quota 新值同時解除 routers/apps.py L126（app_count ≥ quota_apps）與 L290–292（cpu/memory）的擋限。

### 1.3 audit_logs（先查 columns 再寫入）

欄位：`id, tenant_id, actor, action, target, detail(JSON), created_at(default)`；必填欄位清楚，故直接寫入：

- `id=ff5bc6e120ef45cd90aaa07f49b34893`、`tenant_id=9d7f21a063c648f791541c4bb8ea541e`、`actor=admin`、
  `action=tenant.upgrade_trust_quota`、`target=tenants:9d7f21a063c648f791541c4bb8ea541e`、
  `detail={"pkg":"PG2","before":{NEW,5,2000,2048},"after":{TRUSTED,20,4000,12288},"reason":"user requested max permissions; shared-pro level"}`。
- 寫入後 SELECT 回讀確認成功。

## 2. 改了哪些檔

| 位置 | 變更 |
|---|---|
| backend pod `/data/app.db` | tenants 一列（trust_level/quota_apps/quota_cpu/quota_memory_mb）＋ audit_logs 新增一列 |
| backend pod `/data/app.db.bak-pg2` | 新建（更新前備份，保留未動） |
| `docs/WORKPKG-PG2.md` | 本檔 |

未改：任何程式碼、plans.yaml、K8s 資源、`plan_id` 欄。

## 3. 驗證結果

- ✅ **SELECT 回讀通過**：`('9d7f21a0…', 'c8818350d02170d02680', 'TRUSTED', 20, 4000, 12288, None)` — 四欄全部為預期新值，plan_id 維持 NULL。
- ✅ audit_logs 回讀通過（見上）。
- ⚠️ **GET /v1/tenants/me 未驗證**：拿不到該租戶 token。auth 走 AWS Cognito（tenants 表只有 `cognito_sub`，DB 內無 API key/token 欄位，portal.db 為空档），無法在本地簽 token 打 API。間接驗證：門檻邏輯（L109/L126/L290–292）只讀這四欄，DB 值已確認到位。

## 4. 回退（本次未執行，僅備忘）

出錯時（本次無誤，未執行）：

```sql
UPDATE tenants SET trust_level='NEW', quota_apps=5, quota_cpu=2000, quota_memory_mb=2048
WHERE id='9d7f21a063c648f791541c4bb8ea541e'
```

或還原備份：`cp /data/app.db.bak-pg2 /data/app.db`（注意會一併抹掉 audit_logs 該筆）。
