# WORKPKG-LL：1.19a／1.15 NP 補測 ＋ GNP egress 封 IMDS（Kata Pod）實測

- **日期**：2026-12-16（CST）
- **執行**：LL 工作包 agent
- **集群**：Lab RKE2 `v1.37.3+rke2r1`，CNI=`rke2-canal`（Calico CRD `crd.projectcalico.org/v1`），containerd `2.3.7-k3s1`
- **KUBECONFIG**：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`
- **任務來源**：`docs/WORKPKG-JU.md` §四.2 —— 1.15②（K8s NP 未單獨實測）與 1.15③（IMDS 政策層封鎖未驗證）缺口；IMDS 可達性基准见 `docs/WORKPKG-HY.md` §2.3（Kata IMDSv2 可達）、正式版 GNP 五項 DoD 见 `docs/WORKPKG-HN.md`（1.19a 5/5 PASS，runc Pod）。
- **範圍限制**：只新增本文件；未修改、未刪除、未搬移任何既有檔案或集群資源（探測資源保留為證據，§10 清理指令不執行）。

---

## §1 結論速覽（DoD 判定）

| # | 問題 | 判定 | 關鍵證據 |
|---|------|------|----------|
| 1 | K8s NP 單獨生效？ | **部分生效**：ingress 隔離**有效**；egress **擋不了 IMDS** | R1[3] 跨 ns ingress timeout（封鎖）；R1[1] IMDS 仍 401（可達） |
| 2 | 正式版 GNP egress 封 `169.254.169.254` 對 **Kata Pod** 生效？ | **生效（PASS）** | R2[1] wget timeout；R2[5] `nc -z` rc=1（TCP 層 DROP）；R2[2] DNS 不受影響 |
| 3 | GNP 效應範圍是否精確（只影響租戶 ns）？ | **是** | 對照組：非租戶 ns `ll-probe-client` 的 ll-client → IMDS 仍 401 可達 |
| 4 | 1.15 可否升「完成」？ | **可**（②③ 補齊，① JU 已驗）；建議矩陣由上層统一套用 | 本文件 §5、§6 |

**核心結論**：JU 的判斷正確——`tenant-baseline` NP 的 egress 含 `0.0.0.0/0`，NP 單獨**無法**封鎖 IMDS；IMDS 封鎖必须依赖 Calico GNP 的 `Deny 169.254.0.0/16` 規則，且該規則在 **Kata Pod**（VM 來賓）上同样在 host 端 netfilter 生效（與 runtime 無關）。NP 單獨的價值在 **ingress 租戶隔離**。

---

## §2 測試設計（A/B/C 三輪對照）

同一個 Kata Pod（`ll-probe`）留在租户 ns `t-ll-test`，用 helm 逐輪切換政策，每輪等 ≥100s 讓 Felix 同步後量測：

| 輪次 | 政策狀態 | helm 設定 |
|------|----------|-----------|
| R0 | 完全無政策（基准） | `networkPolicy.enabled=false` `calicoGlobalPolicy.enabled=false` |
| R1 | **僅 K8s NP** | `networkPolicy.enabled=true` `calicoGlobalPolicy.enabled=false` |
| R2 | **NP＋正式版 GNP** | 两者 enabled，`deniedNets={169.254.0.0/16,10.42.0.0/16,10.43.0.0/16}` |

探測矩陣（每輪 4–5 項）：
1. `ll-probe`(Kata) → `http://169.254.169.254/latest/meta-data/instance-id`（IMDS）
2. `ll-probe`(Kata) → DNS FQDN `kubernetes.default.svc.cluster.local`
3. `ll-client`(他 ns) → `http://10.42.2.211/`（ll-probe pod IP，跨 ns ingress）
4. `ll-probe`(Kata) → `http://127.0.0.1/`（自身 httpd，活性對照）
5. （R2 加測）`ll-probe`(Kata) → `nc -w 6 -z 169.254.169.254 80`（TCP 層複核）
6. （R2 對照）`ll-client` → IMDS（驗證 GNP 效應範圍）

