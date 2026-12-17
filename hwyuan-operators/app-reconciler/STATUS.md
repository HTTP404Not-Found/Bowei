# app-reconciler（1.38）STATUS

## 狀態：完成 ✅

## 目標
比對 desired（portal DB 的 app list：name、image、replicas、values）與
actual（Argo CD Application list），產生差異報告（missing / orphan / drift），
並轉換為矯正動作（create / update / delete Application）。

## 結構
```
app-reconciler/
├── app_reconciler/
│   ├── __init__.py       # 公開 API
│   ├── models.py         # AppSpec / ActualApplication / DriftItem / Action / DiffReport
│   ├── interfaces.py     # AppStore、ArgoCDClient Protocol（可注入介面）
│   ├── reconciler.py     # diff_desired_vs_actual() + Reconciler
│   ├── mocks.py          # InMemoryAppStore / FakeArgoCDClient（含 call audit log）
│   └── cli.py            # demo CLI（--apply 執行矯正）
├── tests/
│   └── test_reconciler.py  # 14 個單元測試
├── STATUS.md
└── VERIFY.md
```

## 核心邏輯
- **missing**：DB 有、Argo CD 沒有 → `create` Action
- **orphan**：Argo CD 有、DB 沒有 → `delete` Action
- **drift**：兩邊都有但 image/replicas/values 不同 → `update` Action
- 重複名稱視為資料錯誤，丟 `ValueError`
- `Reconciler.reconcile(apply=False)` 只出報告不寫入；`apply=True` 透過注入的
  ArgoCDClient 執行；apply 後 `is_converged()` 應為 True（冪等）

## 依賴
無第三方依賴（純 stdlib + pytest 開發依賴）。Python 3.14。

## 與後端整合點
hwyuan-portal/backend 的 `App` model（name/image/replicas/run_options.values）
即 desired 來源；實際接線時實作 `AppStore`（查 DB）與 `ArgoCDClient`
（打 Argo CD API）兩個 Protocol 即可注入，核心邏輯無需改動。

## 2026-12-16 工作包 IU 更新（1.38 真實 Argo CD 接線＋實測）

| 檔案 | 內容 |
|---|---|
| `app_reconciler/k8s_client.py`（新檔） | **真實 `ArgoCDClient` 實作** `KubectlArgoCDClient`：以 kubectl 子程序下達 Application CRUD（get applications.argoproj.io -o json／apply -f - via stdin／delete --ignore-not-found）；`runner` 可注入（預設 subprocess，60s timeout），零憑據写死；label `hwyuan.uk/managed-by` 圈定管理範圍（platform app 不纳入 diff，杜絕誤刪 orphan）；annotation `hwyuan.uk/app-spec` 存 image/replicas/values 作為漂移比對 source of truth；destination ns 依 `<tenant>--<app>` 推導 `t-<tenant>`；`repo_url` 未設置 fail-loud；`dry_run`（--dry-run=server）與 `auto_sync`（prune+selfHeal）可選；`from_env()` 讀 ARGOCD_* 环境变數 |
| `tests/test_k8s_client.py`（新檔） | 19 測試：FakeRunner／StatefulFakeCluster 锁住 argv/stdin 逐字构造、list 过滤非 managed app、annotation round-trip、manifest 内容（argoproj.io/v1alpha1、t-* destination、手動 sync 默认）、错误路径（非零 rc／坏 JSON／坏 annotation／repo_url 缺失 → KubectlError）、Reconciler×假集群端到端收敛（create→drift→update→delete→converged）、from_env、calls 审计 |
| `scripts/iu138_rehearsal.py`（新檔） | 1.38 真实集群演练：测试 Application `iu138-rehearsal--probe`（project default、gitops 既有 placeholder repoURL、無 syncPolicy→零资源落地），8 步骤 list→diff-missing→dry-run→create→round-trip→converged→drift→update→delete，finally 清理保证 |
| `scripts/iu138_rehearsal_output.txt`（新檔） | 实测输出：**8/8 ALL PASS**（2026-12-16，Lab 集群 k8s v1.37.3+rke2r1，真实 Argo CD）；演練後 `kubectl get applications.argoproj.io -n argocd` 為空 |

測試：33 passed（原 14＋新 19），`pytest -q` 全過。詳見 `docs/WORKPKG-IU.md`。

仍未做（見 `docs/WORKPKG-IU.md` 未解決事項）：portal backend `ARGOCD_BACKEND=kubectl`
正式接線（範圍外，hwyuan-portal/）；租戶 ns 命名 `t-<username>` vs `tenant-<tenant_id>`
不一致【不確定】；AppProject `tenants` 与 sourceRepos placeholder 校准；sync 状态
欄位（sync_status/health_status）来自 annotation 而非 Argo CD status 深读。
