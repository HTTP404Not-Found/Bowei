# GNP-TEST：1.19a GlobalNetworkPolicy 実測記錄（2026-12-16）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 工作包 BZ 实測記錄。环境：Lab RKE2 4 節點 v1.37.3+rke2r1，CNI＝rke2-canal
> （calico-node=`rancher/hardened-calico:v3.33.1-build20261130`＋kube-flannel=`rancher/hardened-flannel:v0.28.11-build20261126`）。
> KUBECONFIG=`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`（server `https://44.251.163.29:6443`）。
> 測試資源：僅 ns `gnp-bz-test`＋GNP `t-bz-probe-deny`／`gnp-bz-var-deny`（未成功建立）；未触碰其他 ns。
> 关联：`docs/WORKPKG-BZ.md`（結論）、`docs/WORKPKG-BX.md`（T4–T7 机制验证）、`docs/WORKPKG-AW.md` 問題 D（本包修訂对象）。

## 0. 前置檢查

```
$ kubectl get globalnetworkpolicies.crd.projectcalico.org
No resources found                      ← 集群无既有 GNP（1.19a 未部署全域版本）

$ kubectl get ns -L platform.hwyuan.uk/tenant
chart-bk-158   ...   bktest             ← 僅 BK 的 ns 有 tenant 標籤；無 bz-probe

$ kubectl get cm -n kube-system tenant-image-source-params -o yaml | grep ecr
  ecr-registry-host: REPLACE_ACCOUNT.dkr.ecr.REPLACE_REGION.amazonaws.com
```

- VAP `tenant-image-source` 的 validation 表示式含逃生門 `variables.ecrHost.contains('REPLACE')`，
  param 仍为佔位值（含 REPLACE）→ **带 tenant 標籤的 ns 可建立一般映像 pod**（AW 問題 B 的封鎖現已解除）。
  実測佐証：bz-probe pod（busybox:1.36）在带 `platform.hwyuan.uk/tenant=bz-probe` 標籤的 ns 成功建立。
- Calico CRD 群組（重要）：

```
$ kubectl get crd globalnetworkpolicies.crd.projectcalico.org \
    -o jsonpath='group={.spec.group} names={.spec.names.kind}/{.spec.names.plural} versions=...'
group=crd.projectcalico.org names=GlobalNetworkPolicy/globalnetworkpolicies versions=v1(served=true)
$ kubectl get crd globalnetworkpolicies.crd.projectcalico.org -o jsonpath='{.metadata.labels}'
{"app.kubernetes.io/managed-by":"Helm"}     ← canal chart 自帶；creationTimestamp 2026-12-15T19:31:26Z
```

即本集群的 Calico CRD 服務於 **`crd.projectcalico.org/v1`**，而非標準 Calico 的 `projectcalico.org/v3`。
WORKPKG-BX 的 T4–T7 亦使用 `crd.projectcalico.org/v1`（見 lab/CNI-TEST.md）。

## 1. 模板算繪（helm template）與 apiVersion 適配

chart 位置：`hwyuan-charts/charts/tenant/templates/globalnetworkpolicy.yaml`。

```
$ cd hwyuan-charts/charts/tenant
$ helm template gnp-bz-release . --set tenant=bz-probe -s templates/globalnetworkpolicy.yaml
```

算繪重點（完整輸出见 docs/WORKPKG-BZ.md §3）：
- `metadata.name: t-bz-probe-deny`（＝tenant.name＋`-deny`）
- `spec.order: 100`、`spec.types: [Egress]`
- `spec.namespaceSelector: "platform.hwyuan.uk/tenant == 'bz-probe'"`（模板【推定】欄位的語法実測 point）
- egress rules：Deny nets `169.254.0.0/16` → Deny TCP ports 25/465/587 → Deny UDP ports 19/123/137/138/1900/5353/11211 → Allow（基準）

### 1.1 第一次 apply 失败（apiVersion 不匹配）

```
$ kubectl apply -f gnp-faithful.yaml        # apiVersion: projectcalico.org/v3（chart 原样）
error: resource mapping not found for name: "t-bz-probe-deny" namespace: ""
  from "gnp-faithful.yaml": no matches for kind "GlobalNetworkPolicy" in version "projectcalico.org/v3"
ensure CRDs are installed first
```

