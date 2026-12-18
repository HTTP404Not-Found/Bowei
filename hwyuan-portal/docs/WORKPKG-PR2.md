# WORKPKG-PR2：/usage 計量接通——UsageRecord 寫入端

> 來源：`docs/USER-JOURNEY-7-others.md` **P1-1**——「/usage 计量数据全零，加减 app
> 不改变数字……OpenCost 在跑但后端无 UsageRecord 写入端，计量链路未接通」。
> 日期：2026-12-18（台北）。

## 問題

`GET /v1/usage/summary`（`routers/usage.py` → `services/usage.py summarize_tenant`）
只讀 `usage_records` 表，但全 repo 唯一寫入端是 `scripts/seed_demo.py`（demo 資料、
`app_id=None`）——注釋引用的「metering pipeline (task 1.43b)」从未落地。因此任何
真實租戶的 /usage 永遠全零，加減 app 數字不變。

## 解法：新計量 job（metrics-server → UsageRecord）

新增两个档案（對齊 `node_sync`／WORKPKG-V3 的 job 模板）：

### `backend/app/services/usage_meter.py`

`meter_once(db, runner?, now?, window_seconds?)` 單輪計量：

1. **實測路徑**：`kubectl get --raw /apis/metrics.k8s.io/v1beta1/pods`
   （metrics-server，cluster-wide）→ 每支 pod 的實際 CPU／memory usage，依
   label `hwyuan.uk/app-id` 彙總到 app。**這是實測數據，非估算。**
2. **估算降级**：metrics 無該 app（metrics-server 故障、pod 未就绪）且 app 為
   RUNNING → 以 `app.cpu_millicores × replicas`／`app.memory_mb × replicas`
   （request × replicas）**估算**，summary 記 `estimated` 計數。metrics 整体
   故障時全部降级為估算，錯誤進 `errors`、不中斷。
3. **寫入**：每 app 一筆 `UsageRecord`，視窗對齊小時边界
   （`[bucket×3600, (bucket+1)×3600)`，UTC）；同視窗重跑＝**upsert 冪等**
   （重啟／每 5 分鐘一輪只更新当前小時桶，不重複計）。
4. **費用**：`cost_cents = cpu_core_hours×5 + memory_gb_hours×1`（cents，
   env `USAGE_RATE_CPU_CORE_HOUR_CENTS`／`USAGE_RATE_MEMORY_GB_HOUR_CENTS`
   可调）。**展示用牌價**，量級对齐 EKS on-demand 常見費率；正式費率未定案
   （OPEN-QUESTIONS #23）。storage／network 無穩定量測來源，本輪記 0。
5. STOPPED／已刪除（`deleted_at`）app 不計；零用量不寫（避免洗表）。
6. quantity 解析重用 `node_sync.parse_cpu_millicores`／`parse_memory_mb`。

### `backend/app/jobs/usage_meter.py`

- `python -m app.jobs.usage_meter --once`：單輪（CronJob／手动触发；完全失败
  時 exit 1）。
- `--loop [--interval N]`：常駐 worker（預設 300s 一輪）。
- `start_background_scheduler()`：API lifespan 鉤子，`USAGE_METERING_ENABLED=true`
  時啟動 daemon thread（預設关，不影響現有測試）。
- `app/main.py` lifespan 已接入（shutdown 時 set stop event），與
  retention_purge／node_sync／app_deploy_sync 並列。

## 部署（已上線）

- **gitops**（`hwyuan-gitops/platform/portal/`，commit `42f91a9`）：
  - `rbac.yaml`：ClusterRole `hwyuan-portal-backend` 的 `metrics.k8s.io` 資源
    `["nodes"]` → `["nodes", "pods"]`（原本只有 nodes，讀不了 pod metrics）。
  - `backend.yaml`：env `USAGE_METERING_ENABLED="true"`、
    `USAGE_METERING_INTERVAL_SECONDS="300"`。
- **portal repo** `deploy/lab-override/{rbac,backend}.yaml`：同步修改（两边一致）。
- backend 映像已含本套程式碼並部署（digest `sha256:447118e4…`，pod
  `backend-547fc997d5-rqcwl` 實測 `/app/app/services/usage_meter.py` md5 與
  本機一致）；背景排程器原生運行中。

## 驗證（2026-12-17 21:43–22:00 UTC）

**before**（journey 報告＋實測）：`usage_records` 全表 0 筆真实資料、
/usage 全零。

**after**：

1. 排程器上線後自动寫入 2 筆（租戶 `test`／ns `t-test`）：
   - `rz-pvc-check`（**實測**：metrics-server 回 cpu `0`、memory `3252Ki` →
     0.00293 GB-h）；
   - `by1-porttest`（**估算**：request 250m×1replica、256Mi×1 → 0.25 core-h／
     0.25 GB-h、cost 2¢）。
2. 手動 `run_once`（pod 內 importlib 載入執行）回傳
   `{apps_checked: 6, measured: 1, estimated: 1, records_updated: 2}`——
   同視窗冪等 upsert 生效（不重複寫）。
3. **HTTP 端對端**（本機 uvicorn＋pod DB 復本＋`X-Test-Sub`）：
   `GET /v1/usage/summary` →
   `totals: {cpu_core_hours: 0.25, memory_gb_hours: 0.253, cost_cents: 2}`、
   `apps` 含两支 app 明細（名稱、分开用量）；上月（無記錄窗口）對照仍為零
   ——數字確定來自真实計量記錄。
4. 加減 app 會变：新 app 部署後下一輪（≤5 分鐘）即出现在 `apps` 明細；
   删除 app（软删除）後不再計。
5. **排程器自主運行实证**（22:00 UTC 新小時桶）：21:44 pod 上線後排程器每
   300s 一輪——22:04 自动建立 22:00–23:00 桶的 2 筆新記錄（total 2→4），
   21:00 桶維持冪等不重複。无需任何手动干预。

## 測試

`backend/tests/test_usage_meter.py`（8 条，fake runner 注入 PodMetricsList，
不打真集群）：視窗對齐、label 彙總（含 nanocores／Ki 解析、system pod 排除）、
實測路徑數值、估算降级、同視窗 upsert 冪等、STOPPED／已刪除跳过、metrics
故障降级、**計量後 /v1/usage/summary 非零整合**。全數通過；相关套件
（usage_periods／costguard／account_export／usage_wpv／node_sync／workpkg_mj／
retention_scheduler／health，73 条）無回归。

## 已知限制（文件声明）

- 進行中的小時：記錄值＝「最新量測速率×1h」的近似，每輪刷新（下一小時桶
  固定）。
- `cost_cents` 为展示用牌價（非正式計費）；storage／network 暫記 0。
- metrics-server 只有瞬时值（无历史）——重啟後不回填缺口时段。
- OpenCost pod 虽在跑，本方案直接用 metrics.k8s.io（OpenCost 本身也是读它）；
  正式計費定案後可改接 OpenCost API。