**判定基准**：有 HTTP 回應（含 401）＝可達；`download timed out`／`nc rc=1`＝被封鎖。401 是 IMDSv2  enforcement 的正常回應（無 token 的 GET），代表**網路層可達**（與 HY 的 IMDSv1 401 判讀一致）。

---

## §3 測試資源（LL 自建，全部保留為證據）

| 資源 | 位置 | 說明 |
|------|------|------|
| ns `t-ll-test` | helm release `ll-test`（REV 3，`tenant-0.1.0`，2026-12-16 18:39:50 +0800 deployed） | 租戶 ns，標籤 `platform.hwyuan.uk/tenant=ll-test`、`tier=shared` |
| pod `ll-probe` | t-ll-test，**10.42.2.211 @ ip-172-31-6-23（KVM 節點）**，`runtimeClassName: kata`，1/1 Running | 單一 Kata Pod 兼任 server（`busybox httpd -f -p 80 -h /tmp/www`，首页 `ll-probe-ok`）與探測主體 |
| svc `ll-svc` | t-ll-test，ClusterIP 10.43.173.154:80，selector `app=ll-probe` | 拓撲备用 |
| ns `ll-probe-client` | 一般 ns（**無**租户标签 → 不受租戶 VAP／GNP 管轄） | 跨 ns ingress 探測＋GNP 效應範圍對照 |
| pod `ll-client` | ll-probe-client，10.42.1.168 @ ip-172-31-0-41，runc，1/1 Running | 探測 client |
| secret `ecr-pull` | t-ll-test、ll-probe-client（自 t-hf-test 複製，内容 **[REDACTED]**，不記錄） | ECR mirror 拉取凭證 |
| GNP `t-ll-test-deny` | cluster-scoped，`crd.projectcalico.org/v1` | 正式版租户 GNP（§6） |
| NP `tenant-baseline` | t-ll-test | 正式版租户 NP（§6） |

探測映像（唯一可用，busybox 基底）：`175827184138.dkr.ecr.us-west-2.amazonaws.com/docker-hub/library-nginx@sha256:b7f3d86d6e84fc17718c48bcde1450807faa2d56704205c697b4bd5df7b9e29f`（有 `sh`/`wget`/`nc`/`nslookup`；無 `curl`/`python3`）。

**Kata runtime 证据**（ll-probe）：
- `spec.runtimeClassName: kata`，排於 KVM 節點 `ip-172-31-6-23`（`i-0eacd984ee9376403`，m8i.large，集群唯一有 `/dev/kvm`）
- _guest 內_ `/proc/cmdline`：`reboot=k panic=1 systemd.unit=kata-containers.target … root=PARTUUID=98475355-01 rootflags=ro rootfstype=erofs rootwait agent.c…`（Kata guest kernel＋kata agent 特征）
- guest CPU：`Intel(R) Xeon(R) 6975P-C`（host passthrough）
- 反面证据：同 manifest 排到非 KVM 節點 `ip-172-31-0-41` 時 sandbox 失敗：`FailedCreatePodSandBox … timed out waiting for QMP ready: qmp.sock, Connection refused`（無 KVM → qemu 起不来）→ 印證 Kata 只在 KVM 節點可运行，且该失敗路徑本身即为 qemu/kata VM boot 路徑的佐證。

---

## §4 實測結果（原始輸出）

### R0：完全無政策（基准，helm REV1）

政策状态：`kubectl get networkpolicy -n t-ll-test` → `No resources found in t-ll-test namespace.`；GNP 含 `ll-test` 者 0 筆。

