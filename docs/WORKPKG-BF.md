# 工作包 BF：修復 Kyverno 不穩定（Pending／OutOfcpu 副本）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

- 執行日期：2026-12-16（CST）
- 執行環境：RKE2 4 節點（`v1.37.3+rke2r1`），control-plane 1 台（ip-172-31-8-178）、worker 3 台，皆 t3.large（2vCPU／8GB）
- 前置：WORKPKG-AU／AZ 回報 Kyverno admission-controller 1/3、background-controller 0/3，副本 Pending／OutOfcpu
- 範圍限制：只改叢集 `kyverno` namespace 的 Deployment（replicas／nodeSelector／tolerations），**不改** repo 原始檔；未碰 argocd、metrics-server、ebs-csi、opencost、descheduler
- 所有指令加 `--request-timeout=20s`

## 結論摘要

| 項 | 結果 |
|---|---|
| 根因 | `hwyuan-gitops/platform/kyverno/values.yaml` 把 admission／background controller 各設 **3 副本＋nodeSelector 綁 control-plane**；control 節點 CPU requests 已 **96%（1930m/2000m）**，worker 節點只有 41–45%，多餘副本無處可排 → Pending／OutOfcpu |
| 修復 | ① admission-controller 缩至 **2 副本**、background-controller 缩至 **1 副本**（background controller 有 leader election，lab 環境 1 個足夠）② 移除兩個 Deployment 的 control-plane **nodeSelector＋tolerations**，讓 pod 排到 worker |
| 驗證 | **全數通過**：所有 kyverno pod Running（2 admission 分佈在 2 台不同 worker＋1 background）；`kyverno-svc`／`kyverno-svc-metrics` endpoints 各 **2 個 IP 非空**；`kubectl create ns test-kyverno-bf` → delete **成功**（failurePolicy=Fail 的 webhook 未卡寫入）；另清除 14 個殘留 Failed／孤立 pod |
| Argo CD 查證（只查不動） | CRD **存在**（`applications.argoproj.io`、`applicationsets`、`appprojects`）；但 **Application 資源 0 筆**（全 namespace）。原因：`lab/argocd-bootstrap.sh` 尚未執行，`bootstrap/root-app.yaml`／`applicationset-platform.yaml` 未套用——不是 CRD 名稱不同，是 bootstrap 第 6 步沒跑 |

## 診斷過程

1. `kubectl get pods -n kyverno -o wide`：admission 2 Running／2 Init:ContainerStatusUnknown／1 Pending／1 OutOfcpu；background 0 Running／4 Pending／4 ContainerStatusUnknown。
2. `kubectl describe pod`（Pending 者）：`0/4 nodes are available: 1 Insufficient cpu, 3 node(s) didn't match Pod's node affinity/selector` → 節點選擇器綁死 control-plane，唯一符合的節點 CPU 不足。
3. Deployment spec：兩個 controller 皆有 `nodeSelector: node-role.kubernetes.io/control-plane=true`＋對應 toleration，requests 各 100m CPU。
4. `kubectl describe node`：control-plane CPU requests **1930m（96%）**；worker 905m（45%）／835m（41%）／890m（44%）→ 節點選擇器是瓶頸，worker 有充足餘裕。
5. 另發現 4 個無 ownerReference 的孤立 Failed pod（`kyverno-admission-controller-metrics`、`kyverno-cleanup-controller-{liveness,metrics,readiness}`、`kyverno-reports-controller-metrics`）與一批旧 ReplicaSet 的 Failed pod。

## 實作（最小侵入組合）

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml

# 1) 缩副本
kubectl -n kyverno scale deploy kyverno-admission-controller --replicas=2
kubectl -n kyverno scale deploy kyverno-background-controller --replicas=1

# 2) 移除 control-plane 綁定（nodeSelector＋tolerations），讓 pod 可排到 worker
kubectl -n kyverno patch deploy kyverno-admission-controller --type=json \
  -p='[{"op":"remove","path":"/spec/template/spec/nodeSelector"},{"op":"remove","path":"/spec/template/spec/tolerations"}]'
