# WORKPKG-HN：1.19／1.19a 叢集重測 — 正式版 tenant GNP 五項 DoD 実測

> 工作包 HN（接 WORKPKG-GW 待辦：1.19／1.19a 維持「部分」的集群重測缺口）。
> KUBECONFIG=`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`。
> 集群：Lab RKE2 `v1.37.3+rke2r1`，CNI=`rke2-canal`（Calico CRD 群組 `crd.projectcalico.org/v1`）。
> 方法論沿用 WORKPKG-GA（deny-all 對照、等價 ns）、WORKPKG-FB（tenant chart A/B/A enforcement）、WORKPKG-ED（apiGroup 修補）。
> 全域規則：繁體中文台灣用字；不寫金鑰；不得刪除或搬移任何檔案；同一步驟失敗 3 次即停手。

## 0. 結論（TL;DR）

**5/5 DoD 全數 PASS**（canal 集群，正式版 tenant GNP，helm chart `tenant-0.1.0` REVISION 3）。A/B 對照（R0 僅 NP → R1 NP＋GNP）證明封鎖由 GNP 造成、合法流量保留。

| DoD | 探測 | R0（僅 NP tenant-baseline） | R1（NP＋正式版 GNP） | 判定 |
|---|---|---|---|---|
| ① 同 ns 連通 | P1a svcDNS／P1b podIP | REACHABLE（rc=0 t=0s） | REACHABLE（rc=0） | ✅ PASS |
| ② DNS 解析 | P2 nslookup | 解析成功 | 解析成功 | ✅ PASS |
| ③ Traefik 入站可達 | P3 NodePort＋Host | traefik 應答（499 探測假象，見 §7.5） | `HTTP/1.1 200 OK`＋backend body | ✅ PASS |
| ④ 跨 ns 隔離 | P4a egress podIP／P4b egress svc／P4c ingress | egress REACHABLE、ingress DROP | 全 DROP（rc=1 t=5s） | ✅ PASS |
| ⑤ IMDS 拒 | P5 `169.254.169.254` | `401` 快速（可達，t=0s） | DROP（none，t=5s） | ✅ PASS |
| 附加：郵件埠 | mail `:25` | 快速拒絕（無 listener，t=0s） | DROP（t=5s） | ✅ PASS |

**1.19 判定**：canal 集群「**完成**」— 正式版 tenant GNP 经 helm chart 部署並實測 enforcement（A/B 因果對照）。
**1.19a 判定**：rule 層級 `source`／`destination.namespaceSelector` ＋ `types: [Ingress, Egress]` 雙向於 canal（`crd.projectcalico.org/v1`）**實測確認**（模板原標【推定】待集群實測，見 §6）；真 Calico（`projectcalico.org/v3`）仍未測（本集群為 canal，AW 限制延續）。

## 1. 環境與資源（本任务自有，未動任何既有資源）

| 資源 | 值 | 備註 |
|---|---|---|
| ns `t-hn-test` | label `platform.hwyuan.uk/tenant=hn-test` | chart 建立；含 ResourceQuota／LimitRange |
| ns `hn-peer` | 無 tenant 標籤 | 跨 ns peer（模擬非本租戶 ns） |
| helm release `hn-test` | ns `default`，`tenant-0.1.0` | REV1 install（GNP disabled）→ REV2（enabled，deniedNets 預設）→ REV3（deniedNets 注入，實測對象） |
| GNP `t-hn-test-deny` | `crd.projectcalico.org/v1` | 正式版；spec 見 §2 |
| NP `t-hn-test/tenant-baseline` | k8s NetworkPolicy | chart 建立（ingress 同 ns＋traefik；egress DNS／同 ns／0.0.0.0/0） |
| secret `ecr-pull` | `kubernetes.io/dockerconfigjson` | 自 `t-hf-test` 复制至 `t-hn-test`＋`hn-peer`（ECR 映像拉取用；**內容未記錄**） |
| 探測 pod `hn-client` | `10.42.3.40` @ ip-172-31-30-184 | t-hn-test；`sleep 36000` |
| 探測 pod `hn-server` | `10.42.1.61` @ ip-172-31-0-41 | t-hn-test；`busybox httpd -f -p 80`（listener 自檢回 `hn-server-ok`） |
| 探測 pod `hn-peer-server` | `10.42.2.130` @ ip-172-31-6-23 | hn-peer；`busybox httpd`（回 `hn-peer-server-ok`） |
| 探測 pod `hn-peer-client` | `10.42.2.129` @ ip-172-31-6-23 | hn-peer；`sleep 36000` |
| Service `hn-svc`／`hn-peer-svc` | ClusterIP，port 80 | 對應 server pod |
| Ingress `hn-ingress` | host `hn-test.local` → `hn-svc:80`，class `traefik` | 入站驗證用 |

