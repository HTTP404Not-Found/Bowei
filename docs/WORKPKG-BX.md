# WORKPKG-BX：0.25 Calico 驗證（canal 現況）— NetworkPolicy 実測與決策文件

> 日期：2026-12-16（Asia/Taipei）｜執行者：子代理（工作包 BX）
> 環境：Lab RKE2 4 節點 v1.37.3+rke2r1，CNI＝**rke2-canal 3.33.108**（非 Calico）
> 範圍：`docs/WORKPKG-BX.md`（本檔，新檔）＋`lab/CNI-TEST.md`（新檔，完整實測記錄）
> 測試資源：ns `cni-bx-test`（用完已删，清理確認見 lab/CNI-TEST.md §5）
> 关联：`docs/WORKPKG-C.md` §8、`docs/RKE2-FINAL-DECISION.md` §4、`docs/WORKPKG-AW.md` §問題 D

## 1. 結論（先講）

1. **canal ≠ 純 Calico，但 Felix policy engine 是活的**：rke2-canal 内嵌 `calico-node` 容器（`CALICO_NETWORKING_BACKEND=none`，只跑 Felix 不跑 IPAM/路由），data path 為 flannel vxlan。實測證明 Felix **有執行** standard K8s NetworkPolicy、Calico `NetworkPolicy` CRD、`GlobalNetworkPolicy` CRD（apply→BLOCKED、delete→REACHABLE，重複兩轮确认）。
2. **修正 WORKPKG-AW 的結論**：AW 記「canal 的 felix 不实作 GNP」— 本包以可控對照推翻：GNP ingress/egress enforcement 均可行。AW 當時未生效的最可能原因是 felix 同步延遲（實測首次 GNP apply 後 15s 仍未生效，`FELIX_IPTABLESREFRESHINTERVAL=60`）與 IMDS baseline 對照失效。
3. **0.25 DoD 維持「部分完成／偏差定案」**：NetworkPolicy 隔離類子項已実測通過（canal 也支援）；純 Calico 专属子項（vxlanMode=Calico、MTU 8951 over WireGuard、WireGuard 加密）在 canal 環境**不可験**，维持 RKE2-FINAL-DECISION §4 的「Lab 接受偏差、正式環境上 Calico」定案。重装 Calico 属破坏性操作，本包未执行。
4. **1.19a（IMDS deny GNP）解阻一半**：GNP enforcement 机制已验（T7），可在本集群写并生效 GNP；但「IMDS 無 GNP 時已 BLOCKED」的 baseline 問題（AW 附加观察）仍在，GNP 对 IMDS 的**净拦截效果**仍不可区分【不確定】。

## 2. Calico CRD 檢查（步驟 1）

`kubectl get crd | grep -i calico` → **22 個** `crd.projectcalico.org/v1` CRD（canal chart 自帶）：

| 類型 | CRD |
|---|---|
| Policy | globalnetworkpolicies、networkpolicies（Namespaced）、globalnetworksets、networksets、tiers、stagedglobalnetworkpolicies、stagedkubernetesnetworkpolicies、stagednetworkpolicies |
| BGP/Routing | bgpconfigurations、bgpfilters、bgppeers、blockaffinities、ippools、ipamblocks、ipamconfigs、ipamhandles、ipreservations |
| Node/Cluster | caliconodestatuses、clusterinformations、felixconfigurations、hostendpoints、kubecontrollersconfigurations |

要点：
- CRD 存在但 `calico-kube-controllers` Deployment **不存在**（只有 rke2-canal DS：calico-node＋kube-flannel 两容器）。Felix 直接讀 K8s API 渲染 policy，不依赖 kube-controllers。
- Calico `ippools`（default-ipv4-ippool，192.168.0.0/16，ipip/vxlan 皆 Never）**未使用**；實際 Pod IP 10.42.x 由 flannel 分配。
- 完整清單與環境事实見 `lab/CNI-TEST.md` §1–2。

## 3. Calico CRD 建立測試（步驟 2）＋ NetworkPolicy 実測（步驟 3）

實測矩陣（詳細指令輸出見 `lab/CNI-TEST.md` §3）：