| 探測 | 輸出 | 判定 |
|------|------|------|
| ll-probe(Kata)→IMDS | `wget: server returned error: HTTP/1.1 401 Unauthorized` rc=1 | **可達** |
| ll-probe(Kata)→DNS FQDN | `Server: 10.43.0.10 / Address: 10.43.0.10:53` | OK |
| ll-probe(Kata)→SELF | `ll-probe-ok` rc=0 | OK |
| ll-client(他 ns)→10.42.2.211:80 | `ll-probe-ok` rc=0 | **ingress 开放**（無政策） |
| ll-client→IMDS | 401 rc=1 | 可達 |

### R1：僅 K8s NP（helm REV2；NP `tenant-baseline` 建立、GNP 0 筆；等 100s）

| # | 探測 | 輸出 | 判定 |
|---|------|------|------|
| 1 | ll-probe(Kata)→IMDS | `wget: server returned error: HTTP/1.1 401 Unauthorized` rc=1 | **仍可達 → NP 單獨擋不了 IMDS** |
| 2 | ll-probe(Kata)→DNS FQDN | `Server: 10.43.0.10 / Address: 10.43.0.10:53` | OK（NP 允許 DNS egress） |
| 3 | ll-client(他 ns)→ll-probe:80 | `wget: download timed out` rc=1 | **封鎖 → NP ingress 隔離生效** |
| 4 | ll-probe(Kata)→SELF | `ll-probe-ok` rc=0 | OK |

### R2：NP＋正式版 GNP（helm REV3 @ 18:39:50；GNP `t-ll-test-deny` 建立；等 100s）

| # | 探測 | 輸出 | 判定 |
|---|------|------|------|
| 1 | ll-probe(Kata)→IMDS | `wget: download timed out` rc=1 | **封鎖（HTTP 層）** |
| 2 | ll-probe(Kata)→DNS FQDN | `Server: 10.43.0.10 / Address: 10.43.0.10:53` | OK（GNP 首條 Allow DNS 53 生效） |
| 3 | ll-client(他 ns)→ll-probe:80 | `wget: download timed out` rc=1 | 封鎖（NP ingress 持續） |
| 4 | ll-probe(Kata)→SELF | `ll-probe-ok` rc=0 | OK（Pod 活性，非誤報） |
| 5 | ll-probe(Kata)→`nc -w 6 -z 169.254.169.254 80` | rc=1（無輸出） | **封鎖（TCP 層 DROP，雙重印證）** |
| 對照 | ll-client(非租户 ns)→IMDS | 401 rc=1 | **仍可達 → GNP 只效應租户 ns，範圍精確** |

### 因果鏈

R1（僅 NP）IMDS 401 可達 → R2（NP＋GNP）IMDS timeout：唯一變因是 GNP 的 `Deny nets: 169.254.0.0/16`（NP 的 egress `0.0.0.0/0` 两轮相同）→ **封鎖由 GNP 造成，且在 Kata Pod 上生效**。

---

## §5 政策規格證據

### GNP `t-ll-test-deny`（`crd.projectcalico.org/v1`，egress，first-match）

```yaml
egress:
- action: Allow   # 1. DNS → kube-system
  destination: {namespaceSelector: "kubernetes.io/metadata.name == 'kube-system'", ports: [53], protocol: UDP}
- action: Allow   #    DNS TCP 同上
  destination: {namespaceSelector: "kubernetes.io/metadata.name == 'kube-system'", ports: [53], protocol: TCP}
- action: Deny    # 2. SMTP
  destination: {ports: [25, 465, 587], protocol: TCP}
- action: Deny    # 3. UDP 放大埠
  destination: {ports: [19, 123, 137, 138, 1900, 5353, 11211], protocol: UDP}
- action: Allow   # 4. 同租戶 ns
  destination: {namespaceSelector: "platform.hwyuan.uk/tenant == 'll-test'"}
- action: Deny    # 5. ★ IMDS／cluster CIDR 封鎖（本包验证對象）
  destination: {nets: [169.254.0.0/16, 10.42.0.0/16, 10.43.0.0/16]}
- action: Allow   # 6. 網際網路基准
```

