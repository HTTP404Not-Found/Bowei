# WORKPKG-FB：1.19a GNP 實際部署（tenant chart＋apiGroup 修正）＋enforcement 驗證＋保留

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16（Asia/Taipei）｜執行者：子代理（工作包 FB）
> 範圍：cluster 實測（helm release `fb-test`、ns `t-fb-test`／`fb-ctl-net`、GNP `t-fb-test-deny`）＋本檔（新檔）＋`lab/fb-probe.yaml`（新檔，探測清單）
> 環境：Lab RKE2 4 節點 v1.37.3+rke2r1（**新集群世代**：節點 AGE 12h、kubeconfig server `https://16.147.49.51:6443`；BZ 時期的 `gnp-bz-test` ns 已不存在），CNI＝rke2-canal（calico-node 3.33.1 系）。KUBECONFIG=`~/hwyuan/lab/kubeconfig.yaml`
> 关联：`docs/WORKPKG-ED.md`（apiGroup 可配置，本包验证对象）、`docs/WORKPKG-BZ.md`＋`lab/GNP-TEST.md`（Phase A 实测）、`docs/WORKPKG-CD.md`（缺陷 A/B/C）

## 1. 結論

1. **1.19a GNP 已實際部署並觀測有效（A/B/A 全套）**：tenant chart 以 `calicoGlobalPolicy.apiGroup=crd.projectcalico.org/v1` 渲染，經 `helm install`／`helm upgrade` 真 apply 到集群——GNP `t-fb-test-deny` 建立、felix enforcement 生效：
   - **郵件埠 deny**：TCP 25／465／587 由 baseline REACHABLE(0s) → **BLOCKED(5s timeout)**×3 埠全部生效。
   - **IMDS deny**：169.254.169.254 由 baseline 401 快速失敗(0s，可區分基线，合 CD §6) → **DROP timeout(5s)**。
   - **UDP 放大埠**：1900 由 baseline 有 echo → apply 後無 echo＋full-timeout 形态（見 §4.3 .listener 混杂说明）。
   - **Allow 基準未被破壞**：TCP 8080 與 DNS（10.43.0.10）全程 REACHABLE——GNP 没有把选取 ns 的出站全挡。
   - **可逆性（A/B/A）**：`helm upgrade --set calicoGlobalPolicy.enabled=false` 删除 GNP 后，:25 與 IMDS **恢復**（0s REACHABLE／401）；重新 enable 後再次 BLOCKED。擋除確由 GNP 造成。
2. **ED 的 apiGroup 修正集群端验证通过**：算繪 `apiVersion: crd.projectcalico.org/v1` 被 API 接受且 felix 选中 pod enforcement；預設值路徑（`projectcalico.org/v3`）未改行為（ED unittest 已覆盖）。canal 集群部署时注入 `crd.projectcalico.org/v1` 即为正确用法。
3. **缺陷 B（LimitRange 巢狀結構）已修復並集群端确认**：`templates/limitrange.yaml` 现使用 `tenant.flatResource` 展平（`default: {cpu:"1",memory:1Gi}` 扁平），helm install 时 SSA 接受、`kubectl get limitrange` 读出扁平值——CD 缺陷 B 在本集群世代不再复现。
4. **缺陷 C（Kyverno `tenant-images` REPLACE 佔位符）仍存在**：`t-fb-test` 內建任何真实映像 pod 均被拒（§5 实測訊息）。故 enforcement 验证於**等價對照 ns** `fb-ctl-net`（無 t- 前綴、同带 `platform.hwyuan.uk/tenant=fb-test` 標籤）执行；GNP 的 namespaceSelector 选中ness 由 enforcement 本身证明（REACHABLE→BLOCKED 即选中证据，同 BZ §4.2 方法论）。
5. **保留状态（依任务要求）**：helm release `fb-test`（REVISION 4 deployed）＋GNP `t-fb-test-deny` **保留在集群**；ns `t-fb-test`（chart 全資源）與對照 ns `fb-ctl-net`＋探測 pod 保留供 live 複验（§6 含 cleanup 指令）。
6. **felix 同步延遲再确认**：REVISION 2 apply 后 t+79s 全套已 BLOCKED；删除/重加后 t+71–76s 恢复/再封。维持「量测前等 ≥60–70s」建议（BZ/CD 一致）。

## 2. 執行步骤摘要

