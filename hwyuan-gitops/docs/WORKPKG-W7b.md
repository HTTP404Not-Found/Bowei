# WORKPKG-W7b：同步 descheduler commit＋清查 OutOfSync apps（＋ Kyverno RBAC 事故應變）

- 日期：2026-12-17
- 依據：前包 W7 因 repetition loop 失敗、未產出 WORKPKG；本包為小範圍重派。
- 環境：`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`（SSM tunnel）；RKE2 v1.37.3+rke2r1／Argo CD v2.13.3。
- 工具：`kubectl`＋`kubectl -n git-source exec`（git-daemon）；所有 git 側修正一律走 work repo → git-daemon → ArgoCD auto-sync，**不採 ad-hoc apply**（selfHeal 會回滾）。
- 範圍限制：不改 `STATUS-MATRIX.md`；範圍小、少讀檔。

## 結論（摘要）

1. **descheduler（任務 1）：无需投递。** git-daemon repo 早已含 `cfe11d3`（balance plugins 修正），`platform-descheduler` = Synced/Healthy，集群 ConfigMap 已含 `plugins.balance.enabled: [RemoveDuplicates, LowNodeUtilization]`。該 commit 係平行工作包順帶推送，非 W7 完成。
2. **OutOfSync apps（任務 2）：初查 6 個，全數修復 → 32 個 Application 全部 Synced。** 其中 3 個修復進 git（`a22e7b8`）、2 個為集群端清理、1 個（ua9-wave）為殭屍 pod 清除。
3. **Kyverno RBAC 事故（sync nudge 期間引爆）：已解除。** 根因為聚合型 ClusterRole 的 `app.kubernetes.io/instance` label 漂移＋不明來源持续覆寫；以 2 個 ClusterRoleBinding 直接綁定 SA 修復（ad-hoc＋本地 commit `d9cc6c3`，**尚未投递 git-daemon**）。label 漂移的覆寫來源仍未查明，列為待查。

## 任務 1：descheduler commit `cfe11d3` 同步

- git-daemon（`git-daemon-54f7444497-lgn2z`，repo `/git/hwyuan-gitops.git`）HEAD 歷史已含 `cfe11d3`：
  `cd9f799`(V1b) → **`cfe11d3`**(descheduler balance plugins) → `803c7e4` → `1c12378` → `dea40dc`。
- `kubectl -n argocd get app platform-descheduler`：`sync=Synced health=Healthy`（revision 隨 git-daemon HEAD 前进，目前 `541ccbf`，已涵蓋 `cfe11d3`）。
- 集群生效核對：`kubectl -n descheduler get cm descheduler` 已含
  `plugins.balance.enabled: [RemoveDuplicates, LowNodeUtilization]`＋pluginConfig（DefaultEvictor labelSelector `platform.hwyuan.uk/rebalance: allowed`；thresholds cpu/memory/pods=60、targetThresholds=80）。
- **處置：无需 git bundle 投遞**（commit 已在 repo 且已生效）。

## 任務 2：OutOfSync apps 清查與修復

初查 `kubectl -n argocd get apps | grep -v Synced` 得 6 個，逐一追因：

