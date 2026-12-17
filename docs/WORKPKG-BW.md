# WORKPKG-BW：1.29 NVIDIA device plugin 實 apply ＋ 1.19a GNP 語法驗証

日期：2026-12-16（Asia/Taipei）
執行者：sub-agent BW
KUBECONFIG：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`（RKE2 v1.37.3+rke2r1，4 節點，CNI＝rke2-canal）

## 結論摘要

1. **1.29**：`platform/nvidia-device-plugin/` 已成功 apply 到 Lab 集群。DaemonSet 建立但
   DESIRED=0（無 `hwyuan.uk/node-class=gpu` 節點，屬預期）；CUDA placeholder Job 的 pod
   Pending（FailedScheduling：4 節點都不符合 nodeSelector），符合「無 GPU 節點屬預期」。
   Kyverno/VAP 未擋（見下）。placeholder Job 依 manifest 註記「GPU 節點就緒前不要啟用」
   已刪除（該 Job 為本次測試新建，非他人資源）。
2. **1.19a GNP**：集群**有** Calico CRD（canal 內含 calico-node v3.33.1，CRD group＝
   `crd.projectcalico.org`、唯一 served version＝`v1`）。tenant chart 的 GNP template
   用 `apiVersion: projectcalico.org/v3` → **server dry-run 直接被拒**
   （`no matches for kind "GlobalNetworkPolicy" in version "projectcalico.org/v3"`）。
   把 apiVersion 改成 `crd.projectcalico.org/v1` 後 dry-run **通過**，且所有欄位
   （order/types/namespaceSelector/egress Deny+Allow）皆被 cluster 端 schema 接受。
   → 差距是** apiVersion group/version 對不上 Lab 的 canal CRD 命名**，非欄位語法錯誤。
   詳細見 §3。

## 1. 1.29 NVIDIA device plugin apply 實測

### 1.1 apply 結果

```
$ kubectl apply -k hwyuan-gitops/platform/nvidia-device-plugin/
namespace/nvidia-device-plugin created
serviceaccount/nvidia-device-plugin created
clusterrole.rbac.authorization.k8s.io/nvidia-device-plugin created
clusterrolebinding.rbac.authorization.k8s.io/nvidia-device-plugin created
daemonset.apps/nvidia-device-plugin-daemonset created
job.batch/cuda-sample-placeholder created
Warning: resource runtimeclasses/nvidia is missing the kubectl.kubernetes.io/last-applied-configuration annotation ...
runtimeclass.node.k8s.io/nvidia configured
EXIT=0
```

注意：RuntimeClass `nvidia` **已存在**（由 Helm release `rke2-runtimeclasses` 於
2026-12-15T19:38 建立，handler `nvidia`）。apply 只是補上
`last-applied-configuration`＋`hwyuan.uk/task: "1.29"` annotation，Helm ownership
labels/annotations 未被破壞。→ 與 `platform/runtimeclasses/` 目錄註記的模式相同
（雙來源同名 RC），建議後續在 gitops 層面對齊（見 §4 未解決事項）。

### 1.2 狀態（apply 後）

```
$ kubectl get ds -n nvidia-device-plugin
NAME                             DESIRED   CURRENT   READY   ...   NODE SELECTOR
nvidia-device-plugin-daemonset   0         0         0       ...   hwyuan.uk/node-class=gpu