| 步骤 | 内容 | 结果 |
|---|---|---|
| 1 | 读 BZ／ED／CD＋集群现况勘查（CRD 群組、既有 GNP、Kyverno/VAP 状态） | ✅ 集群为新世代；无既有 GNP；CRD＝`crd.projectcalico.org/v1` |
| 2 | `helm template` 算繪 GNP（tenant=fb-test＋apiGroup=crd.projectcalico.org/v1） | ✅ apiVersion／名稱／selector／deny 清單正確（§3.1） |
| 3 | `helm install fb-test`（REVISION 1，GNP enabled=false）建 baseline 状态 | ✅ ns/quota/LimitRange/NP 建成；无 GNP |
| 4 | `t-fb-test` 內建 pod（缺陷 C 取证） | ✅ 被 Kyverno 拒（§5） |
| 5 | 對照 ns `fb-ctl-net`＋探測 pod（fb-server／fb-client） | ✅ 同节点 Running；listener 自检全过 |
| 6 | Baseline 全套探測（无 GNP） | ✅ §4.1 |
| 7 | `helm upgrade`（REVISION 2，GNP enabled=true）→ 真 apply GNP | ✅ T0=07:41:34Z 建立（§3.2） |
| 8 | 等 75s → enforcement 全套 | ✅ §4.2 |
| 9 | A/B/A：REVISION 3 删 GNP → 恢复探測 → REVISION 4 重加 → 终态确认 | ✅ §4.2 R/F 欄 |
| 10 | 保留状态快照＋本檔 | ✅ §6 |

## 3. 部署證據

### 3.1 算繪（helm template，ED 修正生效點）

```
$ helm template fb-test . --set tenant=fb-test \
    --set calicoGlobalPolicy.apiGroup=crd.projectcalico.org/v1 \
    -s templates/globalnetworkpolicy.yaml
apiVersion: crd.projectcalico.org/v1        ← ED 修正：由 values 注入（預設為 projectcalico.org/v3）
kind: GlobalNetworkPolicy
metadata:
  name: t-fb-test-deny
  labels: {platform.hwyuan.uk/tenant: fb-test, platform.hwyuan.uk/tier: shared, ...}
spec:
  order: 100
  types: [Egress]
  namespaceSelector: "platform.hwyuan.uk/tenant == 'fb-test'"
  egress:
    - Deny  nets: 169.254.0.0/16            # IMDS 含於此
    - Deny  TCP ports: 25, 465, 587         # 郵件埠
    - Deny  UDP ports: 19, 123, 137, 138, 1900, 5353, 11211
    - Allow（基準）
```

LimitRange 算繪（缺陷 B 修復確認）：`default: {cpu:"1",memory:1Gi}`、`defaultRequest: {cpu:100m,memory:128Mi}`——扁平結構。

### 3.2 真 apply（helm，A/B/A 四個 revision）

```
REVISION 1  15:40:04+08  install  （calicoGlobalPolicy.enabled=false → baseline，無 GNP）
REVISION 2  15:41:30+08  upgrade  （enabled=true → GNP 建立；T0=2026-12-16T07:41:34Z）
REVISION 3  15:43:55+08  upgrade  （enabled=false → GNP 刪除；helm prune 生效，get gnp → No resources）
REVISION 4  15:45:14+08  upgrade  （enabled=true → GNP 重加；T1=07:45:18Z，creationTimestamp 07:45:17Z）
STATUS: deployed（最終保留狀態＝REVISION 4）
```

集群端存储的 GNP spec（`kubectl get gnp t-fb-test-deny -o jsonpath`）：

```
apiVersion=crd.projectcalico.org/v1  order=100  types=["Egress"]
nsSelector=platform.hwyuan.uk/tenant == 'fb-test'
egress=[Deny nets[169.254.0.0/16], Deny TCP[25,465,587], Deny UDP[19,123,137,138,1900,5353,11211], Allow]
labels={tenant: fb-test, tier: shared, managed-by: Helm, chart: tenant-0.1.0}
```

REVISION 1 同時建成（缺陷 B 修復集群端确认）：ns `t-fb-test`（tenant／tier／PSA privileged 標籤）、`tenant-quota`、`tenant-defaults`（LimitRange，扁平值被 SSA 接受）、`tenant-baseline`（NetworkPolicy）。

## 4. 実測矩陣（A/B/A；探測 pod：fb-client 10.42.1.24 → fb-server 10.42.1.23，同節點 ip-172-31-0-41）

方法论沿用 BZ／CD：`wget -T 5 -q -O /dev/null URL; rc=$?` 真实 exit code＋elapsed 三形态判读（`0s＋rc=0`＝REACHABLE、`5s timeout`＝DROP、`0s＋rc=1`＝快速失敗）。listener 自检（server loopback wget 25/465/587/8080）全 OK 后才量测。

### 4.1 Baseline（REVISION 1，无 GNP，07:44Z 前）