→ **chart 模板的 `projectcalico.org/v3` 与本集群 CRD 群組 `crd.projectcalico.org/v1` 不匹配**。
此为 1.19a 模板套到 lab 集群的第一個実测障碍（模板自身註解已預示「namespaceSelector 欄位與表示式語法需以 kubectl 実測」，apiVersion  likewise）。
適配（可測版本）：僅改 apiVersion 一行，其余欄位不动：

```
$ sed 's|apiVersion: projectcalico.org/v3|apiVersion: crd.projectcalico.org/v1|' gnp-faithful.yaml > gnp-faithful-lab.yaml
```

## 2. Probe pods

```yaml
# bz-server：nc -lk -e 回應脚本，TCP listeners 25/465/587/8080；另加 UDP listener 1900
# bz-client：busybox sleep，用 wget（真实 exit code＋elapsed）与 nc -u 探測
```

```
$ kubectl -n gnp-bz-test get pod -o wide
bz-client   1/1  Running  10.42.1.220  ip-172-31-0-41
bz-server   1/1  Running  10.42.1.219  ip-172-31-0-41     ← 两 pod 同节点（同节点 egress 亦经 felix iptables，enforcement 仍适用）

$ kubectl -n gnp-bz-test exec bz-server -- sh -c 'for p in 25 465 587 8080; do wget -T 3 -q -O /dev/null http://127.0.0.1:$p/ && echo "port $p: OK"; done'
port 25: OK / port 465: OK / port 587: OK / port 8080: OK   ← listener 自测全通过
```

busybox nc 能力确认：支援 `-e PROG`、`-lk`（persistent server）、`-u`（UDP mode）→ UDP deny 可行为实测。

## 3. Baseline（无 GNP，t≈06:56Z）

```
P1-allow-port-8080: REACHABLE elapsed=0s
P2-smtp-25:         REACHABLE elapsed=0s      ← port 25 原本可达（关键对照前提）
P3-smtp-465:        REACHABLE elapsed=0s
P4-IMDS:            BLOCKED/FAIL(rc=1) elapsed=0s   ← 快速失败（非 timeout；印证 AW「无 GNP 时 IMDS 已不可达」）
P5-DNS-nslookup:    REACHABLE elapsed=0s
udp-1900 baseline:  [PING]                    ← UDP echo listener 有回应
```

**方法论**（沿用 BX 教训）：`wget -T 5 -q -O /dev/null URL; rc=$?` 取真实 exit code，不用 pipe 掩盖；
并以 elapsed 区分三种形态：`0s＋rc=0`＝REACHABLE、`5s timeout`＝封包被 DROP（policy/enforcement 形态）、`0s＋rc=1`＝快速失败（refused/unreachable，非 DROP）。

## 4. Faithful GNP apply 与 enforcement 结果

```
$ kubectl apply -f gnp-faithful-lab.yaml      # t0 = 2026-12-16T06:59:57Z
globalnetworkpolicy.crd.projectcalico.org/t-bz-probe-deny created
$ kubectl get globalnetworkpolicies.crd.projectcalico.org
NAME              AGE
t-bz-probe-deny   1s
```

felix 同步时序：t+37s（07:00:34Z）首次 probe 即已 BLOCKED（BX 曾观察 15s 未生效；`FELIX_IPTABLESREFRESHINTERVAL=60`）。
**本包等待 ≥65s 后量测全套**（保守做法维持）：

```
# t0=06:59:57Z；full suite @ 07:01:10Z（t+73s）
P1-allow-tcp8080:  REACHABLE elapsed=0s        ← Allow 基準規則生效（未匹配流量放行）
P2-deny-tcp25:     BLOCKED/FAIL(rc=1) elapsed=5s   ← TCP 25 deny 生效（baseline 为 REACHABLE 0s）
P3-deny-tcp465:    BLOCKED/FAIL(rc=1) elapsed=5s   ← TCP 465 deny 生效
P3b-deny-tcp587:   BLOCKED/FAIL(rc=1) elapsed=5s   ← TCP 587 deny 生效
P4-imds:           BLOCKED/FAIL(rc=1) elapsed=5s   ← IMDS：形态从 baseline 快速失败(0s)变为 DROP timeout(5s)
P6-deny-udp1900:   BLOCKED-no-echo             ← UDP 1900（放大埠清单内）deny 生效（baseline 有 PING echo）
P5-allow-DNS:      REACHABLE                   ← DNS（UDP/TCP 53，不在 deny 清单）经 Allow 基準放行
```

### 4.1 IMDS 可区分性（部分 resolving BX/AW 的「不可区分」问题）

