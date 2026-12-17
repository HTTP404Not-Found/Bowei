# NVIDIA-TEST：1.29 NVIDIA device plugin Lab 實測記錄

日期：2026-12-16。集群：RKE2 v1.37.3+rke2r1，4 節點（無 GPU），CNI＝rke2-canal
（calico-node v3.33.1）。完整分析見 `docs/WORKPKG-BW.md`。

## 結果速覽

| 項 | 結果 |
|---|---|
| `kubectl apply -k platform/nvidia-device-plugin/` | ✅ 全部 created（EXIT=0） |
| DaemonSet | ✅ 建立，DESIRED=0（無 gpu 節點，屬預期） |
| CUDA placeholder Job pod | Pending（FailedScheduling，nodeSelector 無符合節點）→ 已刪除 Job |
| Kyverno/VAP 阻擋 | 無（Kyverno legacy 政策 READY=False 未執行；VAP 只管 tenant ns） |
| RuntimeClass `nvidia` | 已存在（Helm `rke2-runtimeclasses`）；apply 僅補 annotation，handler 不變 |
| `nvidia.com/gpu` 曝光 DoD | 【待正式環境】Lab 無 GPU 節點（g4dn/g5 explicit deny） |

## 重現指令

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl apply -k /home/ubuntu/hwyuan/hwyuan-gitops/platform/nvidia-device-plugin/
kubectl get ds,job,pods -n nvidia-device-plugin
kubectl describe pod -n nvidia-device-plugin <job-pod>   # 看 FailedScheduling 事件
# 測試後清理（placeholder，manifest 註記 GPU 節點就緒前不要啟用）：
kubectl delete job cuda-sample-placeholder -n nvidia-device-plugin
```

## 關鍵觀察

1. DaemonSet nodeSelector `hwyuan.uk/node-class: gpu`——集群 4 節點皆無此標籤
   （`kubectl get nodes -L hwyuan.uk/node-class` 全空）→ DESIRED=0、無 pod，符合設計。
2. Job pod 事件：`0/4 nodes are available: 4 node(s) didn't match Pod's node affinity/selector`。
3. DS 映像為 placeholder（`REPLACE_TAG@sha256:REPLACE_DIGEST`）——GPU 環境實測時需回填。
4. RC `nvidia` 與 Helm release 共用：apply 後 Helm ownership labels 仍在，但出現
   `last-applied-configuration`＋`hwyuan.uk/task` annotation → ArgoCD 收编後可能與
   Helm 互打，需決策（參照 `platform/runtimeclasses/` README 的 kata 處理模式）。

## 1.19a GNP 語法驗證（同一集群）

```bash
# 集群有 Calico CRD（group=crd.projectcalico.org，version 只有 v1）：
kubectl get crd | grep globalnetworkpolicies
# globalnetworkpolicies.crd.projectcalico.org   Cluster   v1(storage)

# chart template 的 projectcalico.org/v3 → server dry-run 被拒：
helm template tenant charts/tenant --set tenant=demo-bw \
  --show-only templates/globalnetworkpolicy.yaml \
  | kubectl apply --dry-run=server -f -
# error: no matches for kind "GlobalNetworkPolicy" in version "projectcalico.org/v3"

# 改 apiVersion 後 → 通過：
helm template ... | sed 's|projectcalico.org/v3|crd.projectcalico.org/v1|' \
  | kubectl apply --dry-run=server -f -
# globalnetworkpolicy.crd.projectcalico.org/t-demo-bw-deny created (server dry run)
```

差距＝apiVersion group/version 與 Lab canal CRD 命名不符；欄位語法（order/types/
namespaceSelector/egress Deny+Allow）全部被 cluster schema 接受。運行層 enforce
（felix 實際擋流量）未測，留 1.19a 正式落地。集群目前 0 條 GNP。