| # | 测试 | 结果 |
|---|---|---|
| P1 | Allow 基準 TCP 8080 | REACHABLE 0s |
| P2 | TCP 25（有 listener） | **REACHABLE 0s**（关键对照前提） |
| P3/P3b | TCP 465／587 | REACHABLE 0s |
| P4 | IMDS 169.254.169.254 | rc=1 **0s 快速失败**（`HTTP/1.1 401 Unauthorized`——基线可达、可区分，合 CD §6） |
| P5 | DNS（kubernetes.default.svc.cluster.local） | 10.43.0.10 回应 |
| P6 | UDP 1900 echo | **有 echo（PING）** |

### 4.2 Enforcement＋可逆性（REVISION 2／3／4）

| # | 测试 | GNP apply 后（REVISION 2，t+79s，07:42:53Z） | 删 GNP 后（REVISION 3，07:45:11Z） | 重加 GNP（REVISION 4，t+71s，07:46:29Z） |
|---|---|---|---|---|
| P1/F1 | TCP 8080（Allow 基準） | REACHABLE 0s | — | REACHABLE 0s |
| P2/F2 | TCP 25 | **BLOCKED 5s timeout** | **恢复 REACHABLE 0s** | **BLOCKED 5s timeout** |
| P3/P3b | TCP 465／587 | **BLOCKED 5s timeout** ×2 | — | — |
| P4/F3 | IMDS | **BLOCKED 5s timeout**（DROP 形态） | **恢复 401 快速失败 0s** | **BLOCKED 5s timeout** |
| P5/F4 | DNS | REACHABLE | — | REACHABLE |
| P6 | UDP 1900 | **无 echo**（full-timeout 形态） | 0s 立即结束（见 §4.3） | — |

判定：邮件埠 deny、IMDS net deny、UDP 放大埠 deny 全部生效；Allow 基準与 DNS 不受影响；删除即恢复、重加即再封——**GNP 为唯一变量、因果明确、可逆**。

### 4.3 UDP 1900 的 listener 混杂说明（诚实记录）

- 终态快照确认：fb-server 的 **TCP listener 4 个存活**（`nc -lk` 持久），**UDP 1900 listener 已死**（busybox `nc -u -lk` 在 baseline 第一次探测后退出，`-k` 对 UDP 不持久——BZ 时期未暴露此问题）。
- 因此 REVISION 3 后的 R3 探测为「0s 立即结束、无 echo」＝ICMP port-unreachable 形态：**路径已不再被 DROP**（GNP UDP deny 已移除的直接证据），但无法展示 echo 恢复（listener 已死）。
- REVISION 2 后的 P6「6s full-timeout、无 echo」与 GNP DROP 形态一致（若 listener 死而无 GNP，应如 R3 立即失败而非等待 timeout）。
- 结论：UDP 1900 的 deny 证据**方向一致但非最干净**；本包权威证据为 TCP 邮件埠＋IMDS（A/B/A 无混杂）。UDP echo 恢复未复验（列为未解事项 4）。

## 5. 缺陷 C 取证＋對照 ns 偏差聲明

```
$ kubectl run fb-probe-tenant -n t-fb-test --image=busybox:1.36 --command -- sleep 3600
Error from server: admission webhook "vpol.validate.kyverno.svc-fail" denied the request:
Policy tenant-images failed: 映像必須來自平台快取 ECR 前綴或自己租戶的 tenants/<tenant>/ repo， 且以 digest（@sha256:...）参照
```

- Kyverno `tenant-images`（validatingpolicy，READY=true）的 `mirrorRe`／`tenantRe` 仍含字面 `REPLACE_ACCOUNT`／`REPLACE_REGION`（本包读取确认）→ t-* ns 内任何真实映像 pod 被拒，**缺陷 C 未解**（属 1.17／1.18／ECR mirror 端）。
- VAP `tenant-image-source` params 仍为 REPLACE 佔位（逃生门生效），不挡 fb-ctl-net 的 busybox。
- **偏差聲明**：enforcement 验证于 `fb-ctl-net`（无 t- 前缀→tenant-images 不适用；带 `platform.hwyuan.uk/tenant=fb-test` 标签→chart GNP 的 namespaceSelector 锚定得到）。NP／GNP 语义与 ns 名称无关，此为等价测试（同 CD §5 手法）；`t-fb-test` 端的结构验证（ns/quota/LimitRange/NP/GNP 资源本体）直接由 helm release 完成。GNP 对 `t-fb-test` 本体的选中ness 与对 fb-ctl-net 相同（同一 selector 表达式、同一标签）。

## 6. 保留状态、enablement 指引與清理

### 6.1 保留在集群的资源（依任务「验证后保留」）

