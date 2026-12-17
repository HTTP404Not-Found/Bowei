# WORKPKG-W7d：投遞 W7c bundle（CRBinding 修復）進 git-daemon＋Argo sync 驗証＋查 `:core` label 覆寫來源

- 日期：2026-12-17（執行；承接 WORKPKG-W7c runbook）。
- 依據：W7c 任務 1（投遞→Argo 同步→驗證）、任務 2（`:core` label 覆寫來源）。
- 環境：`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`；git-daemon pod repo＝`/git/hwyuan-gitops.git`（ns `git-source`，唯讀 daemon、外部 push 拒收，更新一律走 bundle→pod 內 fetch，UA4a/X4 流程）。git-daemon pod＝`git-daemon-54f7444497-lgn2z`。
- 範圍限制：**不改 `STATUS-MATRIX.md`**；≤50 次模型呼叫；裸鏡像 `29faeab` 分岔保留、**切勿 force push**。

## 結果摘要（TL;DR）

- ✅ `platform-kyverno`：**Synced + Healthy**，revision＝`ba8b2680a34427b3cd8f32fcbae237daf9bde505`。
- ✅ **11 個 kyverno ClusterRoleBinding 全在**（含本包新增 `kyverno:cleanup-controller:core`、`kyverno:reports-controller:core`）。
- ✅ **4 個 kyverno controller 全 Running**：admission 2/2、background 1/1、cleanup 1/1、reports 1/1。
- ✅ 三批 bundle 全 **fast-forward** 投遞進 git-daemon（`git-daemon` main＝`ba8b268`），**未 force push**。
- ✅ sync operationState＝**Succeeded**（`finishedAt=2026-12-17T02:49:44Z`，`msg="successfully synced (no more tasks)"`）。
- 任務 2：`:core` label 覆寫來源定案＝**集群外 ad-hoc `helm template`＋`kubectl apply`**（git/Argo 之外）；RKE2 audit log 未啟用，無法指认確切写入者。

## 背景

W7c 已備妥 `w7c-delivery.bundle`（head `a15788d`，含 `d9cc6c3`：admission/background `:core` CRBinding）與投遞 runbook。但 `d9cc6c3` **只綁 admission/background** 的 `:core`；cleanup/reports 的 `:core` ClusterRole 仍是孤兒（無 binding）→ 两 controller 啟動檢查觸發 RBAC forbidden → CrashLoop → Argo sync 卡在「waiting for healthy state of `apps/Deployment/kyverno-cleanup-controller`」。本包補完此缺口，並走完「投遞→Argo 同步→驗證」全程。

## 執行過程

### 1. 投遞鏈（三批 bundle，全 fast-forward）

| bundle | head | 內容 | 投遞（pod 內 `git fetch`） |
|---|---|---|---|
| `w7c-delivery.bundle` | `a15788d` | docs W7c ＋ `d9cc6c3`（admission/background `:core` CRBinding） | `866cd0e..a15788d`（FF） |
| `w7d-delivery.bundle` | `9a74724` | 3 個超大 CRD 加 `ServerSideApply=true`（見 §2） | `a15788d..9a74724`（FF） |
| `w7d2-delivery.bundle` | `ba8b268` | cleanup/reports `:core` CRBinding（見 §3） | `9a74724..ba8b268`（FF） |

投遞手法（每批相同）：`kubectl -n git-source cp <bundle> $POD:/tmp/…` → `kubectl -n git-source exec $POD -- git --git-dir=/git/hwyuan-gitops.git fetch /tmp/….bundle main:refs/heads/main` → `rev-parse refs/heads/main` 確認前進。全程 plain FF、無 `--force`。

### 2. 中途阻塞一：3 個超大 CRD「metadata.annotations: Too long」→ SSA 修復（`9a74724`）

投遞 `a15788d` 後首次 sync 失敗：3 個超大 CRD（`policies.kyverno.io` 1,429,016 B、`clusterpolicies.kyverno.io` 1,428,839 B、`mutatingpolicies.policies.kyverno.io` 474,548 B）在 Argo **client-side apply** 收編時寫入 >262,144 B 的 `kubectl.kubernetes.io/last-applied-configuration` → `invalid: metadata.annotations: Too long`（retried 5 times）。

