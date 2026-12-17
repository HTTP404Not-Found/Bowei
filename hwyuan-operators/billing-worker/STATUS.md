# billing-worker（任務 1.45）STATUS

## 狀態：核心邏輯與單元測試完成 ✅

實作內容（Python 3.14，Decimal 計費，mock OpenCost，無真實網路呼叫）：

| 檔案 | 內容 |
|---|---|
| `billing_worker/rates.py` | `RateCard` 費率表；`estimate_hourly_rate`：CPU 核心 × 費率 + 記憶體 GB × 費率 + GPU × 費率，乘副本數 → 小時費率；`estimate_for_period`：任意時長預估扣款；专属節點依實例小時計（`dedicated_instance_hourly`） |
| `billing_worker/reconcile.py` | `MockOpenCostClient`（mock OpenCost 回應，注入每 namespace/小時成本）；`reconcile_hour`：每小時對帳，`adjustment = actual - estimated`，多退少補 |
| `billing_worker/state.py` | `BillingStateMachine`：ACTIVE → LOW_BALANCE（通知）→ GRACE_PERIOD（預設 72h）→ SUSPENDED（`on_suspend` hook：縮到 0、撤路由）；儲值轉正 → ACTIVE（`on_resume`） |
| `billing_worker/worker.py` | `BillingWorker`：`estimate_tick`（每 5 分鐘預估扣款入帳）、`reconcile_tick`（每小時 OpenCost 對帳）、`topup`（儲值恢復）、`LedgerEntry` 帳務紀錄、`on_scale_down` hook 註冊 |
| `tests/test_billing_worker.py` | 13 個單元測試全過 |

## 測試覆蓋

小時費率計算（含 GPU、副本數）、5 分鐘扣款、专属實例小時計、tick 入帳與餘額、對帳補扣/退費、狀態機（低餘額→寬限→停機→儲值恢復）、worker 停機 hook 與恢复流程。

## 未做（超出本任務範圍）

- 通知 sending、cron 排程器（DoD 的「每 5 分鐘」「每小時」由呼叫端排程，本元件提供 tick 函式）。
- 费率數值為示例費率表，实际定价待使用者確認。

## 2026-12-16 工作包 K 更新（1.45／1.46 收尾）

新增模块（既有檔未改）：

| 檔案 | 內容 |
|---|---|
| `billing_worker/opencost_client.py` | `HttpOpenCostClient`：真 OpenCost Allocation API client stub（`GET /allocation/compute?window=…&aggregate=namespace`），实作 `OpenCostClient` 協定可直接注入 `BillingWorker`／`reconcile_hour`；HTTP 層可注入 `fetch`（預設 urllib，测试零網路）；非 200／坏 JSON 抛 `OpenCostError`；namespace 查无回传 0；多列加总、list 形状 namespace 皆收 |
| `billing_worker/persistence.py` | `SqliteBillingStore`（stdlib sqlite3，零依赖；`BillingStore` Protocol 可换 Postgres）＋ `sync_worker_to_store`／`load_worker_from_store`：余额、ledger、状态机（含 grace/suspend 时间戳）持久化；重啟还原后停機 hook 重新绑定不失效 |
| `billing_worker/suspension.py` | 1.46 停機执行鉤子：`SuspensionExecutor`（缩 0 前快照副本数、撤 HTTPRoute；恢复从快照还原，冪等）＋ `MockClusterClient`（记录呼叫）＋ `attach_suspension(worker, executor)` 一次挂好 on_scale_down／on_resume；`ClusterClient` Protocol 供真实 k8s API 实作注入 |
| `tests/test_billing_extensions.py` | 18 个新测试（OpenCost client 6＋端到端 reconcile 2、持久化 4、停機鉤子 6） |

測試：31 passed（原 13＋新 18），`pytest -q` 全過。

仍未做（需集群／真实环境，本包不碰 cluster）：

- 真实 k8s `ClusterClient` 实作（kubectl／kubernetes API 下达缩 0 与撤路由）；Lab 集群演练（WORK-BREAKDOWN 1.46 下一步③）。
- OpenCost 部署到 Lab（helm；gitops 骨架已在 `hwyuan-gitops/platform/opencost`，任务 1.44）。
- 通知 sending、cron 排程、正式定价。

## 2026-12-16 工作包 BJ 更新（1.45／1.46 收尾 2）

新增／改寫（未刪除或搬移任何檔案）：

