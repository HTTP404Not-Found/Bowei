# 工作包 IU：1.38 app-reconciler 真實 Argo CD 接線＋1.45 billing-worker cron 實跑

日期：2026-12-16。範圍：`hwyuan-operators/{app-reconciler,billing-worker}/` ＋本檔。
未改其他元件、未刪除或搬移任何檔案。全程不寫任何金鑰／憑據（kubectl 認證由
KUBECONFIG 環境提供）。

## 結論

| 項 | 狀態 | 摘要 |
|---|---|---|
| 1.38 真實 Argo CD client | ✅ 完成＋實測 | `KubectlArgoCDClient`（kubectl 子程序、runner 可注入）實作 `ArgoCDClient` Protocol；Lab 集群 8/8 演练全過 |
| 1.38 測試 | ✅ | app-reconciler **33 passed**（原 14＋新 19） |
| 1.45 cron／排程入口 | ✅ 完成＋實跑 | `python3 -m billing_worker.cron`（estimate／reconcile／both＋SQLite 持久化）；真實 OpenCost 兩輪實跑成功 |
| 1.45 測試 | ✅ | billing-worker **61 passed**（原 51＋新 10） |
| 矩陣影響 | 1.38 部分→元件側完成 | portal backend `ARGOCD_BACKEND=kubectl` 正式接線在 hwyuan-portal/（範圍外，列未解決事項） |

## 1.38 app-reconciler：真實 Argo CD 接線

### 新增（hwyuan-operators/app-reconciler/）
- `app_reconciler/k8s_client.py`：`KubectlArgoCDClient` 實作
  `interfaces.ArgoCDClient` Protocol——
  - `list_applications` → `kubectl get applications.argoproj.io -n <ns> -o json`，
    只回傳带 label `hwyuan.uk/managed-by: app-reconciler` 的 Application
    （platform／其他管轄的不纳入 diff，**杜絕被誤判 orphan 刪除**）。
  - `create/update_application` → `kubectl apply -f -`（manifest 经 stdin，幂等 upsert）。
  - `delete_application` → `kubectl delete application.argoproj.io/<name> --ignore-not-found`。
  - 漂移比對 source of truth：annotation `hwyuan.uk/app-spec` 存
    `{image, replicas, values}`（即 `_TRACKED_FIELDS`），list 时读回组
    `ActualApplication`。
  - destination namespace：`<tenant>--<app>` → `t-<tenant>`（portal 租戶 ns 慣例），
    否则 `default_namespace`。
  - `repo_url` 未設置抛 `KubectlError`（fail-loud，不产 placeholder manifest）；
    `dry_run`（--dry-run=server）、`auto_sync`（prune+selfHeal，默认关→手動 sync，
    创建 Application 不会自动部署任何资源）；`from_env()` 读 ARGOCD_* 环境变數；
    `calls` 全程审计。
- `tests/test_k8s_client.py`：19 測試（FakeRunner＋StatefulFakeCluster，零真實集群
  呼叫）：argv/stdin 逐字斷言、managed label 过滤、annotation round-trip、
  manifest 内容、错误路径（非零 rc／坏 JSON／坏 annotation／repo_url 缺失）、
  Reconciler×假集群端到端收敛（create→drift→update→delete，platform app 不动）、
  from_env、calls 审计。
- `scripts/iu138_rehearsal.py`＋`scripts/iu138_rehearsal_output.txt`：真实集群演练
  （测试 Application `iu138-rehearsal--probe`，project `default`、gitops 既有
  placeholder repoURL、無 syncPolicy → 零资源落地；finally 清理保证）。

### 1.38 驗收證據（真实集群，2026-12-16）
```
$ KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml python3 scripts/iu138_rehearsal.py
[PASS] 1-list-before — managed apps=0
[PASS] 2-diff-missing — {'missing': 1, 'orphan': 0, 'drift': 0, 'actions': 1}
[PASS] 3-dry-run-apply — --dry-run=server 通过
[PASS] 4-create-list-roundtrip — actual=iu138-rehearsal--probe image=nginx:1.27-rehearsal
       replicas=1 values={'os': 'linux', 'workpackage': 'IU'} sync=Unknown health=Unknown
[PASS] 5-converged-after-create
[PASS] 6a-drift-detected — {'missing': 0, 'orphan': 0, 'drift': 1, 'actions': 1}
[PASS] 6b-converged-after-update
[PASS] 7-delete-gone — managed apps left=0

ALL PASS (8 checks)
```
演練後 `kubectl get applications.argoproj.io -n argocd` → `No resources found`
（清理确认）。集群：Lab k8s `v1.37.3+rke2r1`，Argo CD 全套 Running。

## 1.45 billing-worker：cron／排程＋真實 OpenCost 實跑

