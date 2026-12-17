# 工作包 K：hwyuan-operators 計量計費收尾（2026-12-16）

對應 `docs/WORK-BREAKDOWN-REMAIN.md`〈## K〉四項任務：1.44 OpenCost、1.45 billing-worker、1.46 欠費停機、1.48 偵測與自動處理。

**限制遵循**：全程未使用 cluster（磁碟壓力）；只新增檔案於 `hwyuan-operators/{billing-worker,abuse-worker}/` 與本文件；`hwyuan-gitops/platform/opencost` 骨架已足（1.44 部署屬集群动作，本包未改）；未寫任何金鑰。

## 任務狀態總表

| 任務 | 狀態 | 本包工作 | 測試 |
|---|---|---|---|
| 1.44 OpenCost | 🟡 骨架完成、部署待集群 | gitops 骨架（namespace＋SA＋IRSA placeholder＋helm values 文件）既有且完整，本包未改；真实部署（helm 裝到 Lab）需集群，留待后续 | —（YAML 骨架） |
| 1.45 billing-worker | ✅ 收尾完成 | 新增 `opencost_client.py`（真 OpenCost Allocation API client stub）＋ `persistence.py`（SQLite 持久化，可換 Postgres） | 31 passed（原 13＋新 18） |
| 1.46 欠費停機 | ✅ 鉤子完成、集群演練待做 | 新增 `suspension.py`：缩 0／撤路由的 `SuspensionExecutor`＋`MockClusterClient`＋`attach_suspension` 接線（可 mock，ClusterClient Protocol 留真实 k8s 实作槽位） | 含於上述 31 |
| 1.48 偵測自動處理 | ✅ 接線完成 | 新增 `sns_consumer.py`：GuardDuty→EventBridge→SNS→AbuseWorker 的 consumer 接線層＋`build_wired_worker` hook 組裝；STATUS 已補 | 33 passed（原 28＋新 5） |

## 1. 任務 1.45：billing-worker 接 OpenCost client ＋ 持久化

**新檔**：`hwyuan-operators/billing-worker/billing_worker/opencost_client.py`

- `HttpOpenCostClient`：实作既有 `reconcile.OpenCostClient` 協定，走 OpenCost cost-model Allocation API（`GET {base}/allocation/compute?window={hour}&aggregate=namespace`，可选 `cluster` param）。
- HTTP 層以可注入 `fetch(url) -> (status, body)` 表達：預設 urllib（真实部署），測試注入 fake，元件零依賴零網路。
- 錯誤處理：非 200／坏 JSON／坏 totalCost 抛 `OpenCostError`；namespace 查无资料回 `Decimal("0")`（不误报成本）；多列符合时加总；`properties.namespace` 字串／list 两种形状皆收。
- 金额一律 Decimal（字串解析），延续原元件的 Decimal 計費原則。

**新檔**：`hwyuan-operators/billing-worker/billing_worker/persistence.py`

- `SqliteBillingStore`（stdlib sqlite3，零依賴）：tenants／ledger／machine_state 三表；金额 TEXT 存 Decimal 字串、datetime ISO-8601；`replace_all` 单 transaction 冪等整批取代。
- `BillingStore` Protocol：正式部署可換 Postgres 实作而介面不變。
- `sync_worker_to_store`／`load_worker_from_store`：重啟還原余额、ledger、狀態機（含 grace/suspend 时间戳）；還原后 hook 重新绑定，1.46 停機鉤子不失效（有測試驗證）。
- 已知限制：`LedgerEntry` 無 tenant 欄位（不改既有檔前提下），ledger 的 tenant 归属採 note 前缀 best-effort，解析不到存 NULL（topup note 為空）。

## 2. 任務 1.46：停機→缩 0／撤路由實作鉤子（可 mock）

**新檔**：`hwyuan-operators/billing-worker/billing_worker/suspension.py`

- `ClusterClient` Protocol：`scale_deployment`／`get_replicas`／`list_deployments`／`delete_route`／`create_route` —— 真实 k8s API／kubectl 实作的注入槽位（本包不連集群，故只有 mock）。
- `MockClusterClient`：記錄所有呼叫，供測試断言。
- `SuspensionExecutor.suspend(namespace)`：先快照各 Deployment 副本數 → 全部缩 0 → 撤除已註冊 subdomain 路由；冪等（已停機不重做）。
- `SuspensionExecutor.resume(namespace)`：从快照还原副本数＋重建路由；未停機過则 no-op。
- `attach_suspension(worker, executor)`：把 suspend／resume 鉤子挂到 worker 所有已註冊租戶的 `on_scale_down`／状态机 `on_resume`（不改既有 `worker.py`，以包一層方式补上原本 no-op 的恢复动作）。
- 与 portal backend `suspension.py` 語意對齊（快照→缩 0／撤路由→储值还原）；operators 端负责实际下达。

## 3. 任務 1.48：abuse-worker 接線＋STATUS

**新檔**：`hwyuan-operators/abuse-worker/abuse_worker/sns_consumer.py`

- `SnsConsumer`：可注入 `receive(max_messages) -> list[dict]`（真实部署走 SQS Long Polling／SNS subscription）；批次逐筆交 `AbuseWorker.process_sns_message`；单笔坏訊息隔離到 `errors`（不中斷批次，符合「不讓一封坏訊息卡死 consumer」）；`processed` 留 finding_id 處置軌跡。
- `build_wired_worker(...)`：notify／block／disable_app／disable_tenant 四个副作用 hook 預綁記錄型骨架，呼叫端替換為 SNS 通知、Calico GlobalNetworkPolicy 下發、portal app 停用 API。
- 接線位置（既有、未改）：EventBridge `hwyuan-guardduty-to-sns` → SNS `hwyuan-platform-alerts` → consumer；檢舉進口 portal `POST /v1/abuse/reports` ↔ `process_abuse_report`。

## 4. STATUS 更新

- `billing-worker/STATUS.md`：新增「2026-12-16 工作包 K 更新」節（新模块表、測試數、仍未做項）。
- `abuse-worker/STATUS.md`：新增「2026-12-16 工作包 K 更新（1.48 接線）」節（同上）。
- `hwyuan-operators/STATUS.md` 根表測試數（billing 13、abuse 28、合計 281）屬范围外既有檔，未改；应更新為 31／33／合計 315，留待范围内 agent 或下個工作包回填。

## 验收证据

```
$ cd hwyuan-operators && python3 -m pytest -q billing-worker
31 passed in 0.10s
$ python3 -m pytest -q abuse-worker
33 passed in 0.06s
$ python3 -m pytest -q billing-worker abuse-worker
64 passed in 0.15s
```

## 未解決事項（需集群／真实环境，非本包范围）

1. 1.44：OpenCost helm 部署到 Lab 集群（骨架已备，含 IRSA role ARN placeholder）。
2. 1.46：真实 k8s `ClusterClient` 实作＋Lab whoami deployment 缩 0 演練（WORK-BREAKDOWN 下一步③）。
3. 1.48：SQS/SNS 真实 subscription（visibility timeout／ACK）、Calico policy 实际下發、portal 停用 API 呼叫、DB 持久化。
4. 1.45：费率正式定价待使用者確認；cron 排程（每 5 分鐘／每小時 tick）由部署端接线。
5. ledger tenant 归属：建议后续给 `LedgerEntry` 加 tenant 欄位（需改既有档，本包未动）。
