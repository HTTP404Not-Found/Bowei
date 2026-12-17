# WORKPKG-CH1｜app 詳情頁：重啟逾時 15s、狀態不正確、事件空白

日期：2026-12-17（Asia/Taipei）
分支／映像：`hwyuan-portal-backend:ch1-20261217`、`hwyuan-portal-frontend:ch1-20261217`
gitops commit：`8b576e7`（platform/portal/backend.yaml digest → `sha256:06369f31…`）

## 使用者回報

app 詳情頁（nextcloud／nginx／n8n）：

1. 按重啟 → 「重啟失敗：請求逾時（超過 15 秒），請稍後重試」
2. 應用狀態完全不正確
3. 事件區空白（文案寫「部署、擴縮、重啟等動作會即時出現在這裡」但沒有內容）

## 根因（真集群重現後定案）

### 1. 重啟「逾時」是前端假性逾時，後端其實還在跑

- 前端 `lib/api.ts`：`REQUEST_TIMEOUT_MS = 15_000`（BE1 加的 AbortController）。
- 後端 `routers/apps.py` 的 `restart_app` 是**同步**端點：`k8s_app_ops.restart()` →
  `kubectl rollout restart` + `kubectl rollout status --timeout=90s`（`DEFAULT_RESTART_TIMEOUT_S = 90`，
  子行程上限 120s）。
- 實測：對 progressing 中的 deployment（nginx，0/1 ready、FailedScheduling）`rollout status` 會等滿
  90s；前端 15s 先 abort → 使用者看到「逾時失败」，但後端 worker 之後仍把重啟結果寫進 audit。
  對已 `ProgressDeadlineExceeded` 的 deployment（nextcloud）則 0.6s 秒回。
- 教訓：「逾時」文案掩蓋了「背景其實已完成／仍在校驗」的事實。

### 2. 狀態不正確：`_writeback` 只信 ArgoCD health 字串

- `app/jobs/app_deploy_sync.py` 的 `_writeback()` 原本只看 ArgoCD `health_status`：
  `Degraded`（含 progress deadline 誤報）→ 直接 `_mark_error`。
- 實測：nextcloud Deployment 在集群 **1/1 READY** 正常服務，但 ArgoCD health 是
  `Degraded`（旧 RS progress deadline 残留）→ DB 被標 `ERROR`。詳情頁狀態直接讀 DB
  （`fetchApp(id)` → `apps.status`）→ 顯示完全不對。
- nginx／ubuntu 是真的 0/1（Pending，节点资源不足），標 ERROR 反而正確。

### 3. 事件區空白：三個缺口疊加

- `services/events.py` 的 `EventBus.subscribe()` 只送新事件，**不回放 history**
  （history 緩衝 `HISTORY_LIMIT = 200` 存在但没人用）→ 详情页打开时 SSE 连上也是空的。
- 沒有 REST 事件端點：前端初始載入無資料可撈，只能靠 SSE 即時推。
- 前端 `app/apps/[id]/page.tsx` 事件區初始為空陣列，没有補載邏輯。
- 事件資料源其實一直是有的：後端每筆動作都寫 `AuditLog`（`app.deploy`、`app.restart`、
  `app.status_running`…），只是沒接到詳情頁。`kubectl events` 未接（RBAC 也无 events 权限），
  改用 AuditLog 作為真來源，避免新增集群權限。

## 修法（通用，非特定 app）

### 後端

1. **`services/k8s_app_ops.py`**：拆出三個方法
   - `trigger_restart(app)`：只送 `kubectl rollout restart`，秒級返回（含 pods_before 證據）。
   - `await_restart(app, timeout_s)`：背景用，等 rollout 完成 + 驗證 pod UID 換新
     （保留原有「pod UID 換新＝真重啟證據」語意）。
   - `deployment_ready(app, ns)`：給狀態核對用，查 live ready 副本。
   - Protocol 加宣告；`MockAppOps` 不實作，router 以 `getattr(ops, "implements_real_ops", False)`
     守衛，mock skeleton 測試不受影響。
2. **`routers/apps.py`**：`POST /v1/apps/{id}:restart` 改 **202 非同步**
   - 立即回 202，evidence 含 `pending: true`、`cluster.pending: true`、`restart_count`。
   - 背景 worker 跑 `await_restart`，完成後寫 audit `app.restarted`／`app.restart_failed`
     ＋ 发布 SSE 事件（`app.restart_started`／`app.restarted`／`app.restart_failed`）。
   - 404／越權行為不变。
3. **`routers/apps.py`**：新增 `GET /v1/apps/{id}/events` REST 端點
   - 資料源＝`AuditLog`（該 app 的动作轨迹），映射成 `{id, time, type, detail}`，
     走既有 `sanitize_payload`（移除節點識別欄位，符合 1.43d DoD）。
4. **`services/events.py`**：`subscribe(channel, replay=False, replay_limit=50)`
   - SSE 連上時先回放最近 history（經 sanitize），再轉即時推。
5. **`jobs/app_deploy_sync.py`**：`_writeback()` 的 bad 分支加 `_live_ready(app)` 核對
   - ArgoCD `Degraded` 但 live 集群仍有 ready 副本 → 維持／標回 `RUNNING`，
     audit note `argo degraded but live ready`；真的沒 ready 副本才 `_mark_error`。