| App | 根因 | 修法 | 落點 |
|---|---|---|---|
| platform-metrics-server | `manifests.yaml` nodeSelector `control-plane: true` 為 YAML bool，ArgoCD patch 拒收 `unrecognized type: string`（與 UA4a `be419b5` alb-controller 同類；`values.yaml` 原即字串但未 use） | bool → 字串 `"true"` | git `a22e7b8` |
| platform-traefik / -admin / -security | 三 app 冪等宣告同名 `Namespace/traefik`，外部 kubectl apply 寫入 `instance` label 致 admin/security 永久 OutOfSync | ApplicationSet `platform` 加 `ignoreDifferences`：`Namespace/traefik` 的 `/metadata/labels` | git `a22e7b8` |
| platform-kyverno-policies | 4 條 legacy `kyverno.io/v1` ClusterPolicy 被 Kyverno v1.20 webhook 拒收（`legacy kyverno.io policies are no longer supported`），致 sync 永久失敗＋upgrade hook 背壓 | `policies/kyverno/kustomization.yaml` 移除 4 條 legacy（CEL 6 政策已上線；legacy 4 檔保留目錄僅供參考） | git `a22e7b8` |
| platform-kyverno | upgrade hook `kyverno-check-legacy-policies` 達 backoff 上限（`found 4 legacy policy resource(s)`） | 集群端删除 4 個 legacy ClusterPolicy（`dedicated-mutate/validate`、`shared-pool-mutate/validate`）；先確認其 `argocd.argoproj.io/tracking-id` 全空（手動 apply 產物、非 Argo 管理，故 Argo 永不 prune） | 集群端 |
| ua9-wave | 卡 `waiting for healthy state of batch/Job/seeder`；seeder pod `ContainerStatusUnknown` 殭屍 | force-delete 殭屍 seeder pod；Job 已 `SuccessCriteriaMet` | 集群端 |

**結果：32 個 Application 全部 Synced**（`kubectl -n argocd get apps | grep -v Synced` → 空）。

## Kyverno RBAC 事故（sync nudge 期間引爆）

### 觸發
為解 platform-kyverno 的 hook backoff，以 `kubectl -n argocd patch app platform-kyverno` 觸發 sync（revision `a22e7b8...`）。sync 轉 Synced 後，**Kyverno admission/background controller 瞬間失去 RBAC 權限**：
- 所有 admission-controller pod `0/1`、readiness probe 回 500；background-controller `CrashLoopBackOff`（`main.go:190 sanity checks failed ... cannot get resource "customresourcedefinitions"`）。
- `kyverno-svc` endpoints `ready=[]`；4 個 mutating/validating webhook **failurePolicy 全 = Fail**（fail-closed）→ **阻挡非排除 namespace 的資源建立**（全集群性事故）。

### 根因
Kyverno 採用**聚合型 RBAC**：主 ClusterRole（如 `kyverno:admission-controller`）以 `aggregationRule.clusterRoleSelectors`（含 `app.kubernetes.io/instance: kyverno`）聚合 `:core` 等子 ClusterRole。集群端 `kyverno:{admission,background,cleanup,reports}-controller:core` 的 `app.kubernetes.io/instance` label **漂移成 `platform-kyverno`**（git `manifests.yaml` 為 `kyverno`）→ selector 匹配不到 → 主 ClusterRole `rules: null` → controller SA 失去權限。

**关键複雜點：label 漂移有活跃覆寫來源，且未查明。**
- 實測 `kubectl label ... instance=kyverno --overwrite` 後聚合 momentarily 恢復（主 CR rules 14/14/12/11），但数十秒～数分钟內 label 又被改回 `platform-kyverno`、rules 歸 0，且四個 `:core` 全数被覆寫。
- 已排除：ArgoCD（git-daemon repo `manifests.yaml` 全为 `instance: kyverno`，19 筆、0 筆 platform-kyverno）；Helm（`helm list -A` 無 kyverno release、kyverno ns 無 helm-owned secret）；`:core` 的 `managedFields` 條數=0、`argocd.argoproj.io/tracking-id` 空（僅 `last-applied-configuration`，為過去 kubectl/Helm apply 殘留）。
- 结论：**X4 的「label 對齊」修法不持久**（覆寫來源活跃）；不能dependency在 label 上。

### 修復（durable）
新增 2 個 ClusterRoleBinding，**直接**把 `:core` ClusterRole 綁到 controller ServiceAccount，绕開脆弱且被覆寫的聚合／label：
- `kyverno:admission-controller:core` → SA `kyverno:kyverno-admission-controller`
- `kyverno:background-controller:core` → SA `kyverno:kyverno-background-controller`

修復後實測：`kubectl auth can-i`（各 SA）全 yes；Kyverno 全 pod `1/1 Running`；`kyverno-svc` endpoints `ready=2`；fail-closed 解除。