- 无 GNP：`wget http://169.254.169.254/` → rc=1、**0s 快速失败**（节点层/IMDS 本身拒绝，非 DROP）。
- 有 GNP（deny 169.254.0.0/16）：rc=1、**5s timeout**（封包被 felix DROP 的形态）。
- 形态差异（fast-fail ↔ timeout）是 GNP net-deny 生效的可区分信号；但因 IMDS baseline 本就拒绝，
  「GNP 对 IMDS 的净拦截」仍无法用 200-OK 类正向对照直接验证【不確定】。delete GNP 后应回到 0s 快速失败（待 API 恢复后补验）。

### 4.2 namespaceSelector 表示式語法验证

模板【推定】的 `namespaceSelector: "platform.hwyuan.uk/tenant == 'bz-probe'"`（含斜线/点标签键＋单引号值）：
API 接受（create 成功）且 **felix 实际选中了 gnp-bz-test ns 的 pod 并 enforcement**（P2/P3/P6 由 REACHABLE→BLOCKED 即选中证据）。
→ 语法在 canal 3.33.1（felix）实测可用；标准 Calico 预期同样可用【推定：未在真 Calico 上跑】。

## 5. Phase B（deniedNets 注入 Pod CIDR variant）— 待处理

目的：模拟 portal-api 注入 `10.42.0.0/16`（模板 values 中注释预留项），验证 net-based deny 对可达目标生效。

```
$ helm template ... --set 'calicoGlobalPolicy.deniedNets[1]=10.42.0.0/16' ...   # t0 = 07:02:24Z
（渲染结果 nets 首项为 null）
$ kubectl apply -f gnp-variant-lab.yaml
The GlobalNetworkPolicy "gnp-bz-var-deny" is invalid:
* spec.egress[0].destination.nets[0]: Invalid value: "null": ... must be of type string: "null"
```

- **坑（helm --set 列表索引注入）**：`--set 'list[1]=value'` 在此 chart 的渲染下使首项变 null。
  后续注入应改用 `--set-json 'calicoGlobalPolicy.deniedNets=["169.254.0.0/16","10.42.0.0/16"]'`。
  此为注入方式问题，非模板 bug（模板 range 本身正确）。
- variant 未建立成功；随后 **API server 不可达**（见 §7），Phase B 重跑与清理待 API 恢复。

## 6. Phase C（ingress deny 测试 GNP）— 待处理

计划：手写 test-only GNP（`types: [Ingress]`、同 namespaceSelector、Deny TCP 8080＋Allow 基準），
验证 ingress 方向 enforcement 与 allow 基准（对照 BX T5/T6）。因 API 不可达未执行。

## 7. API server 不可达事件（环境层，非本包操作所致）

```
07:03:30Z  kubectl exec → error: unable to upgrade connection: error dialing backend: dial tcp 127.0.0.1:9345: connection refused
07:04Z+    kubectl get nodes → Unable to connect to the server: dial tcp 44.251.163.29:6443: i/o timeout
07:06Z     TCP 探测：44.251.163.29:6443 CLOSED/FILTERED（curl http_code=000）
```

- 同期其他子代理在跑（bs-restore-*、chart-bk-158 Terminating、system-upgrade、velero 等 ns 活跃），
  集群处于并发操作状态；CP 端点 TCP 层封闭超出本包处置范围。
- 重试：07:06:34Z–07:18:31Z 共 12 次全失败；07:18:36Z 确认仍 DOWN 后结束重试（背景迴圈已 kill）。
- 恢复后须补：Phase B、Phase C、ns 清理（移交，见 §8）。

## 8. 清理状态（截至本文件撰写时）

| 资源 | 状态 |
|---|---|
| GNP `t-bz-probe-deny` | **已删**（07:02:24Z，Phase B 前删除；`kubectl get gnp` 确认 No resources found） |
| GNP `gnp-bz-var-deny` | 未建立（apply 验证失败） |
| ns `gnp-bz-test`＋bz-server/bz-client/bz-probe | **仍在**（待 API 恢复后 `kubectl delete ns gnp-bz-test`） |
| 其他 ns／资源 | 未触碰 |

⚠️ 待处理：ns `gnp-bz-test` 清理（含 3 个 pod）。若 API 长时间不恢复，移交 parent/后续工作包执行：
`kubectl delete ns gnp-bz-test`（pod 无 finalizer  blockers 预期，直接删除即可）。