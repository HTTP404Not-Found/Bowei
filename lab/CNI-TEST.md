# lab/CNI-TEST.md — CNI / NetworkPolicy 實測記錄（工作包 BX）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16（Asia/Taipei）｜環境：Lab RKE2 4 節點（v1.37.3+rke2r1），CNI＝**rke2-canal 3.33.108**（chart v3.33.1）
> 測試資源：ns `cni-bx-test`（已於完測後刪除）｜結論彙整见 `docs/WORKPKG-BX.md`
> 所有指令均以 `KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml` 執行。

## 0. 測試環境布置

- `bx-server`：Deployment（`nginx:latest`，label `app=bx-server, cni-bx-test=true`）＋ ClusterIP Service `bx-server`。
- `bx-client`：Deployment（`busybox:1.36`，`sleep 3600`，label `app=bx-client, role=client`）。
- 兩 pod 刻意分散不同節點（跨節點測試）：

```
NAME                         READY   STATUS    IP            NODE
bx-client-76458c7f75-dvhmj   1/1     Running   10.42.3.189   ip-172-31-30-184
bx-server-78fd85fdd4-vcvr7   1/1     Running   10.42.4.213   ip-172-31-38-199
```

探測方法：`kubectl exec bx-client -- wget -q -T 5 -O /dev/null http://bx-server.cni-bx-test/`（或 Pod IP），以 exit code 判定 REACHABLE／BLOCKED。
（教訓：`wget … | head` 的 pipe 會掩蓋 wget 的 rc，一度產生假阳性 REACHABLE；後改用 `>/dev/null 2>&1 && …` 直接取 rc。）

## 1. CNI 架構事實（canal 現況）

```
$ kubectl get ds -n kube-system rke2-canal
NAME         DESIRED   CURRENT   READY   ...
rke2-canal   4         4         4       ...
```

- DaemonSet 內 two containers：`calico-node`（Felix，policy enforcement）＋ `kube-flannel`（data path，backend＝**vxlan**，VNI 1）。
- `calico-node` env：`CALICO_NETWORKING_BACKEND=none` → Calico 不做 IPAM／路由，僅 Felix 做 policy。
- Calico IPPool `default-ipv4-ippool`：cidr `192.168.0.0/16`、`ipipMode: Never`、`vxlanMode: Never` → **未使用**（實際 Pod IP 為 10.42.x，由 flannel 分配）。
- 實際跨節點封裝：flannel vxlan（`flannel.alpha.coreos.com/backend-type: vxlan`，node annotation）。
- MTU 實測：pod `eth0` MTU＝**1450**；host `flannel.1` MTU＝**8951**（node 主介面應為 9001 jumbo）。Pod 1450 與 flannel.1 8951 不一致的原因【不確定】（疑似 CNI 設定另有 MTU 值，未深究）。

## 2. Calico CRD 清單（step 1）

`kubectl get crd | grep -i calico` → **22 個** `crd.projectcalico.org/v1` CRD（canal chart 自帶，全部 `storage: v1`）：

bgpconfigurations、bgpfilters、bgppeers、blockaffinities、caliconodestatuses、clusterinformations、felixconfigurations、**globalnetworkpolicies**、globalnetworksets、hostendpoints、ipamblocks、ipamconfigs、ipamhandles、ippools、ipreservations、kubecontrollersconfigurations、**networkpolicies**（Namespaced）、networksets、stagedglobalnetworkpolicies、stagedkubernetesnetworkpolicies、stagednetworkpolicies、tiers。

注意：CRD 存在 ≠ controller 存在。`calico-kube-controllers` Deployment **不存在**（只有 canal DS）；但 Felix 本身直接讀 K8s API 渲染 policy，实测见下。

## 3. 實測結果矩陣

