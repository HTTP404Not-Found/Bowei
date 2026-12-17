# 工作包 JM：1.54 rebalance plan／execute／pause／resume 叢集實測

> 執行日期：2026-12-16（CST，實測時段 17:20–17:25）。
> 依據：`plan/docs/tasks.md` 行 258（1.54 DoD）；rebalance state機實作見 `docs/WORKPKG-CO.md` §四；operator JWT 取法沿用 `docs/WORKPKG-IJ.md`（租戶池 `us-west-2_XAPWZNwj1`、group `operators`、測試用戶 `ij-operator@example.com`）。
> 範圍聲明：**只寫本檔**；未改 backend／frontend 原始碼、未改部署 manifest、未刪除或搬移任何檔案、未寫入任何金鑰或 token 值（JWT 僅記憶體、測試密碼每輪隨機重設不落盤）。叢集側變更僅限：自建測試 ns＋deployment（測畢已刪除）與 backend pod sqlite 內種子資料列（保留，見未解決 #5）。
> 環境：RKE2 5 節點（`v1.37.3+rke2r1`，全 Ready）；`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`；`AWS_PROFILE=hwyuan`；集群 backend＝ns `hwyuan-portal` deploy `backend`（image `lab-amd64-v5`，digest `sha256:d71682fff4ed…`，`APP_ENV=production`＋COGNITO_* 已配置）。

## 一、結論

**19/19 通過**。1.54 rebalance 四動作（plan／execute／pause／resume）在**集群 deployed backend** 以真 Cognito operator JWT 實測完成，狀態機語義全數驗證：

1. ✅ **plan**：200 `planned`，candidates＝5 台 active 節點（種子資料反映真實集群），可帶 `threshold_percent`；`asg_name` 範圍限定生效（`jm-lab-workers` → candidates 縮為 4 台 worker）。
2. ✅ **execute**：200 `executed`（global 與 ASG 範圍各一筆），寫 `admin.rebalance.execute` audit，並經 events bus 發布 SSE 事件（實測擷取 1 筆 `admin.rebalance`，payload 含 target／reason／action）。
3. ✅ **pause→409→resume**：pause 後 plan 與 execute 均回 **409**「rebalance 已暫停，請先 resume」；resume 後恢復 200。
4. ✅ **門檻持久化**：threshold 70→85 後，後續不帶 threshold 的 plan 仍回 85；`rebalance_states` 表落盤（scope 分離：`global` 一列 thr=85、`jm-lab-workers` 一列 thr=None，ASG scope 有獨立狀態）。
5. ✅ **與節點操作連動**：cordon 一台 → plan candidates 5→4（排除 cordoned）；uncordon → 恢復 5。
6. ✅ **audit_logs 全鏈**：`admin.rebalance`×7、`.execute`×2、`.pause`×1、`.resume`×1、`admin.node.cordon`／`.uncordon`×1，actor 全＝operator sub（audit 32→44 筆）。
7. ✅ **權限守衛**：tenant token → 403「需要營運者權限」；無 token → 401「缺少bearer token」。
8. ✅ **集群 deployed image 含 CO 代碼**：`/openapi.json` 實查 `/v1/admin/rebalance`＋`RebalanceRequest.action` enum `[plan,execute,pause,resume]`＋`threshold_percent`（1–100）。
9. ✅ **測試 workload 不受影響**：測試 ns `jm-rebalance-test` 的 deployment `jm-web`（nginx:1.27-alpine ×3 副本，分散 3 節點）全程 Running 3/3——portal rebalance 為 API／狀態機層，**未實際搬移 Pod**（見未解決 #1）。

**DoD 判定（1.54 rebalance 部分）**：「改門檻、立即執行、暫停與恢復；全部寫入 audit_logs」於 **API＋狀態機＋audit 層達成**；「立即執行」的**叢集層實際搬移**未達成——executor 為獨立元件、尚未接線（backend docstring 明示 `execute` 只記錄意圖），此為 1.54 剩餘缺口而非本包測試失敗。

## 二、證據

### 2.1 前置：集群資料與種子（實測時間 17:18–17:20 CST）

- 真實集群盤點（`kubectl get nodes/top nodes/pods`＋`aws ec2 describe-instances`）：

