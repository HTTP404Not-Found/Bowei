# WORKPKG-MG：descheduler labelSelector 修正（rebalance label）＋集群套用

日期：2026-12-16。範圍：`hwyuan-gitops/platform/descheduler/` ＋本文件。
接 WORKPKG-JF 未解第 1 點：集群 descheduler policy 尚無 `platform.hwyuan.uk/rebalance` labelSelector。

## 結論

1. **repo 侧（BE 已修，MG 驗證確認）**：`hwyuan-gitops/platform/descheduler/` 的 values.yaml＋manifests.yaml 已含 `DefaultEvictor.args.labelSelector.matchLabels: platform.hwyuan.uk/rebalance: "allowed"`（WORKPKG-BE.md 第 2 項）。MG 以獨立渲染驗證 repo 檔正確性（見下）。
2. **集群侧（MG 本次完成）**：集群 ConfigMap 原為舊 policy（無 labelSelector，JF 實測確認）。本次 `kubectl apply -k hwyuan-gitops/platform/descheduler` 套用，集群 policy 已带 labelSelector；CronJob checksum/config 隨新 policy 更新。
3. **運行驗證**：手動觸發一次 descheduler job（`kubectl create job --from=cronjob/descheduler`）→ pod `Succeeded`，無 policy 解析錯誤，`totalEvicted=0`（節點利用率低，符合預期）。驗證 job 已刪除（僅刪 MG 自建資源，未動任何既有檔案／資源）。

## 證據

### 1. repo 渲染一致性（上游 chart 0.37.0 實渲染比對）

- `helm pull descheduler/descheduler --version 0.37.0` ＋ `helm template descheduler ./descheduler -n descheduler -f values.yaml`（values 用 repo 內 `values.yaml`）。
- 渲染輸出與 repo `manifests.yaml` **除註解／空行外完全一致**（diff 為空），含 `labelSelector.matchLabels: platform.hwyuan.uk/rebalance: allowed`。
- `checksum/config: 1b39604d329764cd956ccac6adb09d441f403a4644d19bce44ce65f786b82d97` 與 chart 渲染值一致（chart 以 configmap.yaml 模板 sha256sum 計算）。

### 2. kustomize build

- `kubectl kustomize hwyuan-gitops/platform/descheduler` → **OK**（9 個資源物件；namespace.yaml 先於 manifests.yaml）。

### 3. v0.37.0 欄位支援（上游原始碼實讀）

- `pkg/framework/plugins/defaultevictor/types.go`（v0.37.0 tag，GitHub raw 實讀）：`DefaultEvictorArgs` 含 `LabelSelector *metav1.LabelSelector`（json `labelSelector,omitempty`）→ labelSelector 欄位為官方支援，非自創。

### 4. 集群套用前後

| 項目 | 套用前（JF 實測／MG 複查） | 套用後（MG 實測） |
|---|---|---|
| `cm descheduler` policy.yaml | DefaultEvictor 僅 podProtections，**無 labelSelector** | DefaultEvictor args 含 `labelSelector.matchLabels: platform.hwyuan.uk/rebalance: allowed` |
| CronJob `checksum/config` | `02c58dcd…b4fa39`（舊） | `1b39604d…6b82d97`（與 repo 一致） |
| 驗證 job | — | `mg-verify-descheduler` pod `Succeeded`，無 error |

### 5. 套用指令與輸出

```
KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl apply -k hwyuan-gitops/platform/descheduler
→ namespace/descheduler configured（補 last-applied-configuration annotation，Warning 為預期）
→ configmap/descheduler configured
→ cronjob.batch/descheduler configured
→ serviceaccount/clusterrole/clusterrolebinding unchanged
```

## 未解決事項

1. **Descheduler 實際驱逐行為未壓測**：節點利用率均低於閾值，`totalEvicted=0`，labelSelector 篩選效果（只驱逐带 `rebalance: allowed` 標籤的 Pod）僅能由 policy 語義＋原始碼類型保證，未製造高利用率場景實測驱逐对象。属 AZ／負載測試範圍。
2. **契约其餘差異未動**（同 BE 包）：Deployment 模式 vs CronJob `*/2`（1.51 DoD 要求 Deployment）、metricsProviders、`deschedulingInterval: 5m` 與 CronJob schedule 不一致、topologySpread 插件、thresholds 30/70 vs 現況 60/80——屬上游決策（AM 未解第 2/5 點），本包僅補 labelSelector。
3. **gitops repo 無 git 远端同步**：`hwyuan-gitops/` 非 git repo（無 .git），bootstrap applicationset 指向 `github.com/REPLACE_OWNER`（佔位）；集群现況以本次手動 apply 為準。若后续接真 Argo CD，需先補 repo 远端與 application。

## 環境殘留

- 無新增殘留：驗證 job `mg-verify-descheduler` 已刪除；集群 descheduler 資源维持原状（僅 policy 内容更新）；未刪除／搬移任何檔案。