$ kubectl get ds nvidia-device-plugin-daemonset -n nvidia-device-plugin -o jsonpath='{.status}'
{"currentNumberScheduled":0,"desiredNumberScheduled":0,"numberMisscheduled":0,"numberReady":0,"observedGeneration":1}
```

- DaemonSet **DESIRED=0**：4 節點皆無 `hwyuan.uk/node-class=gpu` 標籤
  （`kubectl get nodes -L hwyuan.uk/node-class` 全空）→ 無 pod 產生，屬預期。
- CUDA placeholder Job pod：`Pending`，事件：
  `FailedScheduling  0/4 nodes are available: 4 node(s) didn't match Pod's node affinity/selector`
  → 屬預期（manifest 註記 GPU 節點就緒前不要啟用）。
- 集群無 GPU 節點（Lab g4dn／g5 explicit deny，WORKPKG-I.md 已記載）→
  DoD 第二段（`nvidia.com/gpu` 曝光＋CUDA 範例）**留待正式環境/GPU 節點就緒**。

### 1.3 Kyverno/VAP 是否擋？——沒有

- Kyverno 4 條 legacy ClusterPolicy（dedicated-mutate/validate、shared-pool-mutate/validate）
  狀態全為 `READY=False`：「policy is not enforced: legacy kyverno.io policies are no longer
  supported, migrate to policies.kyverno.io」→ 實際未執行准入檢查。
- VAP（tenant-host-isolation、tenant-image-source、tenant-runtimeclass-and-nodes 等）
  的 namespaceSelector 要求 `platform.hwyuan.uk/tenant` label 存在；
  `nvidia-device-plugin` namespace 無此 label → 不受這些 VAP 管轄。
- 結論：本次 apply 未被任何准入政策阻擋，**無需記錄被擋 policy 名**。
  （DaemonSet 本身 drop ALL capabilities、非 privileged，即使被管轄也應可通過；
  hostPath 卷在 dedicated tier 下不觸犯 tenant-host-isolation 的 shared 限制——
  但此 ns 無 tenant label，根本不在其scope。）

### 1.4 清理

- `kubectl delete job cuda-sample-placeholder -n nvidia-device-plugin`（本次新建的
  placeholder，manifest 明確標「GPU 節點就緒前不要啟用」）。
- 保留：Namespace、SA、ClusterRole/Binding、DaemonSet、RuntimeClass annotation 更新。
- 最終狀態：DS 0/0、無 pod、RC `nvidia` handler 不变。

## 2. 1.29 與 gitops 骨架的一致性檢查

- `kubectl kustomize platform/nvidia-device-plugin/` → BUILD_OK（與 WORKPKG-I.md 記載一致）。
- manifest 映像為 placeholder：`nvcr.io/nvidia/k8s-device-plugin:REPLACE_TAG@sha256:REPLACE_DIGEST`
  → GPU 節點就緒時需回填真實 tag＋digest（VAP tenant-image-source 要求 digest 參照，
  但該 VAP 只管有 tenant label 的 ns；平台 ns 不受限）。

## 3. 1.19a GNP 語法驗証（實際輸出）

### 3.1 集群 Calico 現況

```
$ kubectl get crd | grep -i calico     # 21 條，含：
globalnetworkpolicies.crd.projectcalico.org
networkpolicies.crd.projectcalico.org
...
$ kubectl api-resources | grep -i globalnetwork
globalnetworkpolicies    crd.projectcalico.org/v1    false    GlobalNetworkPolicy

$ kubectl get crd globalnetworkpolicies.crd.projectcalico.org -o jsonpath='{.spec.group} ...'
crd.projectcalico.org | served: v1(storage=true)

$ kubectl get pods -n kube-system | grep canal
rke2-canal-xxxxx   2/2   Running   （calico-node=rancher/hardened-calico:v3.33.1-build20261130）

$ kubectl get globalnetworkpolicies.crd.projectcalico.org
No resources found        # 集群目前沒有部署任何 GNP → 1.19a 尚未落地
```

→ 「沒有 Calico CRD 就寫要等 CNI 決策」的分支**不成立**：CRD 存在，可直接驗。

### 3.2 tenant chart GNP template 渲染＋server dry-run

渲染（`helm template tenant charts/tenant --set tenant=demo-bw --show-only templates/globalnetworkpolicy.yaml`）
产生的關鍵欄位：

```yaml
apiVersion: projectcalico.org/v3
kind: GlobalNetworkPolicy
metadata:
  name: t-demo-bw-deny
spec:
  order: 100
  types: [Egress]
  namespaceSelector: "platform.hwyuan.uk/tenant == 'demo-bw'"
  egress:
    - action: Deny
      destination:
        nets: ["169.254.0.0/16"]
    - action: Deny
      protocol: TCP
      destination:
        ports: [25, 465, 587]
    - action: Deny
      protocol: UDP
      destination:
        ports: [19, 123, 137, 138, 1900, 5353, 11211]
    - action: Allow
