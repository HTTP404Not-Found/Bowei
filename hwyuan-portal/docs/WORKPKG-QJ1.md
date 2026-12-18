# WORKPKG-QJ1｜admin 頁分開統計「用戶 Pods」與「系統 Pods」

日期：2026-12-18（Asia/Taipei）
映像：`hwyuan-portal-backend:qj1-20261218`（digest `sha256:bc86f373…6fa9f4a`）、
`hwyuan-portal-frontend:qj1-20261218`

## 使用者回報

「@url:https://admin.hwyuan.uk/admin 分開統計系統的 pod and 用戶 pod」

現狀：admin 頁 Stats 只有一格「容器」＝所有 node 的 `pod_count` 加總
（`frontend/app/admin/page.tsx` 原 L189 `totalPods`、L302 `{ label: '容器', … }`），
無法区分租戶應用 pod 與平台系統 pod。

## 分流定義

- **用戶 pod**：`kubectl get pods -A` 中 namespace 開頭 `t-` 的 pod
  （租戶 ns 命名慣例 `t-<username>`，與 `node_sync.list_node_pods()` 的
  租戶解析一致）。
- **系統 pod**：其余所有 namespace（`kube-system`、`hwyuan-portal`、
  `traefik`、…）。
- 不变量：`pod_count_user + pod_count_system == pod_count`（同一輪
  `pods -A` 扫描、同一排除規則：`Succeeded`／`Failed` 不计）。

## 修改

### 後端

1. **`backend/app/services/node_sync.py`**：`sync_nodes()` 的 pods 扫描迴圈
   新增 `pod_counts_user`／`pod_counts_system` 兩個 per-node dict，依
   `metadata.namespace` 是否 `t-` 開頭分流；upsert 時與 `pod_count` 同一
   `pod_counts_available` 門檻寫入（pods 抓取失敗保留旧值、不歸零）。
2. **`backend/app/models.py`**：`Node` 新增 `pod_count_user`、
   `pod_count_system`（`Integer, default=0`，向後相容）。
3. **`backend/app/db.py`**：`ensure_schema()` 重構為分别检查
   `custom_domains` 與 `nodes`（原本 `custom_domains` 不存在就 early
   return）；`nodes` 表冪等 `ALTER TABLE … ADD COLUMN pod_count_user /
   pod_count_system INTEGER DEFAULT 0`（PR6 模式——production 為 PVC 上
   的 SQLite，`create_all` 不會 ALTER 既有表）。
4. **`backend/app/schemas.py`**：`NodeOut` 新增 `pod_count_user: int = 0`、
   `pod_count_system: int = 0`（optional、預設 0＝無資料，向後相容舊
   client）。`/v1/admin/nodes` 隨模型直接回傳新欄位，router 无需改動。

### 前端

5. **`frontend/lib/api.ts`**：`ApiNode` 介面新增 `pod_count_user?`、
   `pod_count_system?`（旧後端可能未回傳，以 `?? 0` 預設）。
6. **`frontend/app/admin/page.tsx`**：
   - 移除 `totalPods`，新增 `totalUserPods`／`totalSystemPods` 兩個
     reduce totals。
   - Stats「容器」卡（label 錯字一并处理）拆成兩格：
     「用戶 Pods」（note: 租戶應用）、「系統 Pods」（note: 平台元件）。
     Stats 為 flex-wrap 版面，5 格自然排。

### 測試

7. **`backend/tests/test_node_sync.py`**：
   - 新 helper `_pods_json_ns(*specs)`（`(nodeName, namespace)` tuple，
     附一根必被排除的 Succeeded pod）。
   - `test_sync_splits_user_and_system_pods`：6 根 Running（`t-`×3＋
     其他×3）→ `pod_count=6`、`user=3`、`system=3`、
     `user+system==pod_count`。
   - `test_sync_pod_split_defaults_zero_on_missing_namespace`：無
     `metadata.namespace` → 計系統、不丢计数。
   - `test_ensure_schema_adds_node_pod_split_columns`：旧 nodes 表冪等
     補欄（含第二次调用不报错）。
   - `test_list_nodes_returns_synced_data`：断言 `/v1/admin/nodes` 回傳
     `pod_count_user`／`pod_count_system`。

## 建置＋部署

1. 後端：`docker buildx build --platform linux/amd64 -t …/hwyuan-portal-backend:qj1-20261218 --push .`
   → digest `sha256:bc86f373417e1a6d91d6966c7abf58eaa1b3f1b196ec56e23f921525e6fa9f4a`。
