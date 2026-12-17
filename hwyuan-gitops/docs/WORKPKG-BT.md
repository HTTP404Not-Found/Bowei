# WORKPKG-BT：platform/ 全目錄 kustomize 全量 QA

- 日期：2026-12-16
- 方法：client-side `kubectl kustomize`（Kustomize v5.8.1 / client v1.37.4），**未對 cluster 做任何變更**（無 apply、無 server-side dry-run）
- 範圍：`platform/` 全部 24 個目錄
- KUBECONFIG：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`（僅用於唯讀 `kubectl get ns` 比對）

## 結論

1. **24/24 目錄 `kubectl kustomize` 全部通過（exit 0）**，無 YAML 語法錯誤、無缺檔、無不支援欄位。
2. 主要風險不在 kustomize 渲染，而在 **Namespace 宣告缺失 + Argo 不自動建 ns**：
   - `bootstrap/applicationset-platform.yaml` 的 syncPolicy 只有 `automated: prune/selfHeal`，**無 `syncOptions`**（預設 CreateNamespace=false）；`bootstrap/root-app.yaml` 明確 `CreateNamespace=false`。
   - 因此「manifest 內 referencing 的 namespace 不存在、目錄內又沒有 `kind: Namespace` 物件」的目錄，第一次 Argo sync 會失敗。
3. Cluster 現況（唯讀比對）：已存在 `argocd`、`descheduler`、`kyverno`、`opencost`、`system-upgrade`；**尚無** `traefik`、`logging`、`monitoring`、`external-secrets`、`external-dns`、`velero`、`usage-dashboard`、`nvidia-device-plugin`、`test-app`。
   → 高風險組合：`traefik`、`traefik-admin`、`traefik-security`、`loki`、`kube-prometheus-stack`、`external-secrets`（目錄內無 Namespace 物件，cluster 上也無對應 ns）。

## 全目錄檢查結果表

| 目錄 | kustomize exit | Namespace 物件 | manifest 使用之 ns | cluster 現況 | 問題 | 建議 |
|---|---|---|---|---|---|---|
| alb-controller | 0 | 無 | kube-system | 存在 | 無（kube-system 既有） | `values.yaml` 的 `clusterName: REPLACE_CLUSTER_NAME` 為 placeholder，apply 前需填實值【不確定是否已由别處注入】 |
| argocd | 0 | **無** | argocd | 存在（手動建） | install.yaml 無 `kind: Namespace`；Argo 不建 ns，靠既有 ns | 建議在 install.yaml 前補 Namespace 物件或在 ApplicationSet 加 `CreateNamespace=true` |
| cluster-autoscaler | 0 | 無 | kube-system | 存在 | 無 | — |
| descheduler | 0 | **無** | descheduler | 存在（手動建） | 目錄無 Namespace 物件 | 同上：補 ns 物件或依賴文件化為前置步驟 |
| ebs-csi | 0 | 無 | kube-system | 存在 | 無 | IRSA role ARN 待填（values 註記） |
| external-dns | 0 | **有** | external-dns | 尚無 | ns 由目錄自建，OK | `domainFilters: <TENANT_DOMAIN>` placeholder 待填 |
| external-secrets | 0 | **無** | external-secrets | **尚無** | ⚠️ 目錄無 ns 物件、cluster 無 ns → sync 會失敗 | 補 `namespace.yaml` 或 ApplicationSet 加 `CreateNamespace=true` |
| kata-deploy | 0 | 無 | kube-system | 存在 | 無 | — |
| kube-prometheus-stack | 0 | **無** | monitoring（另引用 kube-system 控制平面 Service 作抓取目標，屬正常） | **尚無 monitoring** | ⚠️ 同上 | 補 Namespace 物件 |
| kyverno | 0 | **無** | kyverno | 存在（手動建） | 目錄無 Namespace 物件 | 補 ns 物件或文件化前置 |
| kyverno-policies | 0 | 不適用 | （ClusterPolicy/ValidatingPolicy，cluster-scoped） | — | 無 | `policies.kyverno.io/v1alpha1`（ValidatingPolicy）為 Kyverno 新 API，需集群 Kyverno 版本支援【不確定版本】 |
| loki | 0 | **無** | logging | **尚無 logging** | ⚠️ 同上 | 補 Namespace 物件 |
| metrics-server | 0 | 無 | kube-system | 存在 | 無 | — |
| nvidia-device-plugin | 0 | **有** | nvidia-device-plugin | 尚無 | ns 自建，OK | — |
| opencost | 0 | **有** | opencost | 存在 | 無 | — |
| runtimeclasses | 0 | 不適用 | （cluster-scoped RuntimeClass） | — | 無 | — |
| system-upgrade-controller | 0 | **有** | system-upgrade | 存在 | 無 | — |
| test-app | 0 | **有**（kustomization 亦宣告 `namespace: test-app`） | test-app | 尚無 | ns 自建，OK | — |
| traefik | 0 | **無** | traefik | **尚無 traefik** | ⚠️ 同上 | 補 Namespace 物件 |
| traefik-admin | 0 | **無** | traefik | **尚無 traefik** | ⚠️ 依賴 traefik 目錄先建 ns | 補 ns 物件，或確保 Application 同步順序（Argo 無順序保證【不確定】） |
| traefik-security | 0 | **無** | traefik | **尚無 traefik** | ⚠️ 同上 | 同上 |
| usage-dashboard | 0 | **有** | usage-dashboard | 尚無 | ns 自建，OK | — |
| validating-admission-policies | 0 | 無 | kube-system | 存在 | 無 | — |
| velero | 0 | **有** | velero | 尚無 | ns 自建，OK | — |

## 其他觀察（非阻断，僅記錄）

- **API 版本盘点**（全 render 掃描）：`elbv2.k8s.aws/v1beta1`（TargetGroupBinding，正常）、`traefik.io/v1alpha1`（Traefik CRD 本就用 v1alpha1，正常）、`policies.kyverno.io/v1alpha1`（1 個 ValidatingPolicy，見上表）。無已弃用/removed API。
- **image tag**：全部目錄無 `:latest` tag。
- `values.yaml` 均為渲染參數記錄（helm template 結果入 repo），kustomize 不消費它们，屬文件性質，無渲染影響。
- `bootstrap/applicationset-platform.yaml` repoURL 為 `REPLACE_OWNER` placeholder（repo 層面問題，非 platform/ 目錄問題，順帶記錄）。

## 未解決事項

- traefik/logging/monitoring/external-secrets 四組 ns 缺失的修補方式（補目錄 ns 物件 vs 改 ApplicationSet syncOptions）涉及 repo 變更，本工作包授權範圍只寫文件，未動 repo。
- Kyverno ValidatingPolicy（v1alpha1）與集群 Kyverno 版本相容性：【不確定】，需查集群實際安裝版本。
- alb-controller `clusterName`、external-dns `domainFilters` 等 placeholder 的最終填入來源：【不確定】。
