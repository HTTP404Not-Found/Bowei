# WORKPKG-BM：ESO（任務 1.8）＋ AppProject `tenants`（任務 1.20）＋ ApplicationSet（任務 1.2）叢集驗證

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

日期：2026-12-16
執行者：sub-agent（Hermes）
依據：WORKPKG-E（repo 層 manifests）、WORKPKG-AU（Argo CD v2.13.3 已裝、7 pods Running、未建 root app）
詳細測試記錄：`~/hwyuan/lab/ARGO-ESO-TEST.md`

## 結論

1. **External Secrets Operator 已安裝並 Running**：`platform/external-secrets/`（chart 2.15.0、image `ghcr.io/external-secrets/external-secrets:v2.15.0`）套入新 namespace `external-secrets`；3 個 Deployment（controller / webhook / cert-controller）全部 1/1 Running，**25 個 CRD** 建立（含 `clustersecretstores`、`externalsecrets`、`ecrauthorizationtokens.generators` 等），controller 日誌正常啟動各 reconciler。
2. **AppProject `tenants` 已建立並驗證**：`bootstrap/appproject-tenants.yaml` apply 成功；`kubectl get appproject -n argocd` 可見 `default`＋`tenants`；內容符合 DoD 結構（sourceRepos 僅 ECR placeholder、destinations 僅 `t-*`、`clusterResourceWhitelist: []`、namespaceResourceWhitelist 10 項、role `tenant-deployer` 最小權限）。
3. **ApplicationSet（任務 1.2）僅做可 apply 性驗證，未建立真 app**：`applicationsets.argoproj.io` CRD 已隨 Argo CD v2.13.3 存在；`bootstrap/applicationset-platform.yaml` 通過 **server dry-run**（`created (server dry run)`）。叢集目前 `applicationsets` 與 `applications` 皆為空（符合指示：repoURL 是 `REPLACE_OWNER` placeholder，不建指向不存在 URL 的資源）。
4. **未建 root app**（任務 1.1）：同一 placeholder 理由，未動。

## 逐項明細

### 1. ESO 安裝（任務 1.8 的 cluster 部分）

| 步驟 | 結果 |
|------|------|
| `kubectl create ns external-secrets` | ✅（repo kustomize 輸出**無 Namespace 物件**，同 kyverno/argocd 已知 repo 品質問題，先行建 ns） |
| `kubectl kustomize platform/external-secrets \| kubectl apply --server-side --force-conflicts` | ✅ 43 個物件（25 CRD＋3 SA＋6 RBAC＋2 webhook＋3 Deployment＋1 Secret＋1 Service＋1 RoleBinding 等）全部 serverside-applied |
| `kubectl rollout status`（3 個 Deployment） | ✅ 全部 successfully rolled out |
| Pod 狀態 | ✅ `external-secrets` / `external-secrets-webhook` / `external-secrets-cert-controller` 各 1/1 Running（排程於工作節點 ip-172-31-30-184 ×2、ip-172-31-0-41 ×1；manifest 無 nodeSelector、無 resources requests，未縮 resources 即排入） |
| CRD | ✅ 25 個 `*.external-secrets.io` CRD；關鍵 `clustersecretstores`（v1）、`externalsecrets`（v1）、`secretstores`（v1）、`ecrauthorizationtokens.generators`（v1alpha1） |
| webhook 健康 | ✅ `external-secrets-webhook` endpoints 非空（10.42.1.202:10250）；3 個 validating webhook failurePolicy=Fail，但僅作用于 SecretStore/ExternalSecret 資源，不影響其他工作負載 |
| image tag 查證 | ✅ `v2.15.0` 在 ghcr.io 真實存在（manifest 回 200；對照 bogus tag 回 404，確認查證方法有效） |
| controller 日誌 | ✅ info 級，各 controller（clusterexternalsecret、clusterpushsecret、clustersecretstore…）Starting workers，無錯誤 |

### 2. AppProject `tenants`（任務 1.20）

- `kubectl apply -f bootstrap/appproject-tenants.yaml` → `appproject.argoproj.io/tenants created`。
- `kubectl get appproject -n argocd` → `default`、`tenants` 皆在。
- 內容核對（DoD 1.20）：
  - sourceRepos：僅 `https://REPLACE_ACCOUNT.dkr.ecr.REPLACE_REGION.amazonaws.com/charts/*` 與 `.../generic-app`（**placeholder，待 Terraform 產出回填**）。
  - destinations：僅 `https://kubernetes.default.svc` namespace `t-*`。
  - `clusterResourceWhitelist: []`（cluster-scoped 禁止）✅。
  - namespaceResourceWhitelist：ConfigMap/PVC/Service/SA/Deployment/StatefulSet/Job/CronJob/NetworkPolicy/HPA 共 10 項 ✅。
  - role `tenant-deployer`：get/create/sync `tenants/*`，group `hwyuan-tenants`。
