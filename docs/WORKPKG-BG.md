# 工作包 BG：repo 對齊叢集現況（kyverno／descheduler／opencost）

- 執行日期：2026-12-16（CST）
- 執行環境：RKE2 4 節點；repo `/home/ubuntu/hwyuan/hwyuan-gitops/platform/`；helm v4.3.3（`$HOME/.local/bin`）
- 前置：WORKPKG-BF（kyverno 叢集手動修正）、WORKPKG-AZ（descheduler 手動建 ns；opencost 以 helm chart 2.5.36 實裝＋collectorDataSource 修正）
- 目的：把上述手動修正回寫 repo，避免 Argo CD 下次 sync 打回原樣
- 範圍限制：只改 `hwyuan-gitops/platform/{kyverno,descheduler,opencost}/` 與本檔；**未碰** `hwyuan-gitops/policies/`（BC 在改）；未做任何對外動作、未寫入任何金鑰
- 集群查詢指令皆加 `--request-timeout=20s`

## 結論摘要

| 項 | 結果 |
|---|---|
| kyverno | `values.yaml`：admission 3→2、background 3→1，移除 control-plane nodeSelector＋tolerations 覆寫；以 chart 3.10.0（appVersion v1.20.0，與集群執行 image 一致）重渲染 `manifests.yaml`。sync 影響見下文「逐項修改」 |
| descheduler | 新增 `namespace.yaml` 並列於 `kustomization.yaml` 最前（chart 0.37.0 渲染不含 Namespace，AZ 此前须手動先建 ns） |
| opencost | `values.yaml` 改寫為 AZ 實裝 values（chart 2.5.36／appVersion 1.121.5，`collectorDataSource` 啟用）；以 helm template 新渲染完整 `manifests.yaml`（含 workload）納入 kustomization |
| 驗證 | `kubectl kustomize` 三目錄皆 exit=0（85／6／7 objects）；yq v4.55.1 解析 9 個改動／新增檔案全部 OK；opencost 渲染與集群現況欄位一致（image digest／SA／env） |

## 逐項修改

### 1) kyverno（platform/kyverno/）

**問題**：WORKPKG-BF 於 2026-12-16 直接 patch 集群（admission scale 2、background scale 1、移除 control-plane nodeSelector＋tolerations；根因：control-plane CPU requests 96% 額滿、workers 僅 41–45%），但 repo `values.yaml` 仍是 3 副本＋nodeSelector 釘選 → Argo CD sync 會打回原樣、重現 Pending／OutOfcpu。

**改動**：
- `values.yaml`：`admissionController.replicas: 3→2`、`backgroundController.replicas: 3→1`；刪除 control-plane `nodeSelector`／`tolerations` 覆寫；保留 `failurePolicy: Fail`、`webhookController: {}`、`cleanupController.enabled: true`、`reportsController.replicas: 1` 原樣。
- `manifests.yaml`：以與原檔相同慣例重渲染（純 helm 輸出、無標頭註解）：
  ```bash
  helm template kyverno kyverno-3.10.0.tgz -n kyverno --include-crds -f values.yaml
  ```

**新舊 manifests diff 僅限**：admission replicas 3→2；background replicas 3→1；兩者的 nodeSelector 由 `node-role.kubernetes.io/control-plane: "true"` 變為 `kubernetes.io/os: linux`；兩者 tolerations 移除；background-controller PDB 移除（見下）。

**nodeSelector 語意說明**：chart 模板為 `admissionController.nodeSelector | default global.nodeSelector`；移除覆寫後回退到 chart 全域預設 `kubernetes.io/os: linux`（與 cleanup／reports 相同）。集群現況（BF 直接 patch）為 nodeSelector 完全清空——在全 linux 集群上調度等價。**下次 sync 效應**：admission／background 會各做一次滚动更新（補上 os label selector），無功能影響。

**PDB 說明**：chart 僅在 `podDisruptionBudget.enabled or replicas > 1` 時渲染 PDB。background 縮至 1 副本 → 新渲染無 background PDB；集群現存舊 background PDB（minAvailable 1）会在下次 sync 被 prune——對單副本 Deployment 而言解除了 eviction 阻塞，符合 BF 意圖，屬預期。admission PDB（minAvailable 1，replicas 2 > 1）保留渲染，與集群一致。

** inert 按鍵說明**：`failurePolicy: Fail` 與 `webhookController: {}` 在 chart 3.10.0 模板中未被消費（文件性保留；集群 webhookconfig 的 Fail 為 controller 預設行為，BF 已驗證 ns 建立／刪除不受阻）。維持原樣以最小 diff。

### 2) descheduler（platform/descheduler/）

**問題**：chart descheduler/descheduler 0.37.0 的 helm template 渲染不含 Namespace 物件；AZ 套用時须先手動 `kubectl create ns descheduler`（WORKPKG-AZ）。repo 原 `kustomization.yaml` 只有 `manifests.yaml` → Argo CD sync 會因缺 ns 而失敗。

**改動**：
- 新增 `namespace.yaml`：最小 Namespace（集群現況 ns descheduler 無自訂 labels／annotations，僅自動产生的 `kubernetes.io/metadata.name`，故不加任何欄位）。
- `kustomization.yaml`：`resources` 最前新增 `namespace.yaml`（Namespace 先於 workload 套用）。
- `manifests.yaml`、`values.yaml` 未改（排程等维持 repo 原值，非本包範圍）。