```

**直接用 chart 的 apiVersion → 失敗：**

```
$ helm template ... | kubectl apply --dry-run=server -f -
error: resource mapping not found for name: "t-demo-bw-deny" ...:
no matches for kind "GlobalNetworkPolicy" in version "projectcalico.org/v3"
ensure CRDs are installed first
EXIT=1
```

**只改 apiVersion group/version → 通過：**

```
$ helm template ... | sed 's|projectcalico.org/v3|crd.projectcalico.org/v1|' | kubectl apply --dry-run=server -f -
globalnetworkpolicy.crd.projectcalico.org/t-demo-bw-deny created (server dry run)
EXIT=0
```

### 3.3 差距結論（1.19a 要寫清楚的）

| 項 | chart template 現況 | Lab 集群實際 | 判定 |
|---|---|---|---|
| apiVersion group | `projectcalico.org` | `crd.projectcalico.org` | **不符**（dry-run 被拒） |
| apiVersion version | `v3` | 只有 `v1`（served=storage） | **不符** |
| kind GlobalNetworkPolicy | ✓ | CRD 存在 | 符 |
| spec.order / types | `100` / `[Egress]` | schema 接受 | 符 |
| spec.namespaceSelector | `platform.hwyuan.uk/tenant == 'demo-bw'` | schema 接受（表達式語法未被拒） | 符【不確定：schema 接受≠運行時語義正確，需真部署＋流量測試】 |
| egress Deny（nets/ports/protocol） | 4 條規則 | schema 接受 | 符 |
| egress 尾條 `action: Allow`（無 destination） | 基準允許 | schema 接受 | 符 |

- 根因【推定】：上游 Calico 官方 manifest 用 `projectcalico.org/v3`；RKE2 的 canal
  把 CRD 装在 `crd.projectcalico.org` group、version `v1`。两者是同一套 Calico API
  的不同封装命名。**修法的正確性需對照 RKE2/canal 文件確認**（哪個 group 是
  rke2-canal 支持的規範寫法），【不確定】是否應直接改 chart、還是 1.19a 平台层
  GNP 会用别的 apiVersion。
- 語意層（未測）：`namespaceSelector` 表達式、多政策 deny 疊加語義、
  「GNP 优先序高于租户政策」的 order 交互——這些需要真部署＋實際流量測試，
  dry-run 只驗証 schema。

### 3.4 對 1.19a 的建議

1. 集群**已有** GNP CRD（canal 自帶）→ 1.19a 不必等 CNI 決策即可先做 schema 层驗證；
   但**運行層**（felix 是否真的 enforce 这些 GNP）需確認 rke2-canal 的 calico-node
   是否啟用 policy 引擎【不確定：canal 預設跑 BIRD/Felix，需查 RKE2 文件確認
   GlobalNetworkPolicy 是否被 enforce；canal 与完整 Calico 在 policy 支援上可能有差异】。
2. tenant chart 的 GNP template apiVersion 需改为与集群 CRD group 一致
   （`crd.projectcalico.org/v1`），或抽成 values 參數（不同 CNI 決策下 group 可能不同）。
3. 集群目前 0 条 GNP → chart 的 `calicoGlobalPolicy.enabled: true` 预设与
   「若 1.19a 已部署全域 GNP 请设 false」的註記尚无冲突（1.19a 尚未落地）。

## 4. 未解決事項／後續建議

1. **RuntimeClass `nvidia` 雙來源**：Helm `rke2-runtimeclasses` 已建 RC `nvidia`；
   gitops `platform/nvidia-device-plugin/` 又含同名 RC。目前靠 apply 补 annotation 共存，
   但 ArgoCD ApplicationSet 收编后可能与 Helm 互打（同 `platform/runtimeclasses/` README
   记载的 kata 模式）。建议：gitops 層刪除該 RC 或改用 Helm values 管理。【需決策】
2. **GPU DoD 實測**：`nvidia.com/gpu` 曝光＋`runtimeClassName: nvidia` CUDA 範例需 GPU
   节点；Lab g4dn/g5 explicit deny → 留正式环境（与 WORKPKG-I.md 结论一致）。
3. **1.19a GNP apiVersion**：見 §3.3/§3.4；需對照 RKE2 canal 文件確認規範 group 后再改 chart。
4. **GNP 運行層 enforce 未驗**：dry-run 只過 schema；真部署＋流量測試（deny IMDS、
   deny 25/465/587）留待 1.19a 正式落地时做。
5. **Kyverno legacy 政策全部 READY=False**：4 条 ClusterPolicy 未执行（需迁移到
   policies.kyverno.io CEL 型）。這不是本工作包範圍，但影響「Kyverno 挡不挡」的判断
   基準——目前實際沒有准入阻擋。

## 5. 本工作包改動

- 集群：apply `platform/nvidia-device-plugin/`（ns/SA/ClusterRole/CRB/DS/RC annotation）；
  刪除本次自建的 `cuda-sample-placeholder` Job。未动他人资源。
- 文件：新增 `docs/WORKPKG-BW.md`（本档）、`lab/NVIDIA-TEST.md`。
- 未修改任何現有文件。