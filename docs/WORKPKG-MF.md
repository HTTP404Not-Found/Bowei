# 工作包 MF：1.54 executor 実作（execute 真的搬 pod）＋ cordon/drain 接集群（2026-12-16）

> 依據：`plan/docs/tasks.md` 行 258（1.54 DoD）；缺口來源 `docs/WORKPKG-JM.md` 未解決 #1（execute 只記 audit 不搬 pod）與 #3（cordon/drain 僅改 portal DB）。
> 範圍聲明：只寫 `hwyuan-portal/backend/`（`app/services/cluster_executor.py`、`app/routers/admin.py`、`app/schemas.py`、`tests/test_workpkg_mf.py`）與本檔；未改前端、未改 gitops、未改其他 `WORKPKG-*.md`；未刪除或搬移任何檔案；未寫入任何金鑰（kubectl 認證由環境 `KUBECONFIG`／IRSA 提供，程式碼不落憑据）。
> 測試基線：本包前 **464 passed** → 本包後全 suite **550 passed**（本包新增 23 個測試；其間平行工作包 MM 亦新增測試，非本包範圍）。重現：`cd hwyuan-portal/backend && .venv/bin/python -m pytest -q`。

## 結論

| 項 | 結果 |
|---|---|
| executor 元件 | **完成**：新檔 `app/services/cluster_executor.py`——`KubectlClusterExecutor`（真集群：`kubectl cordon`／`uncordon`／`drain`／`get nodes` 子程序；runner 可注入、預設 subprocess、drain 逾時 120s）＋ `RecordingClusterExecutor`（確定性 mock，測試與本地 demo 預設）＋ factory `get_cluster_executor()`（`PORTAL_CLUSTER_BACKEND=kubectl` 切真集群，沿用 `k8s_exec.get_log_streamer()` 模式） |
| execute 真的搬 pod（JM 未解 #1） | **完成**：`POST /v1/admin/rebalance` action=`execute` 经 `execute_rebalance()` 對利用率達門檻的 active 節點實際執行 cordon→drain；搬移結果（`moves`／`moved_nodes`）寫入 audit detail、SSE 事件 payload 與 API 回應（`RebalanceOut` 新增兩欄位，向後相容） |
| cordon/drain 接集群（JM 未解 #3） | **完成**：`:cordon`／`:uncordon`／`:drain` 端點同步呼叫集群 executor；集群失敗回 **502** 且 portal DB 狀態不變、不寫 audit（先集群後 DB 的顺序保证冪等重试安全） |
| 選點邏輯 | `node_utilization_percent()`（CPU／記憶體取较大者，容量 0 不猜）、`select_hot_nodes()`（≥門檻、降序）、best-effort：單一節點失敗不中斷其餘（記 `NodeMove.error`，狀態停在 cordoned） |
| 測試 | **23 passed**（`tests/test_workpkg_mf.py`），全 suite **550 passed**、無 skips（Python 3.14.9） |
| Live 實測（Lab 集群） | **完成**：真 `KubectlClusterExecutor` 对 `mf-exec-test` ns 的 3 副本 `mf-web` 執行 cordon→drain，pod 實際从 `ip-172-31-38-199` 搬離、重排至其他節點（詳 §三） |

## 一、新檔 `app/services/cluster_executor.py`

### 指令組裝（可單獨測試、逐字斷言）

- `build_cordon_command(node)` → `["kubectl", "cordon", <node>]`
- `build_uncordon_command(node)` → `["kubectl", "uncordon", <node>]`
- `build_drain_command(node, timeout_s=120, pod_selector=None)` → `["kubectl", "drain", <node>, "--ignore-daemonsets", "--delete-emptydir-data", "--timeout=120s"]`；`pod_selector` 時附加 `--pod-selector <sel>`（共享集群上的安全演練用，只驅逐符合 selector 的 pod；完整 drain 不傳）
- `build_nodes_command()` → `["kubectl", "get", "nodes", "-o", "wide"]`（唯讀，驗證／同步用）

### 執行器

- `KubectlClusterExecutor(runner=..., kubectl_bin=...)`：runner 注入点，預設 `_subprocess_runner`（argv list 不经 shell；非零結束／不存在／逾時抛 `ClusterCommandError`，stderr 截 500 字元）。
- `RecordingClusterExecutor(fail_on={...})`：記錄 `calls` list；`fail_on` 指定要抛錯的 `(method, node)`，供測試 502 路徑。
- `get_cluster_executor()`：環境變數 `PORTAL_CLUSTER_BACKEND`＝`kubectl`（不分大小寫）回真集群 executor，否則（預設）回 mock——**測試與本地預設零真实集群呼叫**。

### Rebalance 執行本體

`execute_rebalance(nodes, threshold_percent, executor) -> RebalanceExecution`：

1. 門檻：呼叫端传入的 `threshold_percent`（来自 `rebalance_states` 持久值）；None 时用 `DEFAULT_THRESHOLD_PERCENT = 80`。
2. `select_hot_nodes()`：利用率 ≥門檻、降序（最熱優先）。
3. 每个 hot 節點：`executor.cordon` → DB `status="cordoned"` → `executor.drain` → DB `status="draining"`；成功记 `NodeMove(drained=True, status="draining")`。
4. 失敗不中斷（best-effort）：记 `status="failed"`＋`error`，節點狀態停在已完成的一步。
5. `RebalanceExecution.to_dict()`：`{threshold_percent, moved_nodes, moves[]}`，直接进 audit detail 与 API 回应。