**驗證**：build 輸出順序 object 0 = Namespace descheduler，其後 SA／ClusterRole／ClusterRoleBinding／ConfigMap／CronJob。

### 3) opencost（platform/opencost/）

**問題**：repo kustomize 僅 `namespace.yaml`（ns＋SA）、**無任何 workload manifests**；AZ 以 helm chart opencost 2.5.36 實裝，且需 `opencost.exporter.collectorDataSource.enabled: true` 才跑得起來（集群尚無 Prometheus service——kube-prometheus-stack 任務 1.9 未裝——cost-model 用外部 Prometheus 資料來源會 CrashLoopBackOff：`FTL Failed to create Prometheus data source`，WORKPKG-AZ）。

**改動**：
- `values.yaml` 改寫為 AZ 實裝的實際 values（原檔為安装前【推定】骨架）：
  - `opencost.exporter.collectorDataSource.enabled: true`、`scrapeInterval: 30s`（內建 collector，取代外部 Prometheus 資料來源）
  - `opencost.prometheus.internal／external.enabled: false`（任務 1.9 就緒後再切回）
  - `opencost.cloudCost.enabled: false`（IRSA role `hwyuan-opencost` 尚未建立）
  - `serviceAccount.create: false`、`name: opencost`（SA 由 `namespace.yaml` 提供，含 IRSA placeholder 註解，chart 不另建）
  - `exporter.apiPort: 9003`、`defaultClusterId: hwyuan-main`、`ui.enabled: true`
- 新增 `manifests.yaml`（含出处標頭註解），渲染指令：
  ```bash
  helm template opencost opencost-2.5.36.tgz -n opencost -f values.yaml
  ```
  產出 5 個文件：ConfigMap `opencost-ui-nginx-config`、ClusterRole、ClusterRoleBinding、Service `opencost`、Deployment `opencost`。
- `kustomization.yaml`：`resources` 加入 `manifests.yaml`（列於 `namespace.yaml` 之後）。

**與集群現況比對（渲染 vs live）**：
- image `ghcr.io/opencost/opencost:1.121.5@sha256:29e7becb7b04b935d85031c7fb43bb3731b53899b3f05353c83c5850619ade3e` — digest 完全一致
- `serviceAccountName: opencost` — 一致
- env：`COLLECTOR_DATA_SOURCE_ENABLED=true`、`COLLECTOR_SCRAPE_INTERVAL=30s`、`CLUSTER_ID=hwyuan-main`、`CLOUD_COST_ENABLED=false`、`PROMETHEUS_SERVER_ENDPOINT=http://prometheus-server.prometheus-system.svc.cluster.local:80`（chart 預設值，collector 模式下不使用）— 全部一致

**安全**：未寫入任何靜態金鑰；`opencost.exporter.aws.access_key_id／secret_access_key` 保持空白。AWS 帳單資料走 IRSA（`namespace.yaml` SA 的 `eks.amazonaws.com/role-arn` placeholder 註解，由 pod-identity-webhook 注入）。

**helm release secret 備註**：集群以 helm 實裝（`sh.helm.release.v1.opencost.v1–v3` secret 留存）；repo 現在以 kustomize 追蹤同一组 workload manifests。這些 release secret 成為孤兒但不影響功能（Argo CD 資源清單不含它們，sync 不會觸碰）；【不確定】未來若改用 Argo CD helm source 管理时的迁移细节，留待後續工作包評估。

## 驗證總表

| 檢查 | 結果 |
|---|---|
| `kubectl kustomize platform/kyverno` | exit=0，85 objects |
| `kubectl kustomize platform/descheduler` | exit=0，6 objects（Namespace 第一） |
| `kubectl kustomize platform/opencost` | exit=0，7 objects（含 Deployment） |
| yq v4.55.1 `yq eval '.'` 解析 | 9 個改動／新增檔案全 OK（三目錄的 values／manifests／kustomization＋descheduler namespace.yaml） |
| kyverno build 內容 | admission replicas=2、background replicas=1；nodeSelector=`{kubernetes.io/os: linux}`；tolerations 無；PDB 僅 admission（minAvailable 1） |
| descheduler build 內容 | object 0 = Namespace descheduler |
| opencost build vs 集群 | image digest／SA／關鍵 env 一致（見上） |
| `hwyuan-gitops/policies/` | 未碰 |

## 未解決事項

- opencost `cloudCost`／IRSA role（`hwyuan-opencost`）尚未建立 → AWS 帳單資料暂不刷新；任務 1.45（billing-worker 對帳）依赖此，需後續工作包建立 role 後启用。
- opencost `prometheus.internal` 停用中 → 任務 1.9（kube-prometheus-stack）就緒後改回 true 并把資料來源切回外部 Prometheus。
- kyverno 下次 Argo CD sync 效應（均為預期、已在 values.yaml 註解）：admission／background 各一次滚动更新（補 `kubernetes.io/os: linux` selector，等價）；background-controller PDB 被 prune（單副本解除 eviction 阻塞）。
- descheduler 排程／阈值维持 repo 原值未動（本包僅補 Namespace）；是否需按集群規模調整属其他工作包範圍，【不確定】是否需要。
- helm release secret（opencost v1–v3）孤兒化，清理與管理方式迁移留待評估。