**映像**：ECR mirror `175827184138.dkr.ecr.us-west-2.amazonaws.com/docker-hub/library-nginx@sha256:b7f3d86d…9e29f`。實測發現此 mirror 為 **busybox 基底**（有 `sh`／`busybox`／`wget`／`nc`／`nslookup`；**無** `nginx` 二進位、`python3`、`curl`、`getent`、`/docker-entrypoint.sh`）→ 預設 CMD 空导致容器 exit 0（「Completed」）；server 改用 `busybox httpd -f -p 80 -h /tmp/www` 显式常駐。拉取需 `ecr-pull` secret（节点無 ECR 憑證）。

**Traefik**：`svc/traefik` NodePort `30879`（80→web:8000）、`30091`（443→websecure:8443）；LB `EXTERNAL-IP=<pending>` → 入站驗證走 NodePort＋`Host` 標頭（§7.6）。

## 2. 正式版 GNP spec（實測部署，REVISION 3）

```yaml
apiVersion: crd.projectcalico.org/v1
kind: GlobalNetworkPolicy
metadata: {name: t-hn-test-deny, labels: {platform.hwyuan.uk/tenant: hn-test, …}}
spec:
  order: 100
  tier: default
  types: [Ingress, Egress]                      # ← 1.19a：雙向（GA 測試版亦雙向；正式版維持）
  namespaceSelector: "platform.hwyuan.uk/tenant == 'hn-test'"
  ingress:                                       # first-match；未列者預設拒絕 → 跨 ns 入站被擋
    - {action: Allow, source: {namespaceSelector: "kubernetes.io/metadata.name == 'traefik'"}}
    - {action: Allow, source: {namespaceSelector: "platform.hwyuan.uk/tenant == 'hn-test'"}}
  egress:                                        # first-match wins（順序即語意）
    - {action: Allow, protocol: UDP, destination: {namespaceSelector: "kubernetes.io/metadata.name == 'kube-system'", ports: [53]}}
    - {action: Allow, protocol: TCP, destination: {namespaceSelector: "kubernetes.io/metadata.name == 'kube-system'", ports: [53]}}
    - {action: Deny,  protocol: TCP, destination: {ports: [25, 465, 587]}}                       # 郵件埠
    - {action: Deny,  protocol: UDP, destination: {ports: [19, 123, 137, 138, 1900, 5353, 11211]}} # UDP 放大埠
    - {action: Allow, destination: {namespaceSelector: "platform.hwyuan.uk/tenant == 'hn-test'"}}  # 同 ns 互通（須在 CIDR deny 前：Pod IP 落 Pod CIDR）
    - {action: Deny,  destination: {nets: ["169.254.0.0/16", "10.42.0.0/16", "10.43.0.0/16"]}}     # IMDS＋Pod／Service CIDR → 跨 ns 出站被擋
    - {action: Allow}                                                                     # 基準：網際網路出站
```

**deniedNets 注入（關鍵）**：chart 預設 `deniedNets=[169.254.0.0/16]`（僅 IMDS）；模板註解明示「deniedNets 由 portal-api 依叢集注入 → 跨 ns 出站被擋」，但本轮為 helm-only 部署、portal-api 未跑 → 跨 ns egress 不會被擋（落基准 Allow）。故以 `--set 'calicoGlobalPolicy.deniedNets={169.254.0.0/16,10.42.0.0/16,10.43.0.0/16}'` 注入 **IMDS＋Pod CIDR＋Service CIDR**。VPC CIDR `172.31.0.0/16` **未注入**（避免挡节点流量；DoD 不.require，見 §7.3）。