- 重 apply dry-run 顯示 `unchanged`（idempotent）。

### 3. ApplicationSet（任務 1.2）

- CRD `applicationsets.argoproj.io` 已存在（2026-12-16T05:17:27Z，隨 Argo CD install.yaml 建立）；`argocd-applicationset-controller` pod Running。
- `bootstrap/applicationset-platform.yaml`（git directory generator `platform/*`、goTemplate、automated sync）→ `kubectl apply --dry-run=server` 通過，schema 合法。
- **未真正 apply**：generator 的 `repoURL: https://github.com/REPLACE_OWNER/hwyuan-gitops.git` 不存在，真建後 git generator 會失敗、且會產生指向不存在 source 的 child Applications——依指示跳過。
- 驗證後確認：`kubectl get applicationsets.argoproj.io -n argocd` 無資源、`kubectl get applications.argoproj.io -A` 無資源。

## 任務 1.8 DoD 對照（能做／不能做）

| DoD 項目 | 狀態 | 說明 |
|----------|------|------|
| ESO operator 安裝、CRD 存在 | ✅ 完成 | 本工作包已驗 |
| 使用 `irsa-eso` | ❌ 不可能（Lab） | 本叢集非 EKS、無 IRSA（WORKPKG-E 1.2a 註記被 IAM 擋死）；ESO manifest 亦無 IRSA annotation。【不確定：節點 IAM role 是否有 Secrets Manager 权限，未實測】 |
| ClusterSecretStore 連 Secrets Manager | ❌ 未做 | 需真實 AWS role ARN 與 store 政策（WORKPKG-E 已註明待 IRSA role ARN 定案）；且涉及對外資源，超出本包範圍 |
| `ECRAuthorizationToken` generator 輪替 ECR 憑證 | ❌ 未做 | CRD 已存在；需真實 ECR repo＋Argo CD repo credentials 才能驗證，屬對外動作＋金鑰範疇，不做 |
| Argo CD 可讀 `charts/generic-app` | ❌ 未做 | 依賴上一項＋root app（placeholder repoURL） |

## 遇到的問題與處置

| # | 問題 | 處置 | 結果 |
|---|------|------|------|
| 1 | ESO kustomize 輸出無 Namespace 物件（同 kyverno/argocd 的 repo 品質問題） | 先 `kubectl create ns external-secrets` | ✅ |
| 2 | manifests 2MB、含 25 CRD，client-side apply 有 last-applied annotation 過大風險（kyverno 教訓） | 直接 `--server-side --force-conflicts` | ✅ 一次成功，未觸發 3 次失敗停手規則 |
| 3 | image tag `v2.15.0` 與 chart 版號相同，疑似渲染 bug | ghcr registry API 查證（bogus tag 對照 404） | ✅ tag 真實存在，非 bug |
| 4 | `argocd-application-controller` 是 StatefulSet 非 Deployment | 改查 sts 取得版本 v2.13.3 | ✅ |

## 未解決事項（移交）

1. **Placeholder 回填後才能完成 1.2／1.20 全 DoD**：`REPLACE_OWNER`（git repoURL）、`REPLACE_ACCOUNT`／`REPLACE_REGION`（ECR）。回填後：建 root app → ApplicationSet 自動生成 `platform-*` Applications → AppProject `tenants` 收斂租戶 app。
2. **1.8 的 Secrets Manager／ECR generator 驗證**需真實 AWS 資源與 irsa-eso（或節點 IAM role）定案，本 Lab 無法完成。
3. **repo 品質問題彙整**（建議 upstream 修正，本包未改 repo）：ESO／kyverno kustomize 輸出缺 Namespace 物件；argocd install.yaml 缺 namespace 欄位；gitops 流程應一律 server-side apply。
4. Kyverno 4 條 legacy policy 顯示 `not enforced`（READY False，待 migration 至 policies.kyverno.io）——與本包無關但記錄於此：ESO 資源不受既有 tenant 政策約束。
5. `plan/docs/tasks.md` 的 1.8／1.20／1.2 checkbox **未勾選**（DoD 未全數達成，且改 tasks.md 超出本包範圍）。

## 驗證指令摘要（可重跑）

```bash
export KUBECONFIG=~/hwyuan/lab/kubeconfig.yaml
kubectl get pods -n external-secrets                       # 3 pods 1/1 Running
kubectl get crd | grep -c external-secrets.io              # 25
kubectl get appproject -n argocd                           # default, tenants
kubectl get appproject tenants -n argocd -o yaml           # DoD 1.20 內容
kubectl apply --dry-run=server -f ~/hwyuan/hwyuan-gitops/bootstrap/applicationset-platform.yaml
kubectl get applicationsets.argoproj.io -A                 # 空（預期，未建真 app）
kubectl get applications.argoproj.io -A                    # 空（預期，無 root app）
```