| 節點 | 執行個體 | zone | 容量 | 種子用量（top 實測） | Running pods |
|---|---|---|---|---|---|
| ip-172-31-0-41 | t3.large（worker-3） | us-west-2c | 2 CPU／7816 MB | 752m／2357 Mi | 28 |
| ip-172-31-30-184 | t3.large（worker-2） | us-west-2b | 2 CPU／7816 MB | 270m／2459 Mi | 28 |
| ip-172-31-38-199 | t3.large（worker-1） | us-west-2a | 2 CPU／7816 MB | 993m／2522 Mi | 36 |
| ip-172-31-6-23 | m8i.large（worker-kvm） | us-west-2c | 2 CPU／7776 MB | 102m／1633 Mi | 23 |
| ip-172-31-8-178 | t3.large（control） | us-west-2c | 2 CPU／7816 MB | 533m／4766 Mi | 17 |

- 以 `kubectl exec` 將上表寫入 backend pod sqlite（`/tmp/dev.db`）：`nodes` 5 列（id 為 uuid，如 ip-172-31-6-23 → `830653d6ecd045e5be4a45f4bf78ff8b`）、`autoscaling_groups` 1 列（`jm-lab-workers`，min1／max5／desired4，node_ids＝4 台 worker）。種子前 nodes 表為 0 列（IJ 實測時確認集群 sqlite 無 node 資料），**未覆蓋任何既有資料**。腳本：scratch `jm_seed_nodes.py`（冪等可重跑）。
- 測試 workload：ns `jm-rebalance-test`＋deployment `jm-web`（3 副本，requests 50m／64Mi），rollout 成功、分散於 ip-172-31-6-23／38-199／0-41 三節點。

### 2.2 E2E 實測（19/19，腳本 scratch `jm_cluster_e2e.py`，結果 `jm_cluster_result.json`）

port-forward `svc/backend 18051:8000`（測畢已關閉，無殘留）；operator JWT＝SRP 登入（密碼隨機重設、僅記憶體）：

| # | 請求 | 實測 |
|---|---|---|
| 1 | `GET /health` | 200 |
| 2 | `GET /v1/admin/nodes`（operator） | 200，5 筆 |
| 3 | 同上，用量欄位 | 5 筆皆 `cpu_used_millicores>0`（種子生效） |
| 4 | `POST /v1/admin/rebalance` `{action:plan, threshold_percent:70}` | 200 `planned`，candidates=5，thr=70 |
| 5 | `{action:pause}` | 200 `paused`，`paused=true` |
| 6 | `{action:plan}`（paused 中） | **409**「rebalance 已暫停，請先 resume」 |
| 7 | `{action:execute}`（paused 中） | **409**（同上） |
| 8 | `{action:resume}` | 200 `resumed`，`paused=false` |
| 9 | `{action:plan}`（resume 後） | 200，thr=70（持久化） |
| 10 | `{action:plan, threshold_percent:85}` → 再 plan（不帶 threshold） | 85 → **85**（改門檻持久化） |
| 11 | `{action:execute, reason:jm-cluster-execute}` | 200 `executed`，candidates=5，audit_log_id `57b1c05744a4…` |
| 12 | SSE `/v1/admin/events/stream`（execute 期間監聽） | **擷取** `{"type":"admin.rebalance","payload":{"target":"cluster","reason":"jm-cluster-execute","action":"execute"}}` |
| 13 | `{action:execute, asg_name:jm-lab-workers}` | 200 `executed`，candidates=**4**（ASG 範圍限定） |
| 14 | `POST /v1/admin/nodes/830653d6…:cordon` → plan | 200 `cordoned` → candidates=**4**（排除該節點） |
| 15 | `:uncordon` → plan | 200 `active` → candidates=**5** |
| 16 | tenant token：`{action:plan}` | **403**「需要營運者權限」 |
| 17 | 無 token：`{action:plan}` | **401**「缺少bearer token」 |
| 18 | `GET /v1/admin/audit-logs` | 200；actor＝operator sub（`38f18390-…`）的 action 計數：`admin.rebalance`×7、`admin.rebalance.execute`×2、`admin.rebalance.pause`×1、`admin.rebalance.resume`×1、`admin.node.cordon`×1、`admin.node.uncordon`×1 |
| 19 | `kubectl get pods -n jm-rebalance-test` | 3/3 Running（API 層 rebalance 未搬移 Pod） |