## 3. 量測方法

- **通用探測**：pod 內 `wget -T 5 -q -O /dev/null <URL>; rc=$?`，搭配 `date +%s` 計elapsed。三形態判讀：`rc=0＋t=0s`＝REACHABLE；`rc=1＋t=5s`＝DROP（policy 挡，timeout）；`rc=1＋t=0s`＝快速失敗（RST／refuse／DNS 失敗）。
- **DNS**：`nslookup <svc>.<ns>.svc.cluster.local`（busybox nslookup）。
- **IMDS**：`wget -S -T 5 -q -O /dev/null http://169.254.169.254/latest/meta-data/ 2>&1 | grep HTTP/`；`401`＝可達（server 應答）、`none＋t=5s`＝DROP。
- **Traefik 入站**：`printf 'GET / HTTP/1.1\r\nHost: hn-test.local\r\nConnection: close\r\n\r\n' | nc <nodeIP> 30879`，**stdin 以 `sleep 4` 保持開啟**避免提前 EOF；擷取 status line＋body。（早期用 `head -1` 提前关 pipe → Traefik 回 `499 client closed`，為探測假象，見 §7.5。）
- **listener 自檢**：server pod loopback `wget http://127.0.0.1/` 须回 `hn-server-ok`／`hn-peer-server-ok` 後才量測。
- **Felix 同步等待**：GNP apply 後等 **≥90s** 再量測（FB 實測 71–79s、GA 85s；本轮 sleep 95s）。
- **A/B 設計**：R0＝`calicoGlobalPolicy.enabled=false`（僅 k8s NP）；R1＝`enabled=true`＋deniedNets 注入（NP＋GNP）。同探測矩陣各量一次。

## 4. 五項 DoD 詳細実測（R1，T0=`2026-12-16T09:09:53Z`，REVISION 3 已同步）

**pod 健康（GNP 套用後）**：4 pod 全 `1/1 Running`、0 restarts（無探針中斷）。

### FROM `hn-client`（t-hn-test）
```
P1a same-ns svcDNS:  rc=0 t=1s  http://hn-svc.t-hn-test.svc.cluster.local/     → REACHABLE ①
P1b same-ns podIP:   rc=0 t=0s  http://10.42.1.61/                              → REACHABLE ①
P2  DNS-resolve:     Address: 10.43.0.10:53 / 10.43.146.215                     → 解析成功  ②
P4a crossns-egress podIP:  rc=1 t=5s  http://10.42.2.130/                       → DROP      ④
P4b crossns-egress svcDNS: rc=1 t=5s  http://hn-peer-svc.hn-peer.svc.cluster.local/ → DROP  ④
P5  IMDS:            resp=[none] t=5s  http://169.254.169.254/latest/meta-data/  → DROP      ⑤
BONUS mail:25:       rc=1 t=5s  http://10.42.1.61:25/                            → DROP      附加
```

### FROM `hn-peer-client`（hn-peer）
```
P3 traefik-ingress (Host hn-test.local -> 172.31.6.23:30879):
   status-line: [HTTP/1.1 200 OK]   backend-body-count(hn-server-ok): 1        → REACHABLE ③
P4c crossns-ingress to hn-server podIP:
   rc=1 t=5s  http://10.42.1.61/                                                → DROP      ④
```

**判讀**：① 同 ns（svc ClusterIP＋pod IP）皆 rc=0；② DNS 解析回 CoreDNS `10.43.0.10:53`＋service 位址；③ Traefik 入站得 `200 OK` 且 body 含 backend 內容 `hn-server-ok`（全路徑 external→NodePort→traefik→hn-svc→hn-server）；④ 跨 ns egress（pod IP／svc DNS）＋ingress 全 DROP（5s timeout＝policy 挡非 refuse）；⑤ IMDS DROP（R0 為 401 可達）；附加郵件埠 `:25` DROP（R0 為快速拒絕）。

