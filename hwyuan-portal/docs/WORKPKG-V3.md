# WORKPKG-V3｜admin console 4 tab 真路由＋真 API＋cluster→DB 節點同步

日期：2026-12-17（Asia/Taipei）
範圍：`hwyuan-portal/frontend`、`hwyuan-portal/backend`、`lab/rc4-git/work/platform/portal`、`hwyuan-portal/deploy/lab-override`
約束：不改 hwyuan-site、不改 STATUS-MATRIX.md；繁體中文。

## 1. 問題起点（UA10／UB／TB 審計發現）

1. AdminShell 4 個 tab 是 `href="/admin"` 死連結（前期已修：真路由＋pathname 高亮）。
2. admin 頁有 MOCK_NODES/MOCK_EVENTS fallback（已移除，各頁只有 loading／error／empty／data 四態，`lib/mock-data.ts` 未被 import）。
3. DB `nodes`／`autoscaling_groups` 表 0 筆：全 repo 無人寫 cluster→DB 同步，`GET /v1/admin/nodes` 回 `[]`。
4. 租戶分頁後端無清單端點（UA10-B6 缺口）。

## 2. 後端：cluster→DB 同步（本包核心）

### 新檔案
- `backend/app/services/node_sync.py`
  - `sync_nodes(db, runner=None)`：`kubectl get nodes -o json` → upsert `Node` 表
    （natural key＝`Node.name`）；`kubectl get --raw /apis/metrics.k8s.io/v1beta1/nodes`
    → 實際用量（cpu millicores／memory MiB）；`kubectl get pods -A -o json` → 每節點 pod 數。
  - **graceful degradation**：metrics／pods 任一失敗→保留舊用量、`usage_available`／
    `pod_counts_available` 標記 false、不中斷同步、錯誤列進 summary.errors。
  - 狀態保護：`draining` 不被同步結果覆蓋；集群消失的節點標 `removed`（不删列，留稽核軌跡）。
  - 不用 `cluster_executor.nodes()`：其 `build_nodes_command` 回 `-o wide` 文字，無法穩定解析；
    node_sync 自带 runner（可注入、可測）。
- `backend/app/jobs/node_sync.py`
  - `run_once(db)`／`run_forever()`／`start_background_scheduler()`（daemon thread，
    `NODE_SYNC_ENABLED=true` 才啟動）／CLI（`--once`／`--loop`／`--interval`）。
  - 排程器稽核 actor＝`"system"`；手動端點用真實 `operator.sub`。
- `backend/tests/test_node_sync.py`（13 條）：fake runner 注入 kubectl JSON，測 quantity
  解析（含 metrics API 實際的 nanocores 格式 `585123644n`）、upsert、degradation、removed、
  `POST /nodes:sync`、`GET /tenants`、require_operator 403。

### 修改
- `backend/app/routers/admin.py`
  - `POST /v1/admin/nodes:sync`（require_operator）：立即同步一輪，回
    `{created,updated,removed,usage_available,pod_counts_available,node_count,errors}`，
    寫 AuditLog `action="admin.node_sync"`。
  - `GET /v1/admin/tenants`（require_operator，UA10-B6）：列 Tenant 表（`list[TenantOut]`，
    按 created_at 排序）。
- `backend/app/main.py`：lifespan 注入 node sync 背景排程器（retention purge 之後、
  `aclose_exec_client()` 之前）。

### 部署 env（gitops＋lab-override 兩邊一致）
- `NODE_SYNC_ENABLED="true"`、`NODE_SYNC_INTERVAL_SECONDS="60"`（背景排程每 60 秒一輪）。

## 3. 前端

- 真路由（前期完成，本包複验）：`/admin`（營運）、`/admin/nodes`、`/admin/tenants`、
  `/admin/abuse`、`/admin/audit`；AdminShell `usePathname` 精確比對高亮。
- `frontend/lib/api.ts`
  - `fetchTenantList()`：改打 `GET /v1/admin/tenants`（新端點）。
  - 新增 `syncAdminNodes()` → `POST /v1/admin/nodes:sync`＋`ApiNodeSyncSummary` 型別。
- `frontend/app/admin/nodes/page.tsx`：header 加「同步集群」按鈕
  （`data-testid="nodes-sync-button"`）＋同步結果訊息（`nodes-sync-msg`）；空狀態文案
  更新為指向同步机制。
- `frontend/app/admin/tenants/page.tsx`：移除「後端無租戶清單端點（已知缺口）」空狀態，
  改真資料渲染＋空清單顯示空狀態（`tenants-empty`）。無 mock fallback。