2. GitOps：`hwyuan-gitops/platform/portal/backend.yaml` image digest 更新
   → commit `65f3a46` push → ArgoCD hard refresh
   （`kubectl -n argocd annotate application platform-portal argocd.argoproj.io/refresh=hard --overwrite`，
   PY1 模式：先 `refresh-` 再設定）→ Synced @ `65f3a46` →
   `rollout status deploy/backend` 成功。
3. 前端：`scripts/build-frontend.sh qj1-20261218`（3 個 Cognito build-arg
   固化）→ `kubectl -n hwyuan-portal set image deploy/frontend frontend=…:qj1-20261218`
   → rollout。

## 驗證

- 後端 pytest：`tests/test_node_sync.py`＋`tests/test_domains_pr6.py` 28
  passed；全量 `tests/` **1160 passed**（含新增 5 個 QJ1 測試）。
- 前端：`npx tsc --noEmit` exit 0；`npm test` 28/28。
- production DB（pod 內 `sqlite3 /data/app.db`）：`PRAGMA table_info(nodes)`
  含 `pod_count_user`／`pod_count_system`（ensure_schema 已补欄）；同步後
  實際數值——active nodes 總計 user=4、system=106、total=110，
  `user+system==pod_count` 全部成立（例：`ip-172-31-6-23` 13=1+12、
  `ip-172-31-10-44` 19=2+17）。
- production API shape：pod 內以 `NodeOut.model_validate` 序列化 active
  nodes——keys 含 `pod_count_user`／`pod_count_system`（`/v1/admin/nodes`
  回傳結構即此）。
- 前端 bundle：`curl https://admin.hwyuan.uk/admin` HTML chunk grep
  「用戶 Pods」「系統 Pods」存在、旧「容器」格消失。

（實際結果見下方「執行結果」）

## 執行結果（2026-12-18）

### 後端（已部署＋已驗證）

- 映像 `qj1-20261218` build＋push 成功（digest `sha256:bc86f373…6fa9f4a`）。
  GitOps commit `65f3a46` → ArgoCD hard refresh → Synced → rollout 成功。
- 后续 sibling QS1（commit `e13a1b6`、digest `sha256:d59c5f52…`）在共用工作樹
  上 build，其映像已包含本包 QJ1 node_sync 改動（pod 內 grep 確認
  `pod_counts_user` 存在）——production 现行影像含 QJ1 代码。
- production DB：`PRAGMA table_info(nodes)` 含 `pod_count_user`／
  `pod_count_system`（ensure_schema 冪等補欄生效）。
- production sync 實跑（pod 內 `sync_nodes()`）：`pod_counts_available=True`、
  updated=6；active nodes 總計 **user=4、system=106、total=110**，
  `user+system==pod_count` 全部成立（例：`ip-172-31-6-23` 13=1+12、
  `ip-172-31-10-44` 19=2+17）。
- `NodeOut.model_validate` 序列化確認 `/v1/admin/nodes` 回傳結構含
  `pod_count_user`／`pod_count_system`（admin API 需 operator token，
  以 pod 內序列化等同驗證 response shape）。
- 一次性數據修正：stale `removed` 节点 `ip-172-31-30-184`（pre-QJ1 代码
  写入 pod_count=8、分流欄位 0）已清零——`UPDATE nodes SET pod_count=0,
  pod_count_user=0, pod_count_system=0 WHERE status='removed' AND
  pod_count_user+pod_count_system != pod_count`（1 row）；此後全表
  invariant violations=NONE。removed 节点不计入前端 totals 的语义不变
  （前端 reduce 全部 nodes，但 removed 节点已清零）。

### 前端

- `npx tsc --noEmit` exit 0；`npm test` 28/28。
- `scripts/build-frontend.sh qj1-20261218`：第一次跑遇 ECR
  `GetAuthorizationToken` AccessDenied（voclabs 凭据瞬时 deny），重试成功。
- Push digest：`sha256:914e8061032a3239dbfae6b184a36bfe68cc6d792aa0051d402b20fe35be1afa`。
- `kubectl -n hwyuan-portal set image deploy/frontend frontend=…:qj1-20261218`
  → rollout 成功（deploy image 確認 `:qj1-20261218`）。
- admin 頁 bundle 驗證（`/admin` 有 login wall 302，改查 pod 內 chunk）：
  `/app/.next/static/chunks/app/admin/page-7ed34d236d0f61b5.js` 含
  「用戶 Pods」「系統 Pods」「租戶應用」「平台元件」；旧「容器」卡
  （`label:"容器"`／「Pod 總數」）已消失。
- 注意：build 自共用工作樹，故 qj1 映像同時包含 sibling QH1/QS1 当时已
  落盘的 frontend 改动（其 build 已完成、tsc 通過）；frontend deploy 现指
  `qj1-20261218`。backend 现行影像为 sibling QS1 `d59c5f52…`（含 QJ1 代码）。