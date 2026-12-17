# WORKPKG-DL：platform/ Namespace 物件補齊

- 日期：2026-12-16
- 依據：`docs/WORKPKG-BT.md`（platform/ 全目錄 kustomize QA，2026-12-16）
- 工具：client-side `kubectl kustomize`（Kustomize v5.8.1 / client v1.37.4），**未對 cluster 做任何變更**
- 範圍：`platform/{traefik,traefik-admin,traefik-security,loki,kube-prometheus-stack,external-secrets,argocd,descheduler,kyverno}/`

## 結論（方案選擇）

BT 報告給出兩個修法：(A) 逐目錄補 `kind: Namespace` 物件；(B) ApplicationSet 加 `CreateNamespace=true`。
**本工作包選 (A)，逐目錄補 namespace.yaml；不改 `bootstrap/applicationset-platform.yaml`。**

理由：
1. **與 repo 既有慣例一致**：`external-dns`、`velero`、`opencost`、`system-upgrade-controller`、`nvidia-device-plugin`、`test-app`、`usage-dashboard`、`staging` 均已自帶 namespace.yaml；`descheduler` 已於 WORKPKG-BG 補齊。選 (A) 讓全 repo 風格統一。
2. ** Application 自我完整**：每個 platform 目錄的 kustomize build 產物含 Namespace，不依賴 ApplicationSet 全域設定或手動前置步驟；新集群 bootstrap 路徑一致。
3. **方案 (B) 副作用較大**：`CreateNamespace=true` 會為所有 Application 自動建 ns，包含本不需要（用 kube-system 的 alb-controller、cluster-autoscaler、ebs-csi、kata-deploy、metrics-server、validating-admission-policies 等），且與 `bootstrap/root-app.yaml` 明示的 `CreateNamespace=false` 決策相抵。
4. **traefik 三目錄的順序問題一併解決**：traefik / traefik-admin / traefik-security 都落在 ns `traefik`，各自帶 namespace.yaml 後互不依賴同步順序（同名 Namespace 冪等，先套用者生效）。

## 變更清單

新增 8 檔（descheduler 既有，未動）：

| 目錄 | 新檔 | Namespace 名稱 | 備註 |
|---|---|---|---|
| platform/traefik/ | namespace.yaml | traefik | helm template 渲染無 ns 物件 |
| platform/traefik-admin/ | namespace.yaml | traefik | 與 traefik 目錄同名，冪等 |
| platform/traefik-security/ | namespace.yaml | traefik | 同上 |
| platform/loki/ | namespace.yaml | logging | chart 渲染無 ns 物件 |
| platform/kube-prometheus-stack/ | namespace.yaml | monitoring | chart 渲染無 ns 物件 |
| platform/external-secrets/ | namespace.yaml | external-secrets | chart 渲染無 ns 物件，集群尚無此 ns（BT ⚠️） |
| platform/argocd/ | namespace.yaml | argocd | install.yaml 無 ns 物件 |
| platform/kyverno/ | namespace.yaml | kyverno | manifests.yaml 的 `Namespaced*` 字樣為 CRD scope 欄位，非 Namespace 物件 |

修改 8 個 `kustomization.yaml`：`resources:` 最前插入 `- namespace.yaml`（Namespace 先於 workload），並加 WORKPKG-DL 註解。既有 resources 順序不變。

**未刪除、未搬移任何檔案。** `bootstrap/applicationset-platform.yaml` 未動。

## 驗証

逐目錄 `kubectl kustomize platform/<dir>`：

| 目錄 | exit | 渲染含 kind: Namespace | ns 名稱 |
|---|---|---|---|
| traefik | 0 | 1 個（列最前） | traefik |
| traefik-admin | 0 | 1 個 | traefik |
| traefik-security | 0 | 1 個 | traefik |
| loki | 0 | 1 個 | logging |
| kube-prometheus-stack | 0 | 1 個 | monitoring |
| external-secrets | 0 | 1 個 | external-secrets |
| argocd | 0 | 1 個 | argocd |
| descheduler | 0 | 1 個（既有） | descheduler |
| kyverno | 0 | 1 個 | kyverno |

**9/9 exit 0，每個渲染結果恰好 1 個 Namespace 物件，名稱與 manifest 內 `namespace:` 用法一致**（kube-prometheus-stack 另有 kube-system 引用屬控制平面抓取目標，正常，未新增 kube-system Namespace）。

## 未解決事項（承接 BT，非本包範圍）

- 集群上尚無 traefik/logging/monitoring/external-secrets 等 ns：本包只補 repo 物件，**實際建立需等 Argo sync 或手動 apply**；本工作包未對 cluster 做任何變更。
- `bootstrap/applicationset-platform.yaml` repoURL 仍為 `REPLACE_OWNER` placeholder（BT 已記錄，repo 層問題）。
- traefik-admin 依賴的 basicAuth Secret（admin-basic-auth）仍不入 Git，需執行時建立（既有設計，未動）。
- Kyverno ValidatingPolicy（policies.kyverno.io/v1alpha1）與集群版本相容性：【不確定】，需查集群實際安裝版本。
