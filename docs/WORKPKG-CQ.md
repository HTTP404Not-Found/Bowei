# 工作包 CQ：billing-worker 接 OpenCost 真資料＋SuspensionExecutor 真实 k8s 介面（2026-12-16）

對應 WORK-BREAKDOWN 1.45（OpenCost 對帳接真資料）／1.46（欠費停機接真实 k8s 操作）。
範圍：`hwyuan-operators/billing-worker/`＋本文件；未改其他 operators 元件；未刪除或搬移任何檔案。

## 結論

| 項 | 結果 |
|---|---|
| 1.45 OpenCost 真資料 fixture | **完成**：`tests/fixtures/` 兩份 fixture 取自 Lab 集群真实 OpenCost API（2026-12-16，port-forward svc/opencost 9003；OpenCost 1.121.5，chart 2.5.36，collectorDataSource 模式）。僅匿名化节点 IP，JSON 結構未改 |
| 1.45 真形狀解析 | **完成**：`test_opencost_real_integration.py` 9 個測試鎖住真实 API 形狀（顶层 `totalCost` 而非 `costs.totalCost`、namespace 可為 list、多列加总、400 on 绝对 window）；`HttpOpenCostClient` 對真实回應可解析，旧 mock 形状回归不破 |
| 1.46 真实 k8s 介面 | **完成**：`billing_worker/k8s_client.py` `KubectlClusterClient`——以 kubectl 子程序实作 `suspension.ClusterClient` Protocol（scale／get replicas／list deployments／delete httproute／apply route manifest）；`runner` 可注入，預設 subprocess（60s timeout），測試用 FakeRunner，**零真实集群呼叫** |
| 1.46 executor 整合 | **完成**：`test_k8s_client.py` 11 個測試，含 suspend→resume 全流程（快照副本數 3/2 → 缩 0 → 撤路由 → 還原 3/2 → apply manifest），命令列构造逐字断言 |
| 測試 | **51 passed**（原 31＋OpenCost 真資料 9＋k8s client 11，Python 3.14.9／pytest 9.2.0） |

## 1. OpenCost 真資料（1.45）

### Fixture 來源與新鲜度驗證

- Fixture 於 2026-12-16 自 Lab 集群取样：`kubectl port-forward -n opencost svc/opencost 9003` →
  `GET /allocation/compute?window=1h&aggregate=namespace`（aggregate 形状，12 個 namespace）與
  `GET /allocation/compute?window=1h`（per-pod 列形状，仅 demo 等相关列，已 trimmed）。
- **本包完成時再以 live API 交叉驗證**（同日，OpenCost pod 已重啟過、資料窗口不同）：
  - live aggregate 回 32 個 namespace、per-pod 列回 185 列，皆 code=200。
  - `HttpOpenCostClient.fetch` 注入 live payload 直接解析成功：`argocd=0.00065`、`bs-restore-demo=0.00177`、不存在 namespace→`0`、demo（per-pod 多列加总）=`0.00726`。
  - fixture 的 namespace 集合為 live 集合子集；fixture 列形状僅多一個 `rawAllocationOnly` 欄位（取样時版本差異），不影響解析。
- 集群現況：`opencost-7455db55d9-hh7gd` 2/2 Running，image `ghcr.io/opencost/opencost:1.121.5`。

### 真实 API 形状與旧 mock 的差異（測試鎖住的重點）

| 差异 | 旧 MockOpenCostClient | 真实 API |
|---|---|---|
| 成本栏位 | `costs.totalCost` | 顶层 `totalCost`（aggregate 与 per-pod 皆然） |
| namespace | 单字串 | `properties.namespace` 可为字串或 list |
| 多列 | 单一列 | 同一 namespace 多 pod 列须加总 |
| window 参数 | 任意 | 绝对时间戳回 400（实测）；须用相对窗口（如 `1h`） |
| 外层形状 | `data` 为列 list | `data[0]` 为 key→row 的 dict |

`opencost_client.py`（工作包 K 建）已收这些形状；本包新增的 10 个测试用真实 fixture＋live 形状断言防回归，另含 `test_real_shape_reconcile_end_to_end`（真实 fixture 接 `reconcile_hour`，补扣 0.01 金额断言）。

## 2. SuspensionExecutor 真实 k8s 介面（1.46）

### 新檔 `billing_worker/k8s_client.py`

- `KubectlClusterClient`：实作 `suspension.ClusterClient` Protocol，全部操作经 kubectl 子程序：
  - `scale_deployment` → `kubectl scale deployment/<name> -n <ns> --replicas=N`
  - `get_replicas` → `kubectl get deployment/<name> -o jsonpath={.spec.replicas}`（NotFound 视为 0，与 Mock 一致；其他错误抛 `KubectlError`）
  - `list_deployments` → `kubectl get deployments -o jsonpath={.items[*].metadata.name}`
  - `delete_route` → `kubectl delete httproute/<hostname> -n <ns> --ignore-not-found`
  - `create_route` → `kubectl apply -f -`（stdin 喂预注册 manifest；未注册 fail-loud）
- `runner` 注入点：预设 `subprocess.run`（argv 列表不经 shell，60s timeout）；测试全用 FakeRunner。
- 认证：不写任何 kubeconfig／凭据，由 kubectl 环境（KUBECONFIG／IRSA）提供；可选 `--context`。
- 【不確定】HTTPRoute 资源名＝subdomain hostname 的假设，需以 portal／gateway 实际部署命名惯例校准；不符时调整 `delete_route`／`create_route`。

### 新檔 `tests/test_k8s_client.py`（11 测试）

命令构造逐字断言（scale argv、--context、jsonpath 解析、NotFound→0、ignore-not-found、manifest 缺失抛错、stdin apply）＋ `test_suspend_resume_full_flow_via_kubectl_client`：web(3)／api(2) 两 deployment 全流程 suspend→resume，副本数快照还原与路由重建皆断言。

## 3. 验收证据

```
$ cd hwyuan-operators/billing-worker && python3 -m pytest tests/ -q
51 passed in 0.16s
```

- 分布（pytest --collect-only 实数）：test_billing_worker 13＋test_billing_extensions 18＋test_opencost_real_integration 9＋test_k8s_client 11＝51，全過、無 skips。
- Live 验证（本包执行，port-forward 后已关闭）：
  ```
  GET /allocation/compute?window=1h&aggregate=namespace → 200, 32 namespaces
  GET /allocation/compute?window=1h                    → 200, 185 rows
  HttpOpenCostClient 解析 live payload：argocd=0.00065, bs-restore-demo=0.00177, demo(加总)=0.00726
  ```
- 未执行任何真实 kubectl 写操作（scale／delete／apply 全部 FakeRunner）。

## 4. 未解決事項

1. **1.46 Lab 演練**：真实集群对 whoami／tenant deployment 实际缩 0＋还原（需集群写权限演练窗口；本包依限制只到 kubectl 命令层＋mock 验证）。
2. **HTTPRoute 命名假设**【不確定】：`httproute/<hostname>` 需与 portal 实际 route 命名对齐后校准。
3. `create_route` 的 manifest 注册来源：目前需呼叫端（部署脚本／portal）预先 `register_route_manifest`；正式接线时机待定。
4. cron 排程（每 5 分钟预估／每小时对帐）与正式定价：沿袭工作包 K 的未做项，部署端接线。
5. OpenCost 对帐目前用相对 window（`1h`）；若需绝对小时回溯，OpenCost 此版本回 400，需升级或改用其 provider 端点（【不確定】1.121 之后版本行为）。