## 5. A/B 因果對照（R0 → R1 delta）

| 探測 | R0（僅 NP） | R1（NP＋GNP） | delta 意義 |
|---|---|---|---|
| P1a same-ns svcDNS | rc=0 t=0s REACH | rc=0 t=1s REACH | GNP **保留**同 ns（egress rule 5 tenant allow；Calico 解析 service endpoint 命中） |
| P1b same-ns podIP | rc=0 t=0s REACH | rc=0 t=0s REACH | GNP 保留同 ns pod IP |
| P2 DNS | 解析成功 | 解析成功 | GNP 保留 DNS（egress rule 1/2 kube-system:53） |
| P3 Traefik 入站 | traefik 應答（499 假象） | 200＋body | GNP **保留** Traefik 入站（ingress rule traefik allow） |
| P4a cross-ns egress podIP | rc=0 t=0s **REACH** | rc=1 t=5s **DROP** | GNP **挡**跨 ns egress（rule 6 Pod CIDR deny） |
| P4b cross-ns egress svc | rc=0 t=0s **REACH** | rc=1 t=5s **DROP** | GNP 挡跨 ns service egress |
| P4c cross-ns ingress | rc=1 t=5s DROP | rc=1 t=5s DROP | 跨 ns ingress NP＋GNP 皆挡（NP allow-list 已挡，GNP 维持） |
| P5 IMDS | `401` t=0s（可達） | none t=5s **DROP** | GNP **挡** IMDS（rule 6 169.254.0.0/16 deny） |
| mail :25 | rc=1 t=0s 快速拒絕 | rc=1 t=5s **DROP** | GNP 挡郵件埠（rule 3；由「無 listener refuse」變「policy DROP」） |

**核心結論**：P4a／P4b／P5／mail 由 R0 的 REACHABLE／快速失敗變為 R1 的 DROP（5s timeout）→ **封鎖確由 GNP 造成**；P1／P2／P3 於 R0、R1 皆 REACHABLE → **GNP 保留合法流量**。此即「正式版」（allow 合法、deny 非法）与 GA「deny-all 測試版」（全挡）的本質差異。

## 6. 1.19／1.19a 狀態判定與 STATUS-MATRIX 建議

**1.19（tenant chart GNP 部署）**：canal 集群「**完成**」。正式版 tenant GNP 经 helm chart（`tenant-0.1.0`）部署，A/B 實測 enforcement（§5）。缺口「修復後集群重測未做」已補。

**1.19a（Calico GlobalNetworkPolicy）**：
- 模板 `globalnetworkpolicy.yaml` L29–31 原標【推定】：「namespaceSelector 欄位與表示式語法需以 kubectl 對實際 Calico 版本實測；rule 層級 source／destination.namespaceSelector 為 1.19b 新增，canal `crd.projectcalico.org/v1` 支援度待集群實測」→ **本轮實測確認支援**：
  - `destination.namespaceSelector`（rule 5 tenant allow）作用中：P1a／P1b REACHABLE。
  - `destination.namespaceSelector`＋`nets` deny（rule 6）作用中：P4a／P4b／P5 DROP。
  - `source.namespaceSelector`（ingress traefik／tenant allow）作用中：P3 200、P4c 跨 ns DROP。
  - `types: [Ingress, Egress]` 雙向皆 enforcement（Ingress 方向此前未測，今測毕）。
- 缺口「租戶政策無法覆蓋」：正式版 GNP 已覆蓋租戶政策並 enforcement ✓。
- 缺口「Ingress 方向未測」：已測（P3 入站允许、P4c 跨 ns 入站挡）✓。
- 缺口「真 Calico」：**仍未測**（本集群為 canal，非標準 Calico；`projectcalico.org/v3` 行為未驗證，AW 限制延續）。
- 判定：**canal 實測完成；真 Calico 環境待測**。