### 2.3 狀態落盤證據（backend pod sqlite 實查）

- `rebalance_states`：`('global', paused=0, threshold=85, updated_by=38f18390-…, 09:23:44 UTC)`、`('jm-lab-workers', paused=0, threshold=None, 09:23:54 UTC)` → **scope 分離＋門檻持久化**直接可見。
- `audit_logs` 32→**44** 筆；本包相關明細（UTC）：`09:23:43 admin.rebalance cluster {reason:jm-cluster-test, candidates:5, thr:70}`、`09:23:43 .pause global`、`09:23:44 .resume global`、`09:23:47 .execute cluster {reason:jm-cluster-execute}`、`09:23:54 .execute jm-lab-workers {candidates:4}`（target＝ASG 名，與 global 的 `cluster` 區隔）。
- 集群 image 含 CO 代碼佐證：pod 內實查 `/openapi.json`，`/v1/admin/rebalance` 存在、`action` enum 四值、`threshold_percent` 1–100。

### 2.4 重現方式

```bash
export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
S=/home/ubuntu/.hermes/profiles/mian/cache/scratch
# 1. 種子（可略——pod 未重啟時資料仍在）
kubectl exec -i -n hwyuan-portal deploy/backend -- python < $S/jm_seed_nodes.py
# 2. E2E（自帶 port-forward 開關；token 不落盤）
/home/ubuntu/hwyuan/lab/cognito-test/.venv/bin/python $S/jm_cluster_e2e.py
# 結果：$S/jm_cluster_result.json（19/19）
```

### 2.5 清理記錄

- ns `jm-rebalance-test`＋deployment `jm-web`：**已刪除**（`kubectl get ns` 回 NotFound）。
- port-forward 18051：已關閉（無殘留程序）。
- 保留：backend pod sqlite 內種子資料（nodes 5、ASG 1、rebalance_states 2、audit 44 筆）——屬 lab 暫態（pod 重啟即清空），去留處置見未解決 #5。
- 未動其他任何 ns／元件／檔案。

## 三、未解決事項

1. **「立即執行」的叢集層缺口（1.54 主要剩餘項）**：`execute` 只寫 audit＋發布 SSE 事件，**不實際搬移 Pod**（`admin.py` docstring：cluster-side executor 為獨立元件、未接線）。集群雖有 descheduler（1.51，AZ 包安裝），但它不消費 portal 事件、也不讀 `rebalance_states`／節點用量種子。要閉合 DoD 需一個 executor：訂閱 `admin.rebalance` 事件或週期讀 state，結合 descheduler 驅逐（`rebalance=allowed` 標籤路徑）或 portal 端 kubectl drain，並以 `jm-web` 這類多副本 deployment 驗證副本實際換節點。
2. **Node 資料無自動同步**：本次以人工種子（kubectl＋AWS describe）反映真實集群；`Node` model 註記「production 由 cluster 同步」但同步元件未實作，`/v1/admin/nodes` 的「實際用量、Pod 分佈」在無種子時為空／零（IJ 已記錄同問題）。建議列獨立工作包（cluster→portal 週期 sync，或改由 metrics-server／API 直接讀）。
3. **cordon／drain 僅改 portal DB 狀態**：未對集群執行 `kubectl cordon/drain`（不可排程、驅逐未發生）。本包 #14–15 只驗證「狀態影響 plan candidates」；集群層隔離行為未測。
4. **ASG 改最少／最多後 CA 採用新值**（1.54 DoD 後段，沿用 CO 未解決項）：Lab 無真實 AWS ASG，portal `autoscaling_groups` 為模擬記錄，CA 採用未驗。
5. **種子資料去留**：nodes／ASG／rebalance_states／audit 列留在 backend pod sqlite（pod 重啟即失）。保留可讓 1.55 端到端驗收直接看到 5 節點用量；如需還原空狀態，重跑種子腳本前自行 DELETE 即可（本包未主動清除，遵守「不得刪除」精神）。
6. **SSE 僅驗證握手＋單事件**：heartbeat 20s，長連線穩定性／斷線重連未測（IJ 同）。
7. 【不確定】集群節點的 `node.kubernetes.io/instance-type` 標籤值為 `rke2`（非預期值），instance_type 改以 `aws ec2 describe-instances` 為準；若 1.55 驗收依賴節點標籤需注意。