- 根因：这 3 個 CRD 的 `argocd.argoproj.io/tracking-id` 為空，Argo 以 client-side apply 收編 → 把整个物件塞進 last-applied annotation → 超過 262,144 B 上限。
- 修復：給这 3 個 CRD 逐資源加 annotation `argocd.argoproj.io/sync-options: ServerSideApply=true`（官方解法；SSA 不寫 last-applied、不受上限；blast radius 最小，不動 ApplicationSet/app 級 syncOptions）。
- commit `9a74724`；投遞後 sync 越過「Too long」，改卡在 cleanup-controller 健康等待（§3）。

### 3. 中途阻塞二：cleanup/reports CrashLoop → 補綁 `:core`（`ba8b268`）

`d9cc6c3` 檔內註解已預載「**如后续出现同类权限错误，比照办理**」→ 本輪依此授權補綁。實測錯誤：

- cleanup-controller：`namespaces is forbidden`（list）、`globalcontextentries.kyverno.io is forbidden`（list）。
- reports-controller：`customresourcedefinitions.apiextensions.k8s.io "…kyverno.io" is forbidden`（get，sanity check）。

確認孤兒 ClusterRole 的規則**恰好覆盖**上述缺口：

- `kyverno:cleanup-controller:core`：含 `namespaces`(get/list/watch)＋`globalcontextentries.kyverno.io`(全)＋`customresourcedefinitions`(get)。
- `kyverno:reports-controller:core`：含 `customresourcedefinitions`(get)。

修復：`platform/kyverno/rbac-controller-bindings.yaml` 追加 2 個 ClusterRoleBinding（比照 `d9cc6c3` 格式、純新增、重用既有 git 定義的 CR）。commit `ba8b268`。

### 4. 死鎖與解除

投遞 `ba8b268` 後 Argo 吸收（rev→`ba8b268`、`sync=OutOfSync`），但**旧 op（`9a74724`，`startedAt=02:25:58Z`）仍 Running**、卡在「waiting for healthy state of `kyverno-cleanup-controller`」→ 佔用 operation lock → 新 revision 的 sync 無法執行 → 新 CRBinding 永不落地 → cleanup 永不健康 → **死鎖**。

Argo API 不可達（in-pod `argocd` CLI → `localhost:8080 --plaintext` hang 180s timeout；`kubectl port-forward` 無法維持監聽）。改以集群端直接解除：

1. 手動 `kubectl apply` 兩個 CRBinding（內容＝自 git `ba8b268` 之 `rbac-controller-bindings.yaml` 抽出，**與 git 一致 → 無 drift**）。
2. `kubectl -n kyverno delete pod --wait=false` 重啟 CrashLoop 的 cleanup/reports pods，立即拾取新 RBAC。

結果：cleanup/reports 转 `1/1 Running` → 旧 op 健康閘門通過、釋放 lock → 新 op（`startedAt=02:48:21Z`）啟動 → hook batch 全 Complete → **sync Succeeded（`02:49:44Z`）**。

## 驗證

| 檢查 | 結果 |
|---|---|
| `platform-kyverno` sync | **Synced** |
| `platform-kyverno` health | **Healthy** |
| revision | `ba8b2680a34427b3cd8f32fcbae237daf9bde505` |
| git-daemon `refs/heads/main` | `ba8b268`（FF，未 force push） |
| kyverno ClusterRoleBinding 數 | **11**（含 `cleanup:core`、`reports:core`） |
| admission-controller | 2/2 Running |
| background-controller | 1/1 Running |
| cleanup-controller | 1/1 Running（restarts 0） |
| reports-controller | 1/1 Running（restarts 0） |
| sync operationState | **Succeeded**（`02:49:44Z`，no more tasks） |

`kubectl get clusterrolebindings | grep kyverno` → 11 筆：`admission-controller`／`admission-controller:core`／`admission-controller:view`／`background-controller`／`background-controller:core`／`background-controller:view`／`cleanup-controller`／**`cleanup-controller:core`**／`reports-controller`／**`reports-controller:core`**／`reports-controller:view`。

## 任務 2：`:core` label 覆寫來源

### 現象