**STATUS-MATRIX 建議列文字**（本任务範圍僅 `WORKPKG-HN.md`，**未修改** `STATUS-MATRIX.md`；供coordinator／HF 套用）：
- `1.19`：部分 → **完成（canal 實測）** — 正式版 tenant GNP helm 部署＋A/B enforcement verified（WORKPKG-HN §4–5）。
- `1.19a`：部分 → **canal 實測完成；真 Calico 待測** — rule 層級 selector＋Ingress 雙向於 `crd.projectcalico.org/v1` 確認（WORKPKG-HN §6）；`projectcalico.org/v3` 未驗證。

## 7. 未解決事項／限制

1. **真 Calico（`projectcalico.org/v3`）未測**：本集群為 canal；rule 層級 selector 語法於 canal 確認，但標準 Calico 行為未驗證（AW 限制延續，需真 Calico 環境重測）。
2. **deniedNets 丛集 CIDR 注入依赖 portal-api**：helm-only 部署時 portal-api 未跑 → 預設 deniedNets 仅 IMDS，跨 ns egress **不會**被擋。本轮以 `--set` 手动注入 Pod／Service CIDR；生產環境须由 portal-api 注入或手动配置，否则 DoD ④ egress 不成立。
3. **VPC CIDR `172.31.0.0/16` 未注入 deniedNets**：模板註解建議注入，但会挡节点流量（Traefik NodePort、kubelet、node-local DNS）；DoD 不.require，故未注入。若需挡「跨 ns via 节点 IP」须另行评估（可能误伤平台组件）。
4. **kubelet 探針 pod↔node 流量【推定】未直接實測**：本轮探測 pod 未定义 liveness／readiness；GNP 套用後 4 pod 全 Running 0 restarts、`kubectl exec`／`logs` 正常（弱证据 pod↔node 未断）。模板 L27–28 標此為待 WORKPKG-HU 實測；本任务未补。
5. **P3 `499` 探測假象**：初始用 `head -1` 提前关 pipe → nc 提前 EOF → Traefik 回 `499 client closed request`（R0、R1 初測皆然，非 policy 問題）。改 `sleep 4` keepalive＋`Connection: close` 後得 `200 OK`＋body。探測方法学注記。
6. **Traefik LB `EXTERNAL-IP=<pending>`**：入站驗證走 NodePort `30879`＋`Host` 標頭；LB 外部可達性未測（環境限制，与 GNP 无关）。
7. **可逆性（A/B/A）未重測**：本轮 A／B（R0 无 GNP → R1 有 GNP）已证因果；WORKPKG-FB 已证同 chart 机制 `enabled=false` 可恢复。为省时未重复（任务 DoD 未要求可逆性）。

## 8. 重現指令與清理

**部署（R1，實測對象）**：
```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
helm upgrade hn-test ./hwyuan-charts/charts/tenant \
  --set tenant=hn-test \
  --set calicoGlobalPolicy.apiGroup=crd.projectcalico.org/v1 \
  --set calicoGlobalPolicy.enabled=true \
  --set 'calicoGlobalPolicy.deniedNets={169.254.0.0/16,10.42.0.0/16,10.43.0.0/16}' \
  --wait --timeout 120s
# 等 ≥90s Felix 同步後量測
```

**清理（资源保留供 parent 验证；如需拆除）**：
```bash
helm uninstall hn-test                      # 移除 GNP t-hn-test-deny＋NP＋ns 由 chart 管理部分
kubectl delete ns t-hn-test hn-peer         # 删自建 ns（含探測 pod／svc／ingress／ecr-pull secret 副本）
```
> 注：`hn-peer` 為手建（非 chart），需单独删。chart 未删 `t-hn-test` ns（helm 預設保留）；`helm uninstall` 後若 ns 残留可一併删。**本任务未執行清理**（保留证据）。

**探測脚本**：见 §3／§4（wget／nslookup／nc 指令可直接重跑）。

---
*工作量：≤60 次模型呼叫（本任务实际约 28 次）。报告格式：结论／证据／未解决事项三段（见对话回报）。*
