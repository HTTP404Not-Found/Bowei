# WORKPKG-PR1｜狀態同步（P1-1）＋部署 stalled／容量不足的用戶反饋（P1-2）

- 来源：`docs/USER-JOURNEY-2.md` P1-1、P1-2；`docs/USER-JOURNEY-1.md` J18–J19
- 範圍：`backend/app/jobs/app_deploy_sync.py`、`backend/tests/test_workpkg_cs1.py`、新增 `backend/tests/test_workpkg_pr1.py`、`frontend/lib/event-message.ts`（新）、`frontend/lib/event-message.test.ts`（新）、`frontend/app/apps/[id]/page.tsx`
- 邊界：未碰 PortEditor.tsx（PA4）、admin.py／admin page（PN1）、apps.py delete/create 段（PL1）

## 根因

**P1-1 狀態不同步**：`app_deploy_sync.run_once` 的 Pass C `_writeback` 只看 ArgoCD health
（Healthy→RUNNING、Degraded＋error→ERROR、Progressing＋live ready→RUNNING）。
Application 处于 Progressing（或 Healthy 但 pod 實際全 Pending，例節點容量額滿）時，
RUNNING 的 app 永遠不被降級——`/apps` 列表與詳情頁顯示「執行中」，但集群 pod 實際
Pending（實測：`t-test/rz-pvc-check`、租戶 ubuntu3/ubuntu5；J18 排程失敗
`0/6 nodes are available: 2 Insufficient cpu, …`）。

**P1-2 部署無反饋**：`app.deploy_stalled` 只寫 AuditLog（全 repo grep 確認：排程器的
所有狀態事件——stalled／status_running／status_error——皆無 `bus.publish`），使用者要
開「事件與設定」頁才 seed 到；且 detail 是原始 JSON（`{"sync":"Synced","health":…}`），
沒有「容量不足」等可讀中文。

## 修改

### Backend：`app/jobs/app_deploy_sync.py`

1. **Pass D `_pod_phase_sync`（新增）**：每輪在 Pass C（ArgoCD health）之後，以集群真實
   pod phase 回寫 `app.status`（保守規則、避免抖動）：
   - 帳單停用（`replicas == 0`，全 repo 只有 `suspension.py` 會這樣寫）→ `STOPPED`
     ＋audit `app.status_stopped`＋SSE（純 DB 判斷，不需集群）。
   - 無 ready 副本且 pod 全非 Running → `ERROR`＋audit `app.status_error`（detail.reason
     為可讀中文，例「等待節點資源：CPU 不足」）＋SSE `app.status_error`。
   - 有 ready 副本（readyReplicas ≥ 1）→ `RUNNING`（CREATING／ERROR／STOPPED 恢复；
     覆盖 Application 不存在但 pod 已在服务的缺口）。
   - mock backend（`implements_real_ops=False`）跳過；DELETING 跳過；image 檢查失敗
     （不在 `names`）的 app 跳過，避免 ERROR↔RUNNING 振荡。
   - 集群查詢 best-effort：任何例外退回原判定，不影響本輪其他回寫。
2. **`_humanize_pod_issue`（新增）**：pod 診斷 → 一句可讀中文（dedupe 保序、≤300 字）：
   - FailedScheduling＋`Insufficient cpu` → 「等待節點資源：CPU 不足」（memory／其他
     Insufficient 同理）；一般排程失敗 → 「等待節點調度：排程失敗」
   - CrashLoopBackOff → 「容器反覆崩潰重啟」；ImagePullBackOff／ErrImagePull → 「映像
     拉取失敗…」；exit 0 → 「容器啟動後立即結束（exit 0）…」；pods 空 → 工作負載失敗
     原因（DD1 的 `workload_failure`）或「尚未建立任何 Pod」。
3. **`_note_stalled` 增强**：audit detail 新增 `message`（上述中文）；同時
   `_publish_event("app.deploy_stalled", …)` 到 SSE bus（payload：app_id／app_name／
   message／sync／health，不带 node 等集群內部欄位）。
4. **`_publish_event`（新增）**：lazy import `Event, bus`，best-effort（推送失敗不影響
   状态回寫）。新增 SSE 事件型別：`app.deploy_stalled`、`app.status_running`、
   `app.status_error`、`app.status_stopped`（此前完全沒有 publish）。
5. `run_once` summary 新增 `stopped` 鍵＋Pass D 迴圈＋log line。

### Backend tests

- `test_workpkg_cs1.py`：`SUMMARY_KEYS` 补 `stopped: 0`（既有五測試斷言不變，全過）。
- **新增 `test_workpkg_pr1.py`（16 測試，全離線）**：
  - `_humanize_pod_issue`：CPU／記憶體不足、一般排程失敗、CrashLoop、ImagePull、exit 0、
    空 pods＋workload_failure、空 pods 預設文案。
  - `_pod_phase_sync`：RUNNING＋全 Pending→ERROR（audit reason 含「CPU 不足」＋SSE
    payload 不带 node）；CREATING＋ready→RUNNING；停用（replicas=0）→STOPPED（不需
    集群）；STOPPED 不被降級；mock backend 跳過。
  - `_note_stalled`：detail.message 含中文原因＋publish `app.deploy_stalled`。
  - `run_once` 整合：Application Synced/Progressing＋pod 全 Pending → app 降為 ERROR
    （P1-1 端對端）。

### Frontend

- **新增 `lib/event-message.ts`**：`EVENT_TYPE_LABELS`（17 種已知 type → 中文，含
  `app.deploy_stalled`→「部署卡住」、`app.status_error`→「狀態：失敗」等）＋
  `eventTypeLabel()`（未知 type fallback 原文）＋`eventDetailText()`（detail JSON 優先取
  message／error／reason／note，非 JSON 原样返回）。
- **新增 `lib/event-message.test.ts`**：`node --test`（npm test 收錄）。
- `app/apps/[id]/page.tsx`（小改）：
  - 事件表格：type 欄改印中文 label（`title` 保留原始 type）、內容欄改印
    `eventDetailText(detail)`（`title` 保留原始 JSON）。
  - 總覽頁 hero 下方新增 `Notice`（`testId="deploy-stall-hint"`）：app 处于
    `creating`／`error` 時，拉事件區最新的 `app.deploy_stalled`／`app.status_error`／
    `app.image_unavailable`，显示「部署尚未完成：等待節點資源：CPU 不足」或「部署或
    執行失敗：…」；状态离开 creating/error 自動消失。
  - 未碰 DB1 pods 區塊、刪除 Section、PortEditor、admin。

## 验证

- Backend：`.venv/bin/python -m pytest -q` → **1155 passed**（含新增 16；bo1／cs1／ch1／
  events 既有契約全數維持）。
- Frontend：`npm test` → **28 passed, 0 failed**；`npm run typecheck`（tsc --noEmit）→
  通過（exit 0）。
- 集群端（唯讀）：未對集群做任何变更；新邏輯在 mock backend 環境自動跳過，生产
  `K8S_APP_OPS_BACKEND=kubectl` 下生效。

## 限制／後續

- 降級採保守規則：只在「RUNNING＋pod 全非 Running＋無 ready 副本」時降 ERROR，避免
  滚动更新期间误报；若 ArgoCD health 与 pod phase 矛盾，以 pod phase 为准（Pass D 在后）。
- `App` model 无 status detail 欄位，原因写在 AuditLog detail＋SSE payload；列表页如需
  直接显示原因，需后续包加栏或 API 带出。
- 集群容量額滿（J18）是基礎設施限制，本包只改善「告知」，未動排程／扩節點。
