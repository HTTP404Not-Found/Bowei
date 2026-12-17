# WORKPKG-RZ｜後端 DB 持久化（SQLite 搬 PVC）

- 日期：2026-12-17
- 問題（RD／RN 提出）：backend 用 pod 內 `sqlite:////tmp/dev.db`（無 PVC）→ pod 重啟就丟租戶／應用／稽核資料。RN 建的租戶列（`yuenhowai20050213`，sub `a861f380-…`）即因此遺失過。
- 結果：**通過**。SQLite 落 gp3 PVC、舊資料全數搬移、刪 pod 驗證不丢、API 200、gitops 已同步（ArgoCD `platform-portal` Synced/Healthy）。

## 做了什麼

1. **PVC**：`hwyuan-portal/backend-data`（gp3、1Gi、RWO、WaitForFirstConsumer）。
2. **Deployment 改線**（lab-override 與 gitops 兩份同步改）：
   - `DATABASE_URL`：`sqlite:////tmp/dev.db` → `sqlite:////data/app.db`
   - volumeMount `/data` ← PVC `backend-data`
   - `strategy: Recreate`：RWO 单副本下 RollingUpdate 會讓新 pod 搶不到挂载死鎖（先杀旧再启新）
   - pod `securityContext.fsGroup: 10001`：EBS CSI 将卷根目录 group 设成 10001，与 `runAsUser: 10001` 对齐可写（实mount 后 `/data` 为 `root:appuser` drwxrwsr-x，无需 root/initContainer）
3. **資料搬移**（新 DB 由啟動時 `Base.metadata.create_all` 建表——main.py lifespan；與旧 DB 同程式碼、schema 一致，无需 alembic）：
   - 旧 pod `/tmp/dev.db` 先 `kubectl cp` 留存本機
   - 新 pod 起来後 `kubectl cp` 旧 DB 进 `/tmp/old.db`，pod 內 sqlite3 `ATTACH` 逐表 `INSERT OR IGNORE`（取两表共同欄位交集）
   - 搬移結果：tenants 2、wallet 4、audit_logs 7、subdomains 2（共 15 列）；`yuenhowai20050213`／`t-yuenhowai20050213`／sub `a861f380-7091-7020-d60b-30439f368174` 在列
4. **gitops 同步**：`hwyuan-gitops/platform/portal/`（backend.yaml 含 PVC、kustomization/namespace/rbac）推上 git-source repo（commit `f89fed1`）；ApplicationSet 自动生成 `platform-portal` Application，狀態 **Synced/Healthy**。此後 backend Deployment 由 ArgoCD 管理。

## 改了哪些檔

| 檔案 | 變更 |
|---|---|
| `hwyuan-portal/deploy/lab-override/backend.yaml` | 新增 PVC `backend-data`；Deployment 加 Recreate strategy、fsGroup 10001、`/data` mount、DATABASE_URL 改 `sqlite:////data/app.db` |
| `hwyuan-gitops/platform/portal/backend.yaml` | 同上（與 lab-override 同步；已推送 git-source，commit `f89fed1`） |
| `docs/WORKPKG-RZ.md` | 本文件 |

未改 `STATUS-MATRIX.md`（依任務規則）。

## 驗證（實跑輸出）

1. **寫一筆 → 刪 pod → 資料還在**：
   - 迁移後用 app ORM 写入 marker：`apps` 一列（`rz-pvc-check`，id `0df7246a…`，tenant `test`）＋ `audit_logs` 一列（action `rz.persistence_check`）
   - `kubectl delete pod backend-6766d988d7-5kz2w` → 新 pod `backend-6766d988d7-kxzll` 起来後查 `/data/app.db`：22 張表、tenants=2（含 `yuenhowai20050213`）、apps=1（marker 在）、audit 含 `rz.persistence_check`、subdomains=2；且 `/tmp/dev.db` 已不存在（舊路徑弃用确认）
2. **API**（port-forward svc/backend，Cognito SRP token）：
   - `test@example.com`（sub `28e123b0…`）：`GET /health` → 200；`GET /v1/apps` → **200**，回 marker app 一筆（租户 lookup 经迁移后的 cognito_sub 正常）
   - **補充要求（yuenhowai20050213，sub `a861f380…`）**：`GET /v1/apps` → **200 `[]`**（租戶列在、無應用）；`GET /v1/billing/balance` → **200** `{"tenant_id":"ec60d811…","balance_cents":0,"low_balance_alert_cents":1000}`（wallet 列已迁移）
3. **gitops**：ArgoCD `platform-portal` = Synced/Healthy @ `f89fed1`；live Deployment 确认 `DATABASE_URL=sqlite:////data/app.db`、`Recreate`、`fsGroup=10001`。

## 備註／風險

- **Recreate strategy 的代价**：更新镜像时会有数秒 downtime（旧 pod 先杀）。单副本 lab 可接受；正式环境应换 PostgreSQL＋Secret 注入（`deploy/README.md` 原有註解保留）。
- 旧 `/tmp/dev.db` 未删（随旧 pod 消失）；本机留存副本于 scratch（24h 自动清理）。
- Cognito 测试账号（`test@example.com`、`a861f380…`）依 lab 既有模式（`lab/cognito-test/srp_auth.py`）重设随机密码取 token 验证；token 只落 scratch 暂档、未写入任何文件／输出，验证后删除。
- `platform-portal` 纳入 ArgoCD 后具 selfHeal：后续手改 backend Deployment 会被 revert，改动一律走 git（lab-override 与 gitops 两份保持同步）。