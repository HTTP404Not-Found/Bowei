# WORKPKG-CU：AppProject `tenants`（任務 1.20）＋ ApplicationSet（任務 1.2）實測收尾

日期：2026-12-16
執行者：sub-agent（Hermes，工作包 CU）
依據：WORKPKG-BM.md（`~/hwyuan/docs/WORKPKG-BM.md`）、`~/hwyuan/lab/ARGO-ESO-TEST.md`
KUBECONFIG：`~/hwyuan/lab/kubeconfig.yaml`（server v1.37.3+rke2r1、Argo CD v2.13.3）

## 結論

1. **AppProject `tenants`（任務 1.20）已存在且內容完全符合 DoD**：WORKPKG-BM 已建立；本次逐欄核對 cluster 上的實際 spec，sourceRepos（僅 ECR placeholder）、destinations（僅 `https://kubernetes.default.svc` 的 `t-*`）、`clusterResourceWhitelist: []`、10 項 namespaceResourceWhitelist、role `tenant-deployer` 三條 policy 全部正確。**1.20 可結案**（ECR 實際 URL 待 Terraform 產出回填屬後續工作，非本包範圍）。
2. **ApplicationSet（任務 1.2）完成「真建」實測**：BM 只做到 server dry-run；本次建了一個 dummy ApplicationSet `cu-dummy-test`（list generator、指向不存在的 `REPLACE_OWNER` repoURL、無 automated sync），**实际 apply 成功**，applicationset-controller 即時 reconcile 並生成 child Application `cu-dummy-web`。證明 ApplicationSet CRD、controller、generator→template→Application 管線全部正常。
3. **無 repo 前提確認**：`~/hwyuan/hwyuan-gitops/` **不是 git repository**（無 `.git`、無 remote），因此 repo 內的 `bootstrap/applicationset-platform.yaml`（git directory generator）仍只能维持 dry-run 驗證——git generator 需要真實可 fetch 的 repoURL，真建只会产生 generator 错误、零个 child app，无验证价值。
4. **測試資源已清理**：dummy ApplicationSet 及其 child Application 於驗證後刪除（cluster 資源、非檔案）；`appproject` 僅剩 `default`＋`tenants`，`applications`／`applicationsets` 皆為空，與 BM 收尾狀態一致。repo 檔案零異動。

## 證據

### 1. AppProject `tenants` 現況核對

```
$ kubectl get appproject -n argocd
NAME      AGE
default   100m
tenants   20m        ← BM 建立，本次確認仍在

$ kubectl get appproject tenants -n argocd -o jsonpath=...
sourceRepos: ["https://REPLACE_ACCOUNT.dkr.ecr.REPLACE_REGION.amazonaws.com/charts/*",
              "https://REPLACE_ACCOUNT.dkr.ecr.REPLACE_REGION.amazonaws.com/generic-app"]
destinations: [{"namespace":"t-*","server":"https://kubernetes.default.svc"}]
clusterResourceWhitelist: []
namespaceResourceWhitelist: ConfigMap/PVC/Service/ServiceAccount/Deployment/StatefulSet/Job/CronJob/NetworkPolicy/HPA（10 項）
role tenant-deployer: get/create/sync, tenants/*（3 條 policy）
```

與 `bootstrap/appproject-tenants.yaml` 及 DoD 1.20 逐項一致（含 cluster-scoped 禁止、最小權限 role）。

### 2. ApplicationSet 真建實測（dummy）

測試用 manifest（未入 repo；放 scratch，內容收錄於本報告附錄以便重現）：list generator 1 個 element、`repoURL: https://github.com/REPLACE_OWNER/hwyuan-gitops.git`（placeholder）、**無** `syncPolicy.automated`。