| # | 測試 | 結果 | 判定 |
|---|---|---|---|
| T0 | baseline 跨節點連通（client@172-31-30-184 → server@172-31-38-199） | ClusterIP／PodIP REACHABLE、DNS 正常 | ✅ |
| T1 | K8s NP deny-all（Ingress+Egress） | 全部 BLOCKED（含 DNS egress） | ✅ Felix 執行 |
| T2 | deny-all＋selectively allow（egress 未放行） | 仍 BLOCKED（NP 語意正確） | ✅ |
| T3 | 移除 deny-all 只留 allow NP | REACHABLE | ✅ |
| T4 | **Calico `NetworkPolicy` CRD**（action: Deny） | BLOCKED×2 → delete → REACHABLE×2 | ✅ **CRD 被接受且被 enforcement** |
| T5/T6 | **`GlobalNetworkPolicy`**（ingress Deny；有／無 order 兩種写法） | BLOCKED → delete → REACHABLE | ✅ enforcement 可行；首次尝试 15s 未生效 → felix 同步延遲，量測前应等 ≥60s |
| T7 | **GNP egress Deny**（client→server 方向） | BLOCKED；且未匹配 egress（DNS）亦默认 deny（Calico 語意）；delete → REACHABLE | ✅ 1.19a 机制基础成立 |

方法論教訓（已写入 lab/CNI-TEST.md）：`kubectl exec … wget | head` 的 pipe 會掩蓋 wget rc，造成假阳性 REACHABLE；必须以 `>/dev/null 2>&1 && echo` 取真实 exit code。

## 4. 0.25 DoD 逐條標注（步驟 4）

| 0.25 子項（來源：phase0-coverage.md §0.25、WORKPKG-C §8） | 状态 | 依据 |
|---|---|---|
| 4 節點 Ready＋跨節點 Pod 連通 | ✅ **已験**（本包直接実測） | T0：跨節點 ClusterIP/PodIP REACHABLE；`kubectl get nodes` 4/4 Ready |
| NetworkPolicy deny-all 隔離 | ✅ **已験**（canal 也支援，**不需** Calico） | T1–T3：deny-all 全封、selectively allow 精細放行 |
| Calico NetworkPolicy / GlobalNetworkPolicy CRD 可用＋enforcement | ✅ **已験**（意外发现：canal Felix 有实作） | T4–T7；修正 WORKPKG-AW 問題 D 結論 |
| 1.19a IMDS deny GNP 净效果 | 🟡 **部分**：GNP enforcement 已验；IMDS baseline 已封导致净效果不可区分【不確定】 | T7＋AW 附加观察 |
| CNI 為純 Calico（rke2-calico chart） | ❌ **不可験**（現況 canal；重装属破坏性、超范围，维持偏差定案） | RKE2-FINAL-DECISION §4 |
| vxlanMode（Calico 封装模式选择） | ❌ **不可験／不需**：canal 用 flannel vxlan（VNI 1）；Calico ipip/vxlanMode 欄位存在但 Never、未使用 | lab/CNI-TEST.md §1；ippool 実測 |
| MTU 8951（WireGuard 情境） | ❌ **不可験**：無 WireGuard。実測 pod MTU=1450、host flannel.1=8951（node 主介面 9001 jumbo）；两者不一致原因【不確定】 | lab/CNI-TEST.md §1 |
| WireGuard 加密 | ❌ **不可験**（Calico 专属；正式環境方案已写入 RKE2-FINAL-DECISION §4） | 决策文件 |
| GNP deny-all 預設策略（租户層） | 🟡 **机制已験、部署未做**：GNP enforcement 可行（T5–T7），但租户層 GNP 属 F 包范围，本包未部署 | T5–T7 |

## 5. 决策建议（供 WAI／后续工作包）

1. **0.25 状态**：維持「部分（決策定案）」，但把「canal 環境下 NetworkPolicy／Calico NP／GNP enforcement 已実測通過」回填 WORKPKG-C §8 與 STATUS-MATRIX；Calico 专属三項（vxlanMode/MTU8951/WireGuard）维持「不適用（canal）」。
2. **WORKPKG-AW 問題 D 應修订**：「felix 不实作 GNP」→「felix 实作 GNP／Calico NP；首次量測需等 ≥60s（felix refresh interval）」。1.19a 可从「BLOCKED」改「部分（机制已验、IMDS baseline 待厘清）」。
3. **正式環境**：维持 RKE2-FINAL-DECISION §4（rke2-calico＋WireGuard＋MTU 8951＋GNP deny-all 随租户層）；本包证明租户層 GNP 模板的 enforcement 写法在 K8s API 層完全可用，迁移到真 Calico 无语法风险。
4. **Lab 不重装 Calico**：破坏性（drain＋换 CNI binary＋重建节点池），且 NetworkPolicy 需求已被 canal Felix 覆盖；无重装诱因。

## 6. 清理確認

- ns `cni-bx-test` 已删（`kubectl get ns` → NotFound）。
- bx-* K8s NP、Calico NP、GNP 全部删除（`kubectl get … | grep -i bx` → 無結果）。
- 未触碰任何其他 ns（chart-bk-*、img-bu-*、velero、demo、stack-test 等）。
- 无金鑰内容写入任何交付檔。