| 檔案 | 內容 |
|---|---|
| `billing_worker/opencost_client.py`（改寫） | 對上 Lab 集群真实 OpenCost（chart 2.5.36／appVersion 1.121.5，port-forward 取樣）的實際 JSON 形狀：`{"code":200,"data":[…]}`，`data` 為單一 dict 的 list；三种形状皆相容——(1) `/allocation/compute?aggregate=namespace` 的 dict key＝namespace、(2) 無 aggregate 的 dict key＝pod 路徑、(3) list 形状；`totalCost` 顶层 float 直接 `Decimal(str(raw))`（科学记号 4e-05 亦正確）；window 只收相對窗（`1h`／`today` 等；绝对 ISO 时间戳 OpenCost 回 400） |
| `billing_worker/k8s_client.py`（新檔） | 1.46 真 k8s 介面骨架：`KubectlClusterClient`（kubectl 子程序，`Runner` 可注入故測試零集群）实作 `suspension.ClusterClient` 協定——`scale_deployment`（`kubectl scale --replicas`）、`get_replicas`（jsonpath）、`list_deployments`（jsonpath items）、`delete_route`（`kubectl delete httproute --ignore-not-found`，冪等）、`create_route`（`kubectl apply -f -`，未注册 manifest 抛 `KubectlError` fail-loud）；HTTPRoute 资源名＝subdomain hostname 為假設【不確定】（portal backend 無既存對照） |
| `tests/fixtures/opencost_allocation_aggregate_ns_real.json`、`opencost_allocation_rows_real_trimmed.json`（新檔） | 真实集群取样 fixture（节点 IP 已匿名化 `ip-172-31-0-41`→`ip-10-0-0-1`，JSON 结构零更动） |
| `tests/test_opencost_real_integration.py`（新檔） | 9 個整合測試：用真实形状 fixture 對 `sum_namespace_cost`／`HttpOpenCostClient`（注入 fake fetch）回归，含科学记号、空 data、非 200、坏 JSON、绝对窗 400 行为 |
| `tests/test_k8s_client.py`（新檔） | 11 個測試：`FakeRunner` 注入下验证五条 kubectl 命令映射、NOT_FOUND 冪等、未注册 manifest fail-loud、与 `SuspensionExecutor` 端到端（suspend 缩 0＋撤路由／resume 还原） |

測試：51 passed（原 31＋新 20），`pytest -q` 全過。

仍未做（需集群演练，本包只唯读取样、未对集群下达任何变更）：

- `KubectlClusterClient` 在 Lab 集群的真实 dry-run／演练（scale、httproute 命名确认）。
- 通知 sending、cron 排程、正式定价。

## 2026-12-16 工作包 CQ 更新（1.45／1.46 接真資料與真实 k8s 介面）

| 檔案 | 內容 |
|---|---|
| `billing_worker/k8s_client.py` | `KubectlClusterClient`：以 kubectl 子程序实作 `suspension.ClusterClient` Protocol（scale／get replicas jsonpath／list deployments／delete httproute --ignore-not-found／apply route manifest via stdin）；`runner` 可注入（預設 subprocess，60s timeout），不寫任何憑据；NotFound→0 副本、其他錯誤抛 `KubectlError`、manifest 未注册 fail-loud |
| `tests/fixtures/opencost_allocation_aggregate_ns_real.json` | 真实 OpenCost API 取样（aggregate=namespace，12 ns；仅匿名化节点 IP） |
| `tests/fixtures/opencost_allocation_rows_real_trimmed.json` | 真实 per-pod 列形状取样（trimmed） |
| `tests/test_opencost_real_integration.py` | 9 测试：真实形状解析（顶层 totalCost、多列加总、400 on 绝对 window、reconcile 端到端、旧 mock 回归） |
| `tests/test_k8s_client.py` | 11 测试：命令构造逐字断言＋suspend→resume 全流程（FakeRunner，零真实集群呼叫） |

測試：51 passed（原 31＋新 20），`pytest -q` 全過。Live 交叉驗證：本包以 port-forward 對运行中 OpenCost（1.121.5）抓 `/allocation/compute?window=1h`（32 ns／185 列，code 200），`HttpOpenCostClient` 直接解析成功；fixture 形状與 live 一致。詳見 `docs/WORKPKG-CQ.md`。

仍未做（沿袭 WORKPKG-K＋本包新發現）：