| 步驟 | 結果 |
|------|------|
| `kubectl apply --dry-run=server` | ✅ `created (server dry run)` |
| `kubectl apply`（真建） | ✅ `applicationset.argoproj.io/cu-dummy-test created` |
| controller reconcile | ✅ 日誌：`generated 1 applications`、`created Application app=argocd/cu-dummy-web applicationset=argocd/cu-dummy-test`、`end reconcile` |
| ApplicationSet status | ✅ `ParametersGenerated=True`（"Successfully generated parameters for all Applications"）、`ResourcesUpToDate=True`、`ErrorOccurred=False` |
| child Application | ✅ `cu-dummy-web` 建立；sync=`Unknown`、health=`Healthy`、condition `ComparisonError: Failed to load target state: ... authentication required`（**預期結果**：repoURL 不存在，repo-server 抓不到 source；正符合「不要指望 sync」） |
| 清理 | ✅ `kubectl delete applicationset cu-dummy-test` → child app 經 ownerReference 級聯刪除；`applicationsets`／`applications` 皆回到無資源 |

### 3. 無 repo 前提

```
$ cd ~/hwyuan/hwyuan-gitops && git remote -v
fatal: not a git repository (or any of the parent directories): .git
```

→ `bootstrap/applicationset-platform.yaml`（git directory generator `platform/*`）維持 BM 的結論：schema 合法（server dry-run 通過）、不真建。待 repo 真正 push 到 remote（Gitea／GitHub）後才可全鏈路驗證。

### 4. 收尾狀態

```
$ kubectl get appproject -n argocd        → default, tenants
$ kubectl get applicationsets -n argocd   → No resources found
$ kubectl get applications -A             → No resources found
$ kubectl get pods -n argocd | grep applicationset → argocd-applicationset-controller-... 1/1 Running
```

## 未解決事項

1. **repo 尚未建立／推送**：`hwyuan-gitops` 無 `.git`。任務 1.1（root app）與 1.2 的完整驗證（git generator 真跑、child apps 實際 sync）都卡在「repo 不存在」。建议下一步：把 `hwyuan-gitops/` 初始化為 git repo 並 push 到 code.hwyuan.uk（Gitea）或 GitHub，回填 `REPLACE_OWNER` 後再驗。
2. **`bootstrap/applicationset-platform.yaml` 的 automated sync 風險**：該 manifest 带 `prune: true`＋`selfHeal: true`，真建後 child apps 會自動 sync 到 `platform/*` 所有目錄。若屆時只想驗證生成、不想動到實際部署，apply 前应先拿掉 syncPolicy 或改用 dry-run。【不確定】root app（任務 1.1）最終要不要沿用同一份 manifest。
3. **ECR placeholder 未回填**：AppProject sourceRepos 的 `REPLACE_ACCOUNT`／`REPLACE_REGION` 待 Terraform 產出實際 ECR URL 後替換（屬 1.20 後續，不影響本包結案）。
4. **git directory generator 的失敗行為未實測**：因無 repo，「ApplicationSet 挂著坏 repoURL 時 controller 的錯誤處理／重試行為」只有間接證據（list generator 路徑已驗通），【不確定】git generator 失敗時 ApplicationSet 的 status condition 長相。

## 附錄：dummy ApplicationSet manifest（重現用）

```yaml
apiVersion: argoproj.io/v1alpha1
kind: ApplicationSet
metadata:
  name: cu-dummy-test
  namespace: argocd
  annotations:
    hwyuan.uk/task: "1.2"
    hwyuan.uk/workpkg: "CU"
spec:
  goTemplate: true
  generators:
    - list:
        elements:
          - name: cu-dummy-web
            path: apps/cu-dummy
  template:
    metadata:
      name: '{{.name}}'
      annotations:
        hwyuan.uk/task: "1.2"
        hwyuan.uk/workpkg: "CU"
    spec:
      project: default
      source:
        repoURL: https://github.com/REPLACE_OWNER/hwyuan-gitops.git
        targetRevision: main
        path: '{{.path}}'
      destination:
        server: https://kubernetes.default.svc
        namespace: default
      # 故意不加 syncPolicy.automated：只驗證建立與生成，不執行 sync
```