`:core` 資源（ClusterRole 與 CRBinding）带完整 helm 风格 label：`app.kubernetes.io/instance: platform-kyverno`、`app.kubernetes.io/managed-by: Helm`、`helm.sh/chart: kyverno-3.10.0`、`app.kubernetes.io/version: 3.10.0`。git `platform/kyverno/manifests.yaml` 則為 `instance: kyverno`（93 处、0 处 `platform-kyverno`）。两者不一致。

### 证据链

| 嫌疑 | 結論 | 證據 |
|---|---|---|
| ArgoCD／git 來源 | **排除** | git 為 `instance: kyverno`；ApplicationSet source 為 kustomize（非 helm）→ Argo 渲染不出 `platform-kyverno`。 |
| 活跃 Helm release | **排除** | `helm list -A` 無任何 kyverno/platform release；全 ns 無 `sh.helm.release.*` secret → **当前无 helm 活动**。 |
| RKE2 audit log | **無法使用** | control node `i-089739bd5c907ece9` 的 `/var/lib/rancher/rke2/server/logs/` 無 `audit.log*`；config.yaml 無 audit 設定、kube-apiserver 無 `--audit-*` flags → **audit logging 未啟用**，無法指认写入者（user/sourceIP/userAgent）。 |
| ad-hoc `helm template`＋`kubectl apply` | **最可能来源** | `:core` 资源带完整 chart label（`chart: kyverno-3.10.0`）但**无 release secret** → 符合 `helm template`（client-side 渲染、**不建 release**）＋`kubectl apply` 特征；CRBinding 带 client-side `last-applied-configuration`（非 Argo SSA）→ 同走 `kubectl apply` 路径。 |

### 定論

`:core` label 覆寫來源＝**集群外 ad-hoc `helm template`（chart kyverno-3.10.0、instance/release name `platform-kyverno`）＋`kubectl apply`**，在 git/Argo 流程之外（对应 W7b「HE 包當初是 ad-hoc 套对了 RBAC、未回寫 git」）。因 RKE2 audit log 未啟用，**無法取得確切写入者**；若需指认，須先在 control node 啟用 RKE2 audit logging 再重現观察。

## 變更清單

| 檔案 | 變更 |
|---|---|
| `platform/kyverno/rbac-controller-bindings.yaml` | 追加 `cleanup:core`＋`reports:core` 两个 ClusterRoleBinding（commit `ba8b268`） |
| `platform/kyverno/manifests.yaml` | 3 個超大 CRD 加 `ServerSideApply=true` annotation（commit `9a74724`） |
| `docs/WORKPKG-W7d.md` | 新增（本文件） |
| `lab/rc4-git/w7d-delivery.bundle`、`w7d2-delivery.bundle` | 新增（repo 外产物，供追投/復原） |

**未动：** `STATUS-MATRIX.md`（本包禁止）；裸鏡像 `hwyuan-gitops.git`（`29faeab` 分岔保留、未 force push）；`d9cc6c3` 既有内容。

## 残留观察與後續建議

1. **CRBinding 缺 Argo `tracking-id`**：11 個 kyverno CRBinding（與 3 個超大 CRD）的 `argocd.argoproj.io/tracking-id` 皆為空 → 这些资源经 kubectl client-side apply 路径创建，Argo **未收编管理**（不會 selfHeal/prune）。app 仍报 Synced（比较未 flag）。**後續**：確認是否需讓 Argo 收编，使 RBAC 修复完全 gitops durable；若收编，注意 `instance` label 差異可能引发 OutOfSync。
2. **`:core` `instance` label 与 git 不一致**（live＝`platform-kyverno`、git＝`kyverno`），但 Argo 报 Synced（未 flag label 差异）。若啟用 audit logging 查明覆写者且其仍活动，selfHeal 可能與覆写者振荡。
3. **裸鏡像 `29faeab` 分岔**仍在（未 force push、未 cherry-pick）——下包處理。
4. **RKE2 audit logging 未啟用**——如需指认 label 覆写者，须先在 control node 启用。

## 交接（下個包）

1. 若需 RBAC 修复完全 durable：處理残留观察 #1（Argo 收编 CRBinding），先解决 `instance` label 差異再收编，避免振荡。
2. 裸鏡像 `29faeab`：cherry-pick 進 work main（或確認已由他途落地）後再處理，勿 force。
3. 如需指认 `:core` 覆写者：先在 control node 启用 RKE2 audit logging，再重現观察。