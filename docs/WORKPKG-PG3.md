# WORKPKG-PG3：tenant.plan_id 設 'shared-pro'（最高方案）＋驗證

日期：2026-12-18　範圍：portal backend DB（`/data/app.db`，namespace `hwyuan-portal`，deploy/backend）。
来源：接續 PG1（查清 `quotas.resolve_plan_id(tenant)` = `tenant.plan_id or 'shared-mini'`）與 PG2（trust_level/quota 已升）。本包只改 tenants 一列的 `plan_id`，未動程式碼／plans.yaml／集群。

## 1. 做了什麼

### 1.1 備份（先做）

- `kubectl exec -n hwyuan-portal deploy/backend -- cp /data/app.db /data/app.db.bak-pg3`
- 備份完成後才動 DB（`app.db` 與 `app.db.bak-pg3` 同 size 634880 bytes；另有 PG2 的 `app.db.bak-pg2` 未動）。

### 1.2 UPDATE tenants（python sqlite3，backend pod 內執行）

```sql
UPDATE tenants SET plan_id='shared-pro' WHERE id='9d7f21a063c648f791541c4bb8ea541e'
```

- `rows_affected: 1`。
- 值為 plans.yaml 的 **id 字串** `'shared-pro'`（非 UUID；DB `plans` 表空、SQLite FK enforcement 關閉，故不違反約束）。
- 執行前該列 `plan_id` 為 NULL（BEFORE 回讀確認），執行後為 `'shared-pro'`（AFTER 回讀確認）。

### 1.3 程式碼層驗證（backend pod 內 import）

- 模組路徑：`app.services.quotas`（`/app/app/services/quotas.py`）。
- `get_plan('shared-pro')` → **非 None**，回傳完整 plan dict：
  - `name='共享池・進階'`、`tier='shared'`、`requires_verification=True`
  - `max_apps=20`、`max_external_ports=20`、`image_max_size_mb=2048`、`volume_max_size_gib=100`、`max_custom_domains=50`
  - `quota`：requests_cpu 4 / limits_cpu 8、requests_memory_mib 12288 / limits 24576、pods 40 等
- `resolve_plan_id(tenant)`（stub tenant，plan_id='shared-pro'）→ `shared-pro`，證明租戶级方案解析不再落到預設 `shared-mini`。

## 2. 改了哪些檔

| 位置 | 變更 |
|---|---|
| backend pod `/data/app.db` | tenants 一列（`plan_id`：NULL → `'shared-pro'`） |
| backend pod `/data/app.db.bak-pg3` | 新建（更新前備份，保留未動） |
| `docs/WORKPKG-PG3.md` | 本檔 |

未改：任何程式碼、plans.yaml、K8s 資源。未寫 audit_logs（本包任務清單未要求；PG2 已有 upgrade_trust_quota 記錄）。

## 3. 驗證結果

- ✅ **SELECT 回讀通過**：BEFORE `('9d7f21a0…', None)` → AFTER `('9d7f21a0…', 'shared-pro')`，rows updated = 1。
- ✅ **get_plan('shared-pro') 非 None**，數值與 plans.yaml 預期一致（max_apps 20、image 2048MB、volume 100GiB、custom_domains 50）。
- ✅ **resolve_plan_id 回傳 'shared-pro'**（租戶级 plan 解析生效）。
- 注意：`requires_verification=True` 仍由 trust_level 處理（PG2 已設 TRUSTED），不受本包影響。

## 4. 回退（本次未執行，僅備忘）

出錯時（本次無誤，未執行）：

```sql
UPDATE tenants SET plan_id=NULL WHERE id='9d7f21a063c648f791541c4bb8ea541e'
```

或還原備份：`cp /data/app.db.bak-pg3 /data/app.db`（注意會一併抹掉 PG2 之後的任何变更）。