### NP `tenant-baseline`（t-ll-test，K8s 原生）

```yaml
podSelector: {}
policyTypes: [Ingress, Egress]
egress:
- to: [{namespaceSelector: kube-system}]        ports: 53/UDP,53/TCP   # DNS
- to: [{podSelector: {}}]                                              # 同 ns
- to: [{ipBlock: {cidr: 0.0.0.0/0}}]                                   # ★ 全放行 → 擋不了 IMDS
ingress:
- from: [{podSelector: {}}]                                            # 同 ns
- from: [{namespaceSelector: {matchExpressions: [{key: kubernetes.io/metadata.name, operator: In, values: [traefik]}]}}]
```

→ NP egress 第三條 `0.0.0.0/0` 就是「NP 單獨擋不了 IMDS」的直接原因（R1[1] 實測印證）。

---

## §6 對 plan 條目映射

| 條目 | 原状态 | 本包後 |
|------|--------|--------|
| 1.15② NP 單獨實測 | ❌ 未測 | ✅ 完成：NP ingress 隔離有效（R1[3]）、NP egress 挡不了 IMDS（R1[1]，根因 `0.0.0.0/0`） |
| 1.15③ IMDS 政策層封鎖 | ❌ 可達（HY 無政策基准） | ✅ 完成：正式版 GNP `Deny 169.254.0.0/16` 對 **Kata Pod** DROP（R2[1][5]），DNS 不受影響（R2[2]） |
| 1.19a 正式版 tenant GNP | HN 已 5/5（runc） | ✅ 補上 Kata runtime 面向（本包），canal 上 runc＋Kata 双runtime 均验证 |
| 1.15 整体 | 🔶 部分 | 建議升「完成」（①JU、②③本包）；`STATUS-MATRIX.md` 变更由上層统一套用（本包未改任何既有檔案） |

---

## §7 踩坑與教訓（供後續工作包引用）

1. **KVM 節點排程容量是稀缺資源**：`ip-172-31-6-23` allocatable cpu 僅 2000m，且 scheduler view 會把 **Succeeded/Failed Pods 的 requests＋Kata overhead（250m/pod）** 一併計入（本包期間曾达 3035m，含 `descheduler` Job 3×500m 與 `img-ja-test` 3×300m 的已完成 Pod）→ Kata Pod `FailedScheduling: Insufficient cpu`。排查方法：逐 pod 加總 `requests + runtimeClass.overhead.podFixed.cpu`（含 terminated）。本包等待其他工作包的 terminated pods 释放後（non-terminal 降至 635m）才排入。**建議平台側建立 terminated-pod GC／清理 SOP**，否则後續所有 Kata 工作包都会受影响。
2. **Kata 只能在 KVM 節點跑**：排到無 `/dev/kvm` 的節點（如 `ip-172-31-0-41`）會 `FailedCreatePodSandBox: timed out waiting for QMP ready`（qemu 無法启动）。
3. **Kyverno `shared-pool-mutate-cel`** 会对租戶 Pod 注入 nodeSelector（`kata-deploy.katacontainers.io/default=true`、`katacontainers.io/kata-runtime=true`、`node-restriction.kubernetes.io/pool=shared`）→ 實際可排節點只剩 pool=shared 的 `0-41`／`6-23`；显式指定其他 hostname 会互斥导致 FailedScheduling。另observe 到背景掃描事件 `PolicyViolation … mutation is not applied` 与 `shared-pool-validate-cel: 租戶 Pod 不得設定 nodeName`（均為 kyverno-scan 事件、未阻擋排程；mutate 实际已套用）。
4. **ECR mirror 映像必须带 `imagePullSecrets: ecr-pull`**，漏掉会 `ImagePullBackOff: … no basic auth credentials`；且 `imagePullSecrets` 为不可变栏位，补救需 delete＋recreate pod。
5. **busybox `wget` 無 PUT** → 无法直接取 IMDSv2 token；但「GET 回 401」已证明網路层可達、「timeout／nc rc=1」证明封锁，判定不需 token。
6. **DNS 短名 `kubernetes.default` 会 NXDOMAIN**，探測必须用 FQDN `kubernetes.default.svc.cluster.local`。
7. helm 指令链中 `echo` 含未加引号的括号会让 bash eval 解析失败（HN 同款坑）；所有 echo 字串加引号。
8. 政策切换后必须等 **≥90–100s** Felix 同步再量測（沿用 HN 教訓），否则测到的是旧规则状态。