- `frontend/app/admin/page.tsx`：空狀態文案更新（指向同步机制）。

## 4. GitOps／RBAC／映像

- `lab/rc4-git/work/platform/portal/rbac.yaml`：ClusterRole 補 `metrics.k8s.io` nodes
  get/list（`kubectl top`／metrics API 所需）。
- `lab/rc4-git/work/platform/portal/backend.yaml`：NODE_SYNC env＋image digest 釘選。
- git 歷史（origin/main）：`2d279ac`（V3 主體）→ `dea40dc`（V4 v16，共享樹重建含 V3）→
  `803c7e4`（V3 r4）。daemon repo 以 `kubectl cp` seeding，Argo `platform-portal` 同步。
- 映像（ECR，linux/amd64 buildx）：
  - backend `v3-20261217-r4`＝`sha256:7ef5ebe5b4c8076468346a0f71eb1e34a33ffd6232e744ccc8676b1571bb725c`（**现部署**；
    r1/r2/r3 為迭代中间版：r2 補 V4 共享樹、r3 改 metrics `--raw`、r4 補 nanocores 解析）。
  - frontend `v3-20261217`＝`sha256:0b95203a32efe278e5e183702b6cfe4fe6b0ed9be4b08fd96a5193457b6fdc48`（**现部署**，
    `kubectl set image`；frontend 不在 platform-portal kustomization，無 Argo 管理）。
- 踩坑記錄：
  1. pod 内 kubectl（v1.37.3）的 `top` plugin 不认 `-o json` → 改 `kubectl get --raw
     /apis/metrics.k8s.io/v1beta1/nodes`（回傳 NodeMetricsList JSON，結構相同）。
  2. metrics API 的 CPU 是 nanocores（`585123644n`）→ 解析器補 n/u/µ/m 后缀。
  3. git daemon 顶层 bare repo 與 `kubectl cp` 投递的巢狀 `.git` 并存；Argo 實際讀到
     最新 commit（以 `status.sync.revision` 為準）。

## 5. 験証結果（全部通過）

| 項 | 結果 |
|---|---|
| backend pytest 全量 | **751 passed**, 1 warning in 37.36s |
| node_sync 専項 | 13 passed |
| frontend `tsc --noEmit` | 零錯誤 |
| frontend `next build` | ✓ Compiled successfully |
| backend rollout | r4 digest `7ef5ebe5…` Running 1/1 |
| frontend rollout | `0b95203a…` Running 1/1 |
| 真 token（租戶池 test@example.com ∈ operators，SRP）E2E | 見下表 |
| 前端 5 路由 | `/admin`、`/admin/nodes`、`/admin/tenants`、`/admin/abuse`、`/admin/audit` 全 200 |

真 token E2E（pod 内 localhost，Bearer）：

- `POST /v1/admin/nodes:sync` → **200** `{created:0, updated:5, removed:0, usage_available:true, pod_counts_available:true, node_count:5, errors:[]}`
- `GET /v1/admin/nodes` → **200**，5 節點帶真用量：
  - ip-172-31-0-41｜active｜cpu 603m｜mem 3386MiB｜27 pods｜us-west-2c
  - ip-172-31-30-184｜active｜cpu 984m｜mem 3260MiB｜31 pods｜us-west-2b
  - ip-172-31-38-199｜active｜cpu 1730m｜mem 3917MiB｜32 pods｜us-west-2a
- `GET /v1/admin/tenants` → **200**（真租戶資料，含 quota 欄位）
- `GET /v1/admin/abuse-reports` → **200** `[]`（空陣列→前端顯示空狀態，無假資料）
- `GET /v1/admin/audit-logs` → **200**（含 `admin.node_sync` 稽核 entry，actor＝真實 operator sub）

## 6. 已知缺口／後續

- `autoscaling_groups` 表仍無 list 端點（UA10-B4）：nodes 頁 ASG 表只能由
  `GET/PATCH /v1/admin/autoscaling/groups/{asg_name}` 單筆查询 upsert；要全量列表需另開端點。
- ALB `x-amzn-oidc-accesstoken` header 路徑：後端驗簽代码路徑存在（auth.py，v10 起），
  但完整 ALB E2E 需 operators 池 live token／瀏覽器 MFA 流程，本包以租戶池 Bearer token
  完成等效驗証（同一 `require_operator` 路徑）。
- 排程器每 60 秒一輪同步；metrics 不可用時用量保留舊值（graceful degradation，已測）。
- `deploy/lab-override/rbac.yaml` 與 gitops 兩份需保持同步（本包兩邊都已補 metrics.k8s.io）。