| # | 測試 | 政策 | 結果 | 判定 |
|---|---|---|---|---|
| T0 | baseline（無政策）跨節點 | — | ClusterIP／PodIP 均 **REACHABLE**；DNS FQDN 解析正常（10.43.0.10 → 10.43.202.115） | ✅ canal 跨節點連通 |
| T1 | K8s NP deny-all（Ingress+Egress，`podSelector: {}`） | `bx-deny-all` | ClusterIP **BLOCKED**、PodIP **BLOCKED**（timeout）、DNS egress **DNS-BLOCKED** | ✅ Felix 執行 deny-all（含 egress） |
| T2 | deny-all 上叠加 selectively allow（server ingress from `role=client` port 80） | ＋`bx-allow-client-to-server` | client egress 仍被 deny-all 擋 → **BLOCKED**（符合 NP 語意：egress 未.allow） | ✅ 語意正確 |
| T3 | 移除 deny-all、只留 allow NP | — | client→server **REACHABLE** | ✅ allow 生效、隔離可精細化 |
| T4 | **Calico NetworkPolicy CRD**（`crd.projectcalico.org/v1`，`action: Deny` on `app==bx-server`，Ingress） | `bx-calico-deny` | apply 後 **BLOCKED×2**；delete 後 **REACHABLE×2**（两轮重复确认） | ✅ **canal 的 Felix 有執行 Calico NP CRD** |
| T5 | **GlobalNetworkPolicy**（ingress Deny，selector `cni-bx-test=="true"`，無 order） | `bx-gnp-a`（重測 variant） | apply 後 **BLOCKED**；delete 後 **REACHABLE** | ✅ GNP enforcement 可行 |
| T5' | 同上但**首次**尝试（同内容 `bx-gnp-deny-ingress`） | — | apply 後 15s 量測仍 **REACHABLE**（未生效） | ⚠️ 疑似 Felix 同步延遲（`FELIX_IPTABLESREFRESHINTERVAL=60`）；建议套用后等 ≥60s 再量測 |
| T6 | GNP（ingress Deny，selector `app=="bx-server"`，`order: 10`） | `bx-gnp-deny2` | **BLOCKED×2**；delete 後 **REACHABLE** | ✅（order 不影響） |
| T7 | GNP（**egress** Deny to `app==bx-server`，selector `app==bx-client`） | `bx-gnp-egress-deny` | client→server **BLOCKED**；同時 DNS egress 亦 **DNS-BLOCKED**（Calico 語意：Egress policy 一經套用，未匹配流量默认 deny）；delete 後 **REACHABLE** | ✅ GNP egress enforcement 可行（1.19a IMDS-deny GNP 的机制基础成立） |

關鍵 kubectl 輸出摘录：

```
$ kubectl apply -f bx-calico-deny.yaml
networkpolicy.crd.projectcalico.org/bx-calico-deny created
# probe: BLOCKED / BLOCKED
$ kubectl delete networkpolicy.crd.projectcalico.org bx-calico-deny -n cni-bx-test
networkpolicy.crd.projectcalico.org "bx-calico-deny" deleted
# probe: REACHABLE / REACHABLE

$ kubectl apply -f bx-gnp2.yaml
globalnetworkpolicy.crd.projectcalico.org/bx-gnp-deny2 created
# probe: BLOCKED / BLOCKED → delete → REACHABLE
```

## 4. 對 WORKPKG-AW 結論的修正

WORKPKG-AW §問題 D 記載「GNP CRD 存在、可建可删，但 **canal 的 felix 不实作 GNP**」。本包 T5/T6/T7 以可控對照（apply→BLOCKED、delete→REACHABLE、重复两轮）證明 **canal 內嵌的 Felix 确实执行 Calico GNP 與 NP CRD**。AW 当时无法判定的原因可能是：① felix 同步延遲（T5' 實測 15s 內未生效）；② IMDS baseline 本就不可達、對照失效。→ 1.19a（IMDS deny GNP）的 **enforcement 机制可在本集群验证**；但「IMDS 已被封」的 baseline 问题仍在，GNP 拦截 IMDS 的净效果仍不可区分【不確定】。

## 5. 清理確認

```
$ kubectl get ns cni-bx-test
Error from server (NotFound): namespaces "cni-bx-test" not found
$ kubectl get globalnetworkpolicies.crd.projectcalico.org | grep -i bx   → 無結果
$ kubectl get networkpolicies.crd.projectcalico.org -A | grep -i bx      → 無結果
$ kubectl get networkpolicy -A | grep -i bx                              → 無結果
```

所有 bx-* 資源（ns、deploy、svc、K8s NP、Calico NP、GNP）已删除；未触碰其他 ns。