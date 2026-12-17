# Kyverno 穩定性（副本排程／webhook 健康）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

更新：2026-12-16。對應工作包：WORKPKG-BF（修復記錄見 `docs/WORKPKG-BF.md`）。

## 現況（修復後）

| 元件 | 副本 | 狀態 | 節點 |
|---|---|---|---|
| kyverno-admission-controller | 2 | 2/2 Running | ip-172-31-30-184、ip-172-31-38-199（各 1） |
| kyverno-background-controller | 1 | 1/1 Running | ip-172-31-30-184 |
| kyverno-cleanup-controller | 1 | 1/1 Running | ip-172-31-30-184 |
| kyverno-reports-controller | 1 | 1/1 Running | ip-172-31-38-199 |

- `kyverno-svc` endpoints：2 個 IP（非空）；`kyverno-svc-metrics` 同。
- 7 個 validatingwebhookconfiguration＋3 個 mutatingwebhookconfiguration 全部由上述 pod 服務；`kyverno-resource-validating-webhook-cfg` 等 failurePolicy=Fail 的 webhook 運作正常。
- 寫入驗證：`kubectl create ns test-kyverno-bf` → `kubectl delete ns test-kyverno-bf` 皆成功，無 connection refused／lock-down。

## 發生過什麼（根因）

`hwyuan-gitops/platform/kyverno/values.yaml`（任務 1.16「3 副本、fail-closed」）把 admission／background controller 設 3 副本＋`nodeSelector: node-role.kubernetes.io/control-plane=true`。本叢集只有 1 台 control-plane（t3.large，2vCPU），其 CPU requests 已 96%（1930m/2000m），第 3 副本無處可排：

```text
0/4 nodes are available: 1 Insufficient cpu, 3 node(s) didn't match Pod's node affinity/selector.
```

webhook endpoints 因此一度縮減，AZ 回報 failurePolicy=Fail 的 webhook 曾因 connection refused 擋下一次 deployment 更新。

## 修復內容（2026-12-16，叢集層 patch）

```bash
# 缩副本
kubectl -n kyverno scale deploy kyverno-admission-controller --replicas=2
kubectl -n kyverno scale deploy kyverno-background-controller --replicas=1

# 移除 control-plane nodeSelector＋tolerations（讓 pod 可排到 worker）
kubectl -n kyverno patch deploy kyverno-admission-controller --type=json \
  -p='[{"op":"remove","path":"/spec/template/spec/nodeSelector"},{"op":"remove","path":"/spec/template/spec/tolerations"}]'
kubectl -n kyverno patch deploy kyverno-background-controller --type=json \
  -p='[{"op":"remove","path":"/spec/template/spec/nodeSelector"},{"op":"remove","path":"/spec/template/spec/tolerations"}]'

# 清孤立 Failed pod
kubectl -n kyverno delete pods --field-selector=status.phase=Failed
```

worker 節點 CPU requests 僅 41–45%，pod（各 100m）排入無压力；podAntiAffinity（preferred）使 2 個 admission 副本自動散開到不同節點。

## 注意

1. **repo 未同步**：`values.yaml` 仍是 3 副本＋control-plane nodeSelector。Kyverno 目前是手動套裝（非 Argo CD 管理），patch 不會被回滾；但若将来把 Kyverno 纳入 GitOps，會重現此問題。改 repo 前請先評估。
2. background-controller 缩至 1：其有 leader election，多副本只是備援；lab 環境 1 個可接受。若要求 HA，可扩到 2（worker 節點餘裕足夠）。
3. 救護流程（萬一 webhook 卡死）：`kubectl delete validatingwebhookconfigurations kyverno-resource-validating-webhook-cfg kyverno-resource-mutating-webhook-cfg`（或按名字刪對應 kyverno webhook），修復後 Kyverno 會以 `autoUpdateWebhooks=true` 自動重建。
4. Argo CD Application CRD 已存在但 0 筆資源：`lab/argocd-bootstrap.sh` 尚未執行、`bootstrap/root-app.yaml` 未套用，屬後續工作。

## 快速健康檢查指令

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl -n kyverno get pods -o wide
kubectl -n kyverno get deploy -o custom-columns=NAME:.metadata.name,DESIRED:.spec.replicas,READY:.status.readyReplicas
kubectl -n kyverno get endpoints kyverno-svc   # 應非空
kubectl create ns kyverno-healthcheck && kubectl delete ns kyverno-healthcheck  # 寫入连通性
```