### 前端

6. **`lib/api.ts`**
   - `ApiAppRestart` 加 `pending?: boolean`、`cluster.pending?: boolean`。
   - 新增 `fetchAppEvents(appId)` → `GET /v1/apps/{id}/events`（型別 `ApiAppEventRow`）。
   - 另：修復被截斷的檔案（见下），並補回 `createRegistry`、BZ7 202 契約的 `createStack`、
     `deployStack`／`fetchStackDeployments`／`ApiStackDeployment`。
7. **`app/apps/[id]/page.tsx`** 三處
   - 重啟 handler：`pending` 時文案改「已送出重啟，背景重建中；完成後結果會顯示在下方事件區。」
     （不再顯示假性逾時失败）。
   - 初始載入：`fetchAppEvents(id)` seeding 事件區（保留 `slice(0,50)`）。
   - SSE：connect 即收 history 回放（後端 replay），事件區不再空白。

### 意外修復：`lib/api.ts` 被截斷

- 發現 `lib/api.ts` 只剩 2018 行（正常 2182 行），結尾斷在
  `export interface ApiDnsRecord { name: string;` → `tsc` 報 `TS1005`，**整個 frontend build 會挂**。
- 還原來源：`.upload-bowei/hwyuan-portal/frontend/lib/api.ts`（完整版），再從截斷版回收
  它独有的 4 個 export（`createRegistry`、`createStack`(BZ7 202)、`deployStack`、
  `fetchStackDeployments`），重套 CH1 patch → `tsc --noEmit` 0 errors。
- 截斷版備份於 `/tmp/api_truncated_backup.ts`。

## 驗證（真集群，RKE2 Learner Lab）

環境：`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`，真 Cognito token
（test tenant `test@example.com`，SRP 取得），backend 經 `kubectl port-forward` 直打。

| # | 項目 | 結果 |
|---|------|------|
| 1 | **重啟不逾時** | `POST :restart` → **HTTP 202，1.73s**（旧版同步等 rollout >15s 必逾時）。背景 worker 完成後写 audit `app.restart_failed`（rz-pvc-check 的新 pod 因节点资源不足 Pending，属集群容量问题，非代码问题；旧 pod 仍 1/1 服务中，app 未受损）。 |
| 2 | **狀態與 live 對齊** | nextcloud（live 1/1 READY、ArgoCD Degraded）→ DB 已由 `ERROR` 轉回 **`RUNNING`**，audit `app.status_running` detail `{"note": "argo degraded but live ready"}`（14:44:24）。nginx／ubuntu／n8n live 确实 0/1 或不存在 → `ERROR` 正確。 |
| 3 | **事件有行** | `GET /v1/apps/{id}/events` → **43 筆**（含 `app.restart`、`app.restart_failed`、`app.status_running` 等真实轨迹）。SSE `/v1/events/stream` connect 即回放 history（`app.restart_started` ×3、`app.restart_failed` ×2…）。 |
| 4 | 測試 | backend `pytest tests/ -q` → **905 passed**（含新增 `tests/test_workpkg_ch1.py`）；frontend `npx tsc --noEmit` → **0 errors**。 |
| 5 | 部署 | backend：gitops `8b576e7` → ArgoCD hard refresh → Synced、新 pod digest `06369f31…` ready 1/1。frontend：ECR `ch1-20261217`（digest `0a0f7831…`）→ `kubectl set image` → rollout 完成、`https://console.hwyuan.uk/login` 200、无「尚未設定 Cognito」fallback。 |

## 改檔清單

後端（`backend/`）：
- `app/services/k8s_app_ops.py` — `trigger_restart`／`await_restart`／`deployment_ready`
- `app/routers/apps.py` — restart 202 化＋背景 worker；`GET /v1/apps/{id}/events`
- `app/services/events.py` — `subscribe(replay=…)`
- `app/jobs/app_deploy_sync.py` — `_live_ready`＋`_writeback` live 核對
- `tests/test_workpkg_v4.py` — restart 202／worker 測試更新
- `tests/test_workpkg_ch1.py` — 新增（live-ready 维持 RUNNING、worker 失败路径、history 回放）

前端（`frontend/`）：
- `lib/api.ts` — 還原截斷＋合併缺口＋CH1 patch（`pending`、`fetchAppEvents`）
- `app/apps/[id]/page.tsx` — 重啟 pending 文案、事件 seeding、SSE history

部署：
- gitops `platform/portal/backend.yaml` — digest pin → `06369f31…`（commit `8b576e7`）

## 已知限制／後續

- `rz-pvc-check` 重啟後新 pod Pending（集群 5 节点资源不足，`FailedScheduling` x14），
  属环境问题；worker 已正确回报 `restart_failed`，事件区可见。
- 事件真来源采 AuditLog（含全部状态转换动作），未接 `kubectl events`（RBAC 无权限，
  且 AuditLog 已足够覆盖用户可见动作）。
- nextcloud 的 ArgoCD `Degraded` 是旧 RS progress deadline 残留；live 服务正常。
  彻底解需 ArgoCD 端清理或重建 app，不在本包范围。