### 新增（hwyuan-operators/billing-worker/）
- `billing_worker/cron.py`：**cron／排程入口**（CQ 未解決事項「cron 排程…部署端
  接線」落实）。CLI：`--modes estimate|reconcile|both`、`--db`（SQLite，每輪
  `sync_worker_to_store`，重啟余额／ledger／狀態机延续）、`--tenants-file`／
  `--tenants-json`（既有租戶不重复注册、余额不重置）、`--opencost-url`、
  `--cluster-id`、`--hour-window`（只支援相對窗口；OpenCost 對絕對时间戳回 400
  `illegal window`，CQ 实测）、`--now`（回放）；`fetch` 可注入；零集群写操作
  （停机 hooks 属 1.46 `suspension.attach_suspension`，默认不挂接）。
  cron 範例（部署端）：
  ```
  */5 * * * * python3 -m billing_worker.cron --db data/billing.sqlite --opencost-url http://opencost.opencost.svc:9003 --modes estimate
  0  * * * * python3 -m billing_worker.cron --db data/billing.sqlite --opencost-url http://opencost.opencost.svc:9003 --modes reconcile
  ```
- `config/tenants.example.json`：租戶配置範例。
- `tests/test_cron.py`：10 測試（fake fetch 回傳 CQ 真實形狀 fixture，零真實网络）：
  TenantSpec 必填/默认、配置读取（文件/inline/wrapper）、SQLite 跨进程持久化
  （重启余额延续）、estimate 扣款金额、reconcile 真实 fixture 對帳、modes 顺序/
  无效值、run_cli 端到端（rc 0/2、summary JSON）。

### 1.45 驗收證據（真實 OpenCost 實跑，2026-12-16，完整输出 `scripts/iu_cron_output.txt`）
port-forward 集群 `opencost` ns 服務（OpenCost 1.121.5），`/allocation/compute?window=1h` → HTTP 200。

- **pass 1（modes=both）**：
  - estimate：`amount=-0.0175 -> 9.9825`（1C2G×3，5 分鐘預估）
  - reconcile：**真實 OpenCost demo ns 實際成本 0.0036**，est=0.21 → 退款
    `amount=-0.2064 -> 10.1889`（多退少補邏輯在真實資料上生效）
  - 状态机 `active`；ledger 2 筆入 SQLite。
- **pass 2（modes=estimate，無 --tenants-file）**：從 SQLite 重建 worker，
  余额延续 `10.1889 → 10.1714`（跨进程持久化验证）；ledger 累计 3 筆。
- SQLite dump：`tenants(demo-lab, demo, 10.1714)`／`machine_state(active)`／
  `ledger` 三筆明細（含 note `demo-lab reconcile 1h: est=0.21 actual=0.0036`）。

### 測試總數
```
app-reconciler:  33 passed in 0.04s
billing-worker:  61 passed in 0.46s
```
（Python 3.14.9／pytest 9.2.0；另：portal backend `test_workpkg_ak.py`＋
`test_apps.py` 基线 34 passed，本包未动 portal。）

## 未解決事項（供后续工作包）

1. **portal backend 正式接線**（範圍外，hwyuan-portal/）：`app/services/app_reconciler.py`
   的 `ARGOCD_BACKEND` 切换点（现 `memory` 预设、真实 client 抛 RuntimeError）接到
   operators 侧 `KubectlArgoCDClient` 同构实作——portal venv 未装 `app_reconciler`，
   需镜像或打包；`repo_url` 与 AppProject `tenants` 的 sourceRepos placeholder
   （REPLACE_OWNER／REPLACE_ACCOUNT）需先定案，否则真实 Application 无法指向
   可拉取的 chart source。【不確定】租戶 ns 命名 `t-<username>`
   （services/tenants.py）vs `tenant-<tenant_id>`（services/k8s_exec.py）不一致，
   正式接线前需校准 destination 推导。
2. **sync 状态深读**：目前 `sync_status`／`health_status` 从 Application status 读取，
   但演练中刚创建的 app 为 `Unknown`（controller 尚未 reconcile）；正式接线应考虑
   等待/轮询 status 或改以 `kubectl get ... -o jsonpath` 读 `.status.sync.status`。
3. **cron 部署端落地**：本包提供入口与 SQLite 持久化；systemd timer／K8s CronJob
   manifest／正式租戶来源（portal DB tenants/apps 表）接线未做。【不確定】正式
   租戶配置来源与时机。
4. **OpenCost 窗口语义**：绝对时间戳回 400（此版本限制），每小时对帐用相对窗口
   `1h`——与「目标小时成本」的偏差未验证。
5. **正式定价**：RateCard 仍为预设费率（沿袭 WORKPKG-K）。
6. **`data/billing-live.sqlite`**：実跑產物留存于 billing-worker/（证据），正式
   部署应改路径并纳入 gitignore 讨论（hwyuan 根目录非 git repo，无 .gitignore 可查）。