- 1.46 Lab 集群缩 0 實際演練（需集群写权限演练窗口）。
- HTTPRoute 命名假设【不確定】：`httproute/<hostname>` 需与 portal 实际命名对齐。
- `create_route` manifest 注册来源（部署脚本／portal 预注册）接线时机。
- cron 排程、正式定价、OpenCost 绝对 window 回溯（此版本回 400）。
## 2026-12-16 工作包 IC 更新（1.46 真实集群實測）

| 檔案 | 內容 |
|---|---|
| `billing_worker/k8s_client.py`（修 1 行） | **bug fix**：`field(default_factory=default_runner)` 会在构造时呼叫 `default_runner()`（TypeError），改为 `lambda: default_runner`——预设 subprocess runner 路径首次可构造；51 测试无回归 |
| `scripts/ic146_rehearsal.py`（新檔） | 1.46 集群演练脚本：自建 ns `ic146-rehearsal`（web 2／api 3 副本＋HTTPRoute `ic146-demo.example.com`），走完整链路 `BillingStateMachine`（负余额→LOW_BALANCE→GRACE→73h SUSPENDED）→ `attach_suspension` hook → `KubectlClusterClient`（真 runner）缩 0＋撤路由；`topup` → resume 快照還原＋apply manifest；12 项断言＋冪等验证；测毕删 ns |
| `scripts/ic146_rehearsal_output.txt`（新檔） | 实测输出：12/12 PASS、9 次 kubectl 呼叫清单（scale/delete httproute/apply 逐条）；两次执行皆全过 |

集群实况证据：停机后 `replicas={api:0, web:0}`、Running pods=0、httproute 清空；恢复后 `replicas={api:3, web:2}`、5 pod 全 Running、HTTPRoute 重建。详见 `docs/WORKPKG-IC.md`（hwyuan/docs/）。

仍未做：HTTPRoute 命名假设未与 portal 校准；`register_route_manifest` 正式接线来源；executor 快照持久化（重启丢失）；cron／定价（沿袭）。

## 2026-12-16 工作包 IU 更新（1.45 cron／排程入口＋真實 OpenCost 實跑）

| 檔案 | 內容 |
|---|---|
| `billing_worker/cron.py`（新檔） | **cron／排程入口**（CQ 未解決事項「cron 排程…部署端接線」落实）：`python3 -m billing_worker.cron`，`--modes estimate｜reconcile｜both`；`--db` SQLite 持久化（每輪 `sync_worker_to_store`，重啟余额／ledger／狀態机延续）；`--tenants-file`／`--tenants-json` 租戶配置（既有租戶不重复注册、余额不重置）；`--opencost-url`／`--cluster-id`；`--hour-window`（只支援相對窗口，OpenCost 绝对时间戳回 400）；`--now` 回放；fetch 可注入测试；零集群写操作（停机 hooks 属 1.46，默认不挂接）；`build_worker`／`run_pass`／`load_tenant_specs`／`TenantSpec` 可被部署端复用 |
| `config/tenants.example.json`（新檔） | 租戶配置範例（demo-lab／ns demo／余额 10.00／1C2G×3） |
| `tests/test_cron.py`（新檔） | 10 測試：零真實网络（fake fetch 回傳 CQ 真實形狀 fixture）、TenantSpec 必填/默认、配置读取（文件/inline/wrapper）、SQLite 跨进程持久化（重启余额延续）、estimate 扣款金额、reconcile 用真实 fixture 對帳（note 含 actual）、modes 顺序/无效值、run_cli 端到端（rc 0/2、summary JSON） |
| `scripts/iu_cron_output.txt`（新檔） | 実跑证据（2026-12-16）：port-forward 真实 OpenCost 1.121.5（HTTP 200）；pass1 modes=both（estimate −0.0175、reconcile est=0.21 actual=0.0036 → 退款 −0.2064，余额 10→10.1889）；pass2 无 tenants-file 从 SQLite 重建（余额延续 10.1889→10.1714）；SQLite tenants／machine_state／ledger 三表内容 dump |
| `data/billing-live.sqlite`（新檔，実跑產物） | 實跑持久化数据库（证据留存；未删除） |

測試：61 passed（原 51＋新 10），`pytest -q` 全過。詳見 `docs/WORKPKG-IU.md`。

仍未做（見 `docs/WORKPKG-IU.md` 未解決事項）：正式租戶来源接线（portal DB tenants/apps 表）【不確定】；cron 部署端落地（systemd timer／K8s CronJob manifest）；正式定价；OpenCost 绝对 window 回溯（此版本回 400）；相对窗口 1h 与目标小时成本的偏差验证。