---

## §8 重現指令

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
cd /home/ubuntu/hwyuan

# 部署（R0 無政策）
helm install ll-test ./hwyuan-charts/charts/tenant \
  --set tenant=ll-test \
  --set networkPolicy.enabled=false \
  --set calicoGlobalPolicy.enabled=false \
  --set 'calicoGlobalPolicy.apiGroup=crd.projectcalico.org/v1' --wait --timeout 120s

# R1：僅 NP
helm upgrade ll-test ./hwyuan-charts/charts/tenant \
  --set tenant=ll-test --set networkPolicy.enabled=true \
  --set calicoGlobalPolicy.enabled=false \
  --set 'calicoGlobalPolicy.apiGroup=crd.projectcalico.org/v1' --wait --timeout 120s

# R2：NP＋正式版 GNP
helm upgrade ll-test ./hwyuan-charts/charts/tenant \
  --set tenant=ll-test --set networkPolicy.enabled=true \
  --set calicoGlobalPolicy.enabled=true \
  --set 'calicoGlobalPolicy.apiGroup=crd.projectcalico.org/v1' \
  --set 'calicoGlobalPolicy.deniedNets={169.254.0.0/16,10.42.0.0/16,10.43.0.0/16}' \
  --wait --timeout 120s

# 每輪等 ≥100s 後探測
kubectl exec ll-probe -n t-ll-test -- sh -c \
  "wget -q -O- -T 8 http://169.254.169.254/latest/meta-data/instance-id; echo rc=$?"
kubectl exec ll-probe -n t-ll-test -- sh -c "nc -w 6 -z 169.254.169.254 80; echo rc=$?"
kubectl exec ll-client -n ll-probe-client -- sh -c "wget -q -O- -T 6 http://10.42.2.211/; echo rc=$?"
```

探測 Pod／ns／secret 的 manifest 存於 `~/.hermes/profiles/mian/cache/scratch/ll-probe2.yaml`、`ll-client.yaml`（暫存檔，非 repo 資產）。

---

## §9 未解事項

1. **真 Calico（`projectcalico.org/v3`）未測**：本集群为 canal（`crd.projectcalico.org/v1`），沿袭 HN §7 的同一缺口；GNP 行为在真 Calico 上需另行验证。
2. **IMDSv2 token（PUT `/latest/api/token`）路徑未直接量測**：busybox wget 無 PUT；惟 TCP 層 DROP（`nc -z` rc=1）已覆盖 v1／v2 两条路徑的传输层，结论不受影响。
3. **GNP 第 6 條「Allow 網際網路」的外部可達性未測**（非本包 DoD；HN 已部分覆盖 egress 面向）。
4. **KVM 節點容量被并行工作包的 terminated pods 排挤**是环境性问题（§7.1），非本包可解；建议上層开工作包处理 terminated-pod GC。
5. Kyverno `shared-pool-mutate-cel` 的 `mutation is not applied` PolicyViolation 事件与实际已突变的矛盾（扫描时序问题）仅记录，未深究。

---

## §10 清理指令（**未執行**；探測資源保留為證據，沿用 HN 先例）

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
helm uninstall ll-test -n default          # 一併移除 NP/GNP/namespace 模板資源
kubectl delete ns t-ll-test ll-probe-client
# secret ecr-pull 随 ns 删除；ECR 凭證本体不受影响
```