kubectl -n kyverno patch deploy kyverno-background-controller --type=json \
  -p='[{"op":"remove","path":"/spec/template/spec/nodeSelector"},{"op":"remove","path":"/spec/template/spec/tolerations"}]'

# 3) 清殘留（舊 ReplicaSet 的 Failed pod 随 rollout 自然淘汰，孤立的直接刪）
kubectl -n kyverno delete pods --field-selector=status.phase=Failed
```

未調 resource requests（原本就只要 100m／128Mi，瓶頸在節點選擇器而非單 pod 大小）；未改副本數以外的任何欄位。

## 驗證結果

```text
NAME                                             READY   STATUS    NODE
kyverno-admission-controller-5f6b54458b-n67ch    1/1     Running   ip-172-31-30-184
kyverno-admission-controller-5f6b54458b-sz86v    1/1     Running   ip-172-31-38-199
kyverno-background-controller-765d8ff48c-7bmwd   1/1     Running   ip-172-31-30-184
kyverno-cleanup-controller-c9cc448b4-9l84v       1/1     Running   ip-172-31-30-184
kyverno-reports-controller-758c89b484-spkbl      1/1     Running   ip-172-31-38-199
```

- Deployment：admission 2/2、background 1/1、cleanup 1/1、reports 1/1，全部 READY＝DESIRED。
- `kubectl get endpoints kyverno-svc -n kyverno` → `10.42.3.185 10.42.4.202`（**非空**）；`kyverno-svc-metrics` 同。
- 寫入測試：`kubectl create ns test-kyverno-bf` → created；`kubectl delete ns test-kyverno-bf` → deleted。failurePolicy=Fail 的 webhook 正常服務、未 lock-down。
- `rollout status` 兩個 Deployment 皆 `successfully rolled out`。
- 未觸發救護流程（無須刪 webhook configuration）。

## Argo CD 查證（步骤 4，只查不動）

| 檢查 | 結果 |
|---|---|
| `kubectl get crd \| grep argoproj` | `applications.argoproj.io`、`applicationsets.argoproj.io`、`appprojects.argoproj.io` 皆存在（Namespaced，v1alpha1） |
| `kubectl get applications.argoproj.io -A` | **No resources found**（0 筆） |
| argocd namespace pods | application-controller／applicationset-controller／server／repo-server／redis／dex／notifications 全 Running |
| 解釋 | CRD 已建（Argo CD 本體已裝），但 repo `bootstrap/root-app.yaml`（root Application）與 `applicationset-platform.yaml` **尚未套用**——`lab/ARGOCD-BOOTSTRAP.md` 明載 `argocd-bootstrap.sh` 尚未執行。BA 查無 Applications 屬預期，非 CRD 問題 |

⚠️ 副作用提醒：Kyverno 與 Argo CD 皆為手動套裝（非 GitOps 管理），因此本工作包的 patch **不會**被 Argo CD 自動回滾；但若日後执行 `argocd-bootstrap.sh` 套用 root-app，Kyverno 若納入 GitOps 範圍，`values.yaml` 的 3 副本＋control-plane nodeSelector 會把問題帶回來（見下）。

## 未解決事項／建議（不在本工作包範圍）

1. **repo 原始檔未改**（依範圍限制）：`hwyuan-gitops/platform/kyverno/values.yaml` 仍寫 `replicas: 3`＋control-plane nodeSelector。若未來要把 Kyverno 納入 GitOps，需同步改 values（建議 admission 2／background 1、移除 nodeSelector，或改用 worker 可排的 topology SpreadConstraints）。
2. Argo CD bootstrap（root-app／ApplicationSet）尚未執行，屬 BA／後續工作包。
3. `kyverno-migrate-resources`、`kyverno-rm-webhooks`、`kyverno-scale-to-zero` 為安装时的一次性 Job，Completed 狀態屬正常，未清理。
4. 若 control-plane 節點未來 CPU 緊張，admission 2 副本已分佈在兩台不同 worker（podAntiAffinity preferred 生效），單節點故障仍有 1 副本承接。
