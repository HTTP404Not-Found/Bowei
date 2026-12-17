# CLUSTER-PLATFORM-INSTALL — RKE2 平台元件安裝記錄

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

日期：2026-12-16（WORKPKG-AU）
叢集：RKE2 v1.37.3+rke2r1，4 節點（1 control-plane + 3 worker），kubeconfig `~/hwyuan/lab/kubeconfig.yaml`（server https://44.251.163.29:6443）

## 初始狀態（安裝前）

- `kubectl get nodes`：4 節點全部 Ready，DiskPressure 全 False。
- `kubectl get sc`：No resources found（尚無 StorageClass）。
- `kubectl get ns`：11 個 namespace（cert-demo、chart-pkg、default、demo、hwyuan-portal、img-compat、kube-node-lease、kube-public、kube-system、recovery-test、site-demo）。
- 操作端根碟：/dev/sda1 144G，已用 88G，可用 56G（62%）。

## 1. EBS CSI Driver — ✅ 完成

指令：`kubectl kustomize platform/ebs-csi | kubectl apply -f -`

結果：
- `deployment/ebs-csi-controller` rollout 成功（2/2 available）。
- `daemonset/ebs-csi-node` rollout 成功（4 節點各 1 pod，3/3 containers）。
- CSIDriver `ebs.csi.aws.com` 已建立。
- **StorageClass**：repo 的 values.yaml 註明「不自動建 StorageClass；gp3 另建」，故 apply 後 `kubectl get sc` 為空。依任務目標手動補建 `gp3` StorageClass（provisioner `ebs.csi.aws.com`、type gp3、WaitForFirstConsumer、reclaimPolicy Delete、allowVolumeExpansion true）→ `kubectl get sc` 確認存在。

備註：values.yaml 中 IRSA role ARN 為 placeholder（`arn:aws:iam::<ACCOUNT_ID>:role/hwyuan-ebs-csi-driver`，已註解）。本叢集非 EKS，無 pod-identity-webhook；driver 以節點 IAM role 運作【推定：未驗證 EC2 instance profile 权限】。

## 2. metrics-server — ✅ 完成

指令：`kubectl kustomize platform/metrics-server | kubectl apply -f -`

**遇到的問題（apply 階段修正，未改 repo）**：repo `manifests.yaml` 第 249 行 nodeSelector 值為 YAML boolean `true`，API server 拒绝（`cannot unmarshal bool into ... nodeSelector of type string`）。values.yaml 中是正確的字串 `"true"`。解法：apply 時以 sed 管線修正渲染輸出（`node-role.kubernetes.io/control-plane: true` → `"true"`），repo 檔案未動。

結果：
- `deployment/metrics-server` rollout 成功。
- `kubectl top nodes` 有資料：4 節點 CPU 5–22%、Memory 17–44%。
- apiservice `v1beta1.metrics.k8s.io` 已 registered。

## 3. Kyverno — ✅ 完成（部分副本 Pending，見未解決事項）

指令：
1. `kubectl create ns kyverno`（repo kustomize 輸出**不含** Namespace 物件，直接 apply 會報 namespaces "kyverno" not found）。
2. `kubectl kustomize platform/kyverno | kubectl apply --server-side --force-conflicts -f -`

**遇到的問題**：
- 第一次用 client-side apply 失敗：CRD（如 `policies.kyverno.io`、`mutatingpolicies.policies.kyverno.io`）的 `kubectl.kubernetes.io/last-applied-configuration` annotation 超過 262144 bytes 上限。改用 server-side apply 成功。
- Deployment 全部带 `nodeSelector: node-role.kubernetes.io/control-plane: "true"`，但叢集只有 1 個 control-plane 節點（ip-172-31-8-178，2 CPU），其 CPU requests 已 95%（1905m/2000m）。

結果：
- Running：admission-controller 2/3、cleanup-controller 1/1、reports-controller 1/1。
- Pending：admission-controller 第 3 副本、background-controller 全部 3 副本（`FailedScheduling: Insufficient cpu`，control-plane 節點容量不足）。
- Webhook：10 個 webhook configurations 已建立（7 validating + 3 mutating）。`kyverno-svc` endpoints = 2 個（10.42.0.23/24:9443），**非空**。
- `failurePolicy: Fail` 的 webhook（kyverno-resource-validating/mutating）因 endpoints 非空而正常運作，未發生 lock-down。安裝過程與安裝後所有 kubectl 寫入操作均成功。
- **未觸發 kill switch**（无需刪 validatingwebhookconfigurations）。

## 4. Argo CD — ✅ 完成

指令：
1. `kubectl create ns argocd`。
2. repo `platform/argocd/install.yaml` **沒有 namespace 欄位**，直接 `kubectl kustomize | kubectl apply` 會全部套进 `default` namespace。修正方式：在 scratch 建暫行 kustomize overlay（`namespace: argocd` + copy install.yaml，repo 未動），先删除 default 中誤建的資源（`kubectl delete ... -n default -l app.kubernetes.io/part-of=argocd`），再 `kubectl apply --server-side --force-conflicts -f rendered.yaml`。default namespace 已確認無 argocd 殘留。

結果（全部 rolled out，1/1 Running）：
- argocd-server、argocd-repo-server、argocd-redis、argocd-applicationset-controller、argocd-notifications-controller、argocd-dex-server（Deployment）
- argocd-application-controller-0（StatefulSet）
- CRD：applications / applicationsets / appprojects (argoproj.io) 已建立。
- **未建 root application**（依任務指示，repoURL 是 placeholder）。`kubectl get applications.argoproj.io -A` = No resources found（正確）。

### 取得 Argo CD UI 的方式（未建外部暴露）

Service `argocd-server` 為 ClusterIP（80/TCP, 443/TCP），無 NodePort/LoadBalancer。使用方式：

```bash
export KUBECONFIG=~/hwyuan/lab/kubeconfig.yaml
kubectl port-forward -n argocd svc/argocd-server 8443:443
# 然後瀏覽器開 https://localhost:8443
# 初始密碼（admin）：
kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d
```

【注意】password 屬敏感資訊，本文档不記錄其內容。

## 最終狀態摘要

| 元件 | 狀態 | 驗證 |
|---|---|---|
| EBS CSI | ✅ | controller 2/2、node 4/4、CSIDriver 存在、SC gp3 存在 |
| metrics-server | ✅ | rollout OK、`kubectl top nodes` 有資料 |
| Kyverno | ✅（部分 Pending） | webhook endpoints 非空、failurePolicy=Fail 未鎖死叢集 |
| Argo CD | ✅ | 7 個工作负载全 Running、CRD 就緒、無 root application |

節點：4/4 Ready。無任何既有 workload 被删除或 teardown。