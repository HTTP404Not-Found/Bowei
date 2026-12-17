# ARGO-ESO-TEST：ESO／AppProject／ApplicationSet 安裝與驗證記錄（WORKPKG-BM）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

日期：2026-12-16
環境：rke2 v1.37.3、4 節點 Ready；Argo CD v2.13.3（ns argocd，7 pods Running）；KUBECONFIG=~/hwyuan/lab/kubeconfig.yaml
主文件：`docs/WORKPKG-BM.md`

## 1. External Secrets Operator 安裝

### 1.1 前置檢查

```
$ kubectl get crd | grep -iE "external-secrets|secretstore"   # 空（尚未安裝）
$ kubectl get ns external-secrets                              # NotFound
$ kubectl kustomize platform/external-secrets > eso-rendered.yaml
  kinds: CRD×25、ServiceAccount×3、Role×1、ClusterRole×5、RoleBinding×1、
         ClusterRoleBinding×2、Secret×1、Service×1、Deployment×3、
         ValidatingWebhookConfiguration×2（共 43 物件；Namespace 物件：0 → 需先建 ns）
  image: ghcr.io/external-secrets/external-secrets:v2.15.0（×3 Deployment）
  nodeSelector: 無；resources requests/limits: 無（chart 預設）
```

### 1.2 image tag 查證（ghcr registry API，唯讀）

```
$ curl ghcr.io/v2/external-secrets/external-secrets/manifests/v2.15.0  → HTTP 200（OCI index 真實存在）
$ 對照 bogus tag（v99.99.99-bogus / nonexistent-tag-xyz）              → HTTP 404
```
結論：`v2.15.0` tag 有效，非渲染 bug（chart 版號與 app 版號同版）。

### 1.3 安裝

```
$ kubectl create ns external-secrets                        → namespace/external-secrets created
$ kubectl kustomize platform/external-secrets | kubectl apply --server-side --force-conflicts -f -
  （25 CRD 全數 serverside-applied；採 server-side apply 係沿 WORKPKG-AU kyverno CRD
    annotation >256KB 教訓，2MB manifest client-side apply 不可行；一次成功，無重試）
```

### 1.4 驗證輸出

```
$ kubectl rollout status deploy/external-secrets -n external-secrets            → successfully rolled out
$ kubectl rollout status deploy/external-secrets-webhook -n external-secrets    → successfully rolled out
$ kubectl rollout status deploy/external-secrets-cert-controller -n external-secrets → successfully rolled out

$ kubectl get pods -n external-secrets -o wide
external-secrets-68c5b95f44-lkfpq              1/1  Running  0  71s  10.42.3.195  ip-172-31-30-184
external-secrets-cert-controller-5c986cfd69-4nnks  1/1  Running  0  71s  10.42.3.196  ip-172-31-30-184
external-secrets-webhook-74f5789fdc-8ddq9       1/1  Running  0  71s  10.42.1.202  ip-172-31-0-41

$ kubectl get crd -o name | grep external-secrets.io | wc -l   → 25
  關鍵 CRD：clustersecretstores.external-secrets.io (v1)、externalsecrets.external-secrets.io (v1)、
  secretstores.external-secrets.io (v1)、ecrauthorizationtokens.generators.external-secrets.io (v1alpha1)、
  clusterexternalsecrets、pushsecrets、passwords、uuids、webhooks…（generator 系列齊全）

$ kubectl get endpoints external-secrets-webhook -n external-secrets
  ENDPOINTS: 10.42.1.202:10250（非空 → validating webhook 可服務；failurePolicy=Fail 不造成風險）

$ kubectl logs deploy/external-secrets -n external-secrets --tail=5
  {"level":"info",...,"msg":"Starting Controller","controller":"clustersecretstore",...}
  {"level":"info",...,"msg":"Starting workers","controller":"clusterpushsecret",...}
  （各 reconciler 正常啟動，無 error）
```

### 1.5 任務 1.8 DoD 無法完成部分（記錄）

- `irsa-eso`：本叢集非 EKS、無 IRSA（WORKPKG-E 1.2a）；ESO manifest 無 IRSA annotation。【不確定：節點 IAM role 是否具備 Secrets Manager 權限，未實測】
- ClusterSecretStore→Secrets Manager、ECRAuthorizationToken 輪替、Argo CD 讀 `charts/generic-app`：需真實 AWS 資源與憑證（對外動作＋金鑰），本包不做。CRD 已就緒，回填後可直接建物件驗證。

## 2. AppProject `tenants`（任務 1.20）

```
$ kubectl apply -f bootstrap/appproject-tenants.yaml        → appproject.argoproj.io/tenants created
$ kubectl get appproject -n argocd
  NAME      AGE
  default   ...
  tenants   ...
$ kubectl get appproject tenants -n argocd -o jsonpath=...
  sourceRepos = [ECR charts/* placeholder, ECR generic-app placeholder]
  destinations[0].namespace = t-*
  clusterResourceWhitelist = []
  namespaceResourceWhitelist = 10 項（ConfigMap/PVC/Service/SA/Deployment/StatefulSet/Job/CronJob/NetworkPolicy/HPA）
$ kubectl apply --dry-run=server -f bootstrap/appproject-tenants.yaml
  → unchanged（idempotent）
```

DoD 1.20 四項結構全數符合；sourceRepos 為 `REPLACE_ACCOUNT`/`REPLACE_REGION` placeholder，待 Terraform 回填。

## 3. ApplicationSet（任務 1.2）

```
$ kubectl get crd applicationsets.argoproj.io
  applicationsets.argoproj.io  Namespaced  v1alpha1(storage)  created=2026-12-16T05:17:27Z
$ kubectl get pods -n argocd | grep applicationset
  argocd-applicationset-controller-786b886c7-ql9bp  Running

$ kubectl apply --dry-run=server -f bootstrap/applicationset-platform.yaml
  → applicationset.argoproj.io/platform created (server dry run)   # schema 合法，未持久化

$ kubectl get applicationsets.argoproj.io -n argocd   → No resources found（預期：未建真 app）
$ kubectl get applications.argoproj.io -A             → No resources found（預期：無 root app）
```

未真正 apply 的原因：generator `repoURL: https://github.com/REPLACE_OWNER/hwyuan-gitops.git` 為 placeholder（GitHub repo 不存在），真建會產生指向不存在 source 的 ApplicationSet 與失敗的 generation——依任務指示跳過。root-app.yaml 亦未 apply（同理由）。

## 4. 副作用確認

- 未刪除/搬移任何檔案（repo 零改動；僅新增兩份文件：docs/WORKPKG-BM.md、本檔）。
- 未建立任何指向 placeholder URL 的 Application/ApplicationSet。
- 未寫入任何金鑰、ARN、密碼。
- 未觸碰其他平台元件（argocd/kyverno/ebs-csi 等僅讀取狀態）。
- Kyverno 既有 4 條 legacy ClusterPolicy 處於 not enforced 狀態，對 ESO 安裝無阻擋（安裝過程無 admission 拒絕）。

## 5. 重跑指令

見 `docs/WORKPKG-BM.md` 末尾「驗證指令摘要」。