| 资源 | 状态 | 用途 |
|---|---|---|
| helm release `fb-test`（REVISION 4 deployed） | 保留 | GNP 的 lifecycle owner |
| GNP `t-fb-test-deny`（crd.projectcalico.org/v1） | **保留、active** | 1.19a 租户 deny-out 政策本体 |
| ns `t-fb-test`＋quota／LimitRange／NP | 保留 | chart 全資源結構 |
| ns `fb-ctl-net`＋fb-server／fb-client | 保留 | live 複验探针（GNP 对其 enforcement 持续生效） |

Live 複验指令（任何人可重跑，预期 :25 timeout、IMDS timeout、8080／DNS 通）：

```
kubectl exec fb-client -n fb-ctl-net -- sh -c \
  'wget -T 5 -q -O /dev/null http://10.42.1.23:25/ ; echo rc=$?'
kubectl exec fb-client -n fb-ctl-net -- nslookup kubernetes.default.svc.cluster.local
```

### 6.2 其他集群／租户如何 enable（部署指引）

```
# canal 环境（本 lab，CRD 群組 crd.projectcalico.org/v1）：
helm install <release> hwyuan-charts/charts/tenant \
  --set tenant=<tenant-id> \
  --set calicoGlobalPolicy.apiGroup=crd.projectcalico.org/v1

# 标准 Calico 环境：不必设 apiGroup（預設即 projectcalico.org/v3）
```

注意事项（合 BZ／ED／本包）：
1. **apiGroup 决策规则**：部署前探测目标集群 `kubectl get crd globalnetworkpolicies.<group>`——存在 `crd.projectcalico.org`（rke2-canal）则注入 `crd.projectcalico.org/v1`；标准 Calico（Tigera）用預設 `projectcalico.org/v3`。硬编码任一方都会在一侧失败（CD 缺陷 A）。
2. **deniedNets 注入用 `--set-json`**（如 `--set-json 'calicoGlobalPolicy.deniedNets=["169.254.0.0/16","10.42.0.0/16"]'`）；勿用 `--set 'list[i]='`（BZ §5：首项渲染为 null、API 拒收）。
3. **felix 同步**：apply／delete 后等 ≥60–70s 再量测（BZ 37s／本包 71–79s 观察一致）。
4. LimitRange 现已可安全 enable（缺陷 B 修复，本包 REVISION 1 实证）；缺陷 C 未解前 t-* ns 内无法跑 workload（不阻碍 GNP 本体部署）。
5. 若平台另部署全域 GNP（1.19a 全域版），租户 chart 应设 `calicoGlobalPolicy.enabled=false` 避免重复（模板註解既有约定）。

### 6.3 清理指令（本包结束或不再需要时）

```
helm uninstall fb-test                      # 级联移除 GNP t-fb-test-deny＋ns t-fb-test
kubectl delete ns fb-ctl-net                # 移除对照 ns＋fb-server／fb-client
# 残留检查：kubectl get gnp; kubectl get ns | grep -E 't-fb|fb-ctl'; helm list -A | grep fb-test
```

## 7. 未解決事項

1. **真 Calico 集群未实测**：`projectcalico.org/v3` 路径仍只有算繪／unittest 验证（ED 未解事项 2 延续）；canal 侧（本包）已双重实测。
2. **deniedNets 注入 Pod／Service／VPC CIDR 的 variant 未测**（BZ Phase B 延续）：本包 deniedNets 仅预设 169.254.0.0/16；注入 10.42.0.0/16 等对可达目标的效果待补（用 `--set-json`）。
3. **Ingress 方向 GNP 未测**（BZ Phase C 延续）：本 GNP 仅 `types: [Egress]`；ingress deny 验证仍待。
4. **UDP 1900 echo 恢复未复验**：busybox `nc -u -lk` listener 不持久（§4.3）；如需干净证据，改用 while-loop listener 重跑 A/B。
5. **portal-api 侧 apiGroup 注入未实作**（ED 未解事项 1 延续）：本包以显式 `--set` 验证 chart 侧机制。
6. **缺陷 C（tenant-images REPLACE 佔位）未解**：ECR mirror 設定完成前，t-* ns 内无法运行任何 workload——租户 ns 的「部署后验证」类工作持续被挡。
7. **dedicated tier 集群实测**（CD §9 延续）：本包仅 shared tier；VAP dedicated 规则行为仍未证。

## 8. 檔案／清理確認

- 新增：`docs/WORKPKG-FB.md`（本档）、`lab/fb-probe.yaml`（探測清單：fb-ctl-net ns＋fb-server＋fb-client）。
- 未删除／未搬移任何既有檔案；chart 未改动（ED／缺陷 B 修复均为他人已完成之状态，本包仅验证）。
- 集群保留资源见 §6.1；无金鑰内容写入任何交付文件。