## 二、Router／Schema 變更

### `app/routers/admin.py`

- `execute` 分支：plan 不動集群（向後相容）；execute 经 `execute_rebalance(nodes, state.threshold_percent, get_cluster_executor())` 实际搬移，`db.commit()` 落盘 node.status，audit detail 加 `moves`，SSE `admin.rebalance` 事件 payload 加 `moved_nodes`，回应带 `moves`／`moved_nodes`。暂停时 409 路徑不变（execute 前拦掉，集群零呼叫）。
- `:cordon`／`:uncordon`／`:drain`：状态机校验不变；通过校验后先呼叫集群 executor，`ClusterCommandError` → **502**（DB 状态不变、不写 audit），成功才走 `_set_node_status()`。
- 模块 docstring 更新：移除「executor 為獨立元件、未接線」叙述。

### `app/schemas.py`

- `RebalanceOut` 新增 `moves: list[dict] = []`、`moved_nodes: list[str] = []`（plan 時為空 list，舊消费者不破）。

## 三、验收证据

### 单元测试（23 個，`tests/test_workpkg_mf.py`）

```
$ cd hwyuan-portal/backend && .venv/bin/python -m pytest tests/test_workpkg_mf.py -q
23 passed

$ .venv/bin/python -m pytest -q        # 全 suite
550 passed, 1 warning in 34.24s
```

覆盖：指令組裝逐字断言（含 `--pod-selector`）、fake runner 全流程（零真实集群呼叫）、`_subprocess_runner` 失败抛错（真 subprocess `/bin/false`）、factory 环境切换、利用率计算（取最大、容量 0）、选点门槛与排序、`execute_rebalance` cordon→drain 顺序／DB 状态同步／默认门槛／best-effort 失败、API execute 实际搬移（executor calls 断言＋audit detail＋DB 落盘）、plan 不动集群、暂停 409 零呼叫、门槛持久化后 execute 采用、cordon/uncordon/drain 端点接 executor、集群失败 502 且 DB 不变不写 audit。

### Live 實測（Lab 集群，2026-12-16）

以真 `KubectlClusterExecutor`（`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`）對自建測試資源執行，**只動 `mf-exec-test` ns**：

1. 建 ns `mf-exec-test`＋deployment `mf-web`（3 副本，nodeSelector 钉在 `ip-172-31-38-199`）→ 3 pod 全部 Running 在该节点。
2. `ex.cordon("ip-172-31-38-199")` → 成功。
3. `ex.drain("ip-172-31-38-199", pod_selector="app=mf-web")` → 成功；3 个旧 pod 被驱逐（新 pod 因 nodeSelector 钉在 cordoned 节点而 Pending——证明驱逐真实发生）。
4. 移除 nodeSelector（`kubectl patch`）→ rollout 完成；**3 个 replacement pod 全部 Running 在其他节点**（`ip-172-31-30-184` ×2、`ip-172-31-0-41` ×1）——pod 实际完成搬移，即 1.54 DoD「立即執行」的集群层闭合证据。
5. 唯讀驗證：`ex.nodes()` 回真集群 5 节点清单（RKE2 v1.37.3+rke2r1）。

### 清理記錄

- `mf-exec-test` ns＋`mf-web` deployment：**已删除**（`kubectl delete ns`）。
- `ip-172-31-38-199`：**已 uncordon**（经 `KubectlClusterExecutor.uncordon()`，节点回 Ready/可排程）。
- 未动其他任何 ns／元件／档案；scratch 脚本留于 `~/.hermes/profiles/mian/cache/scratch/`（暂态，24h 自动清理）。

## 四、未解決事項

1. **execute 为同步阻塞**：drain 最多等 120s/节点；多 hot 节点时 API 响应时间线性增长。正式接线可改背景任务＋SSE 进度事件（事件总线已具 `admin.rebalance` 类型，扩 `admin.rebalance.progress` 即可）。本包先求语义正确。
2. **Node 用量仍需外部同步**（沿袭 JM 未解 #2）：`execute_rebalance` 读 portal DB 的 `cpu_used_millicores` 等栏位；cluster→portal 周期同步元件未实作，无种子时利用率全 0、execute 不会搬任何节点（安全方向的不作为）。建议列独立工作包（metrics-server／kubectl top 同步）。
3. **drain 后节点状态停在 `draining`**：portal DB 无「drain 完成→可 uncordon」的回填机制；`draining` 状态节点不可再 cordon/uncordon（沿用 CO 状态机）。集群层实际已可排程（drain 不加 taint 时），portal 视图需同步元件或人工 uncordon 更新。
4. **descheduler 路线未接**（JM 未解 #1 提及的 `rebalance=allowed` 标签路径）：本包采 portal 端 kubectl drain 直接路线；descheduler 周期性再平衡仍独立运行，两者不冲突但 portal 不消费其事件。
5. 【不確定】`kubectl drain --pod-selector` 在共享集群的语义边界：只驱逐符合 selector 的 pod（DaemonSet 仍忽略），本包 live 实测符合预期；正式 executor 预设不带 selector（完整 drain），部署时须确认目标节点无他人关键负载。
6. **CA 采用 ASG 新值**（1.54 DoD 后段）：沿袭 CO／JM 未解项，Lab 无真实 AWS ASG，本包未触碰。