### 落地狀態（重要）
- 修復檔 `platform/kyverno/rbac-controller-bindings.yaml`＋`platform/kyverno/kustomization.yaml` 引用，已 commit 至 **work repo 本地 `d9cc6c3`**（parent `a22e7b8`）。
- **尚未投递 git-daemon**：git-daemon HEAD 已被平行工作包前进至 `541ccbf`（`a22e7b8`→`5c7fb9e`(VAP)→`541ccbf`(docs X4)），本地裸槽 `lab/rc4-git/hwyuan-gitops.git` main=`29faeab`（lineage 分歧、無 `5c7fb9e`）。投递需先 `git fetch` git-daemon 的 `541ccbf` → rebase `d9cc6c3` → git bundle 投遞（UA4a 流程）。
- 目前集群上的 2 個 CRBinding 為 **ad-hoc**（ArgoCD 未追踪、不會被 prune，故短期稳定），但**未入 git**，集群重建或人为删除即丢失。

## 變更清單

**已投递 git（commit `a22e7b8`，git-daemon 已含、ArgoCD 已 sync）：**
| 檔案 | 變更 |
|---|---|
| platform/metrics-server/manifests.yaml | nodeSelector `control-plane` bool→字串 `"true"`＋W7b 註解 |
| policies/kyverno/kustomization.yaml | 移除 4 條 legacy kyverno.io/v1 ClusterPolicy |
| bootstrap/applicationset-platform.yaml | 加 `ignoreDifferences`：`Namespace/traefik` `/metadata/labels` |

**本地 commit（`d9cc6c3`，未投递）：**
| 檔案 | 變更 |
|---|---|
| platform/kyverno/rbac-controller-bindings.yaml | 新增：2 個 ClusterRoleBinding（`:core`→controller SA）＋根因註解 |
| platform/kyverno/kustomization.yaml | `resources:` 加入 `- rbac-controller-bindings.yaml` |

**集群端操作（非 git）：**
- 删除 4 個 legacy ClusterPolicy（tracking-id 空、非 Argo 管理）。
- force-delete ua9 殭屍 seeder pod `seeder-jj4gb`。
- 建立 2 個 CRBinding（ad-hoc，見上）。
- 嘗試對齊 8 個 ClusterRole 的 `instance` label（被覆寫、不持久，已放棄此修法）。

**未動：** `STATUS-MATRIX.md`（本包禁止）；任何憑證值。

## 驗證

- `platform-descheduler`：`Synced/Healthy`，ConfigMap 含 `plugins.balance.enabled`。✅
- 全 32 Application：`grep -v Synced` → 空（全 Synced）。✅
- Kyverno：admission/background/cleanup/reports 全 `1/1 Running`；`kyverno-svc` endpoints `ready=2 notReady=空`；`auth can-i`（各 controller SA）全 yes。✅
- 已知残留（良性）：platform-kyverno 3 個 CRD（`mutatingpolicies`/`policies`/`clusterpolicies.kyverno.io`）sync 回 `metadata.annotations: Too long`，但三者 `Established=True`、app 仍 Synced/Healthy、webhook/policy 功能正常。

## 後續建議（待處理）

1. **投递 Kyverno CRBinding 修复入 git**（使其 durable、GitOps 管理）：work repo `d9cc6c3` rebase 至 git-daemon 現 HEAD → git bundle 投遞（UA4a 流程，注意 pod 名 `git-daemon-54f7444497-lgn2z` 與 chown）。投递前應先確認聚合 label 問題，避免 CRBinding 與聚合双軌並存造成困惑（CRBinding 較穩健，建議以它為準或先修 label 來源）。
2. **查明 `:core` label 覆寫來源**（根因）：四个 `:core` 的 `instance` 持续被改回 `platform-kyverno`，非 ArgoCD/Helm；需查 K8s audit log／events／是否有平行 worker 或脚本周期性 `kubectl apply`／Helm 渲染。在查明前，聚合型 RBAC 不可靠，应依赖 CRBinding。
3. **UA4b 演練部分**（LowNodeUtilization 為 requests-based、與 DoD「CPU>70% 逐出」口径不符）仍屬待處理，不在本包範圍。