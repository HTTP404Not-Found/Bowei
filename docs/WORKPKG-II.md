# 工作包 II：1.27b 專屬節點憑證盤點＋VXLAN 偽造來源攻擊面実測

> 2026-12-16 交付（工作包 II）。來源：`hwyuan-operators/node-broker/CREDENTIAL-INVENTORY-1.27b.md` §一（盤點）、§三 3a（偽造來源實測程序，原標 `[待實測]`）。
> 環境：Lab 集群 5 節點（k8s v1.37.3+rke2r1、Ubuntu 24.04.5、containerd 2.3.7-k3s1、CNI＝rke2-canal／flannel VXLAN）；測試 namespace `vxlan-ii-test`（attacker／victim-app／victim-sniffer）。
> 實測節點：租戶 A 代理＝`ip-172-31-0-41`（172.31.0.41）、租戶 B 代理＝`ip-172-31-30-184`（172.31.30.184）；victim pod＝10.42.3.31:9999（節點 B）。
> `KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`。本檔為本工作包唯一產出（範圍限制）；R13／OPEN-QUESTIONS #38／matrix 1.27b 回填屬父任務。
> 紀律：全程只讀掃描，**未記錄任何金鑰／憑證內容／token 值**；未刪除或搬移任何檔案（僅複製公開憑證與 pcap 出 pod 作存證）。

## 一、憑證盤點実測結果（ip-172-31-0-41）

**方法**：privileged＋hostNetwork pod 经 `/host` 唯讀挂载列舉宿主檔案系統（等价租戶 root）；只記錄路徑、檔名、憑證主體 CN、有效期；憑證以 `openssl x509 -noout -subject -enddate` 僅取公開欄位。

| # | 憑證／祕密 | 実測路徑（RKE2 工作節點） | 主體／有效期 | 風險評估 |
|---|---|---|---|---|
| 1 | kubelet 用戶端憑證＋**私鑰** | `/var/lib/rancher/rke2/agent/client-kubelet.crt`＋`client-kubelet.key`（0600 root） | CN=`system:node:ip-172-31-0-41`、O=`system:nodes`、issuer=`rke2-client-ca@1797362265`、到期 2027-12-16 | 中：NodeRestriction 収敛於本節點；但**私鑰根可直讀**，節點身分可被長期冒用至憑證到期 |
| 2 | kube-proxy 用戶端憑證＋私鑰 | 同目錄 `client-kube-proxy.crt`＋`.key` | CN=`system:kube-proxy`、到期 2027-12-16 | 中：kube-proxy RBAC 範圍有限，但同受「私鑰可讀」影響 |
| 3 | rke2-controller 用戶端憑證＋私鑰 | 同目錄 `client-rke2-controller.crt`＋`.key` | CN=`system:rke2-controller`、到期 2027-12-16 | **待審**：工作節點上出现此主體，其 RBAC 需向 API server 查證（若具叢集-wide 權限則為高） |
| 4 | kubelet serving 憑證＋私鑰 | 同目錄 `serving-kubelet.crt`＋`.key` | CN=`ip-172-31-0-41`、到期 2027-12-16 | 低：serving 用，非用戶端身分 |
| 5 | kubeconfig 三件 | 同目錄 `kubelet.kubeconfig`、`kubeproxy.kubeconfig`、`rke2controller.kubeconfig`（皆 0600 root） | 主體同 #1–#3 | 中：join token 已撤銷（1.27），殘留即上述憑證本體 |
| 6 | CA 憑證 | 同目錄 `client-ca.crt`、`server-ca.crt` | 公開資訊 | 低 |
| 7 | containerd socket | `/run/k3s/containerd/containerd.sock`（srw-rw---- root） | — | 高：本質＝宿主 root，可啟動特權容器 |
| 8 | CNI 憑證 | `/etc/cni/net.d/calico-kubeconfig`＋`10-canal.conflist`（**無** `calico-tls/` 目錄） | calico-node 用 | 高：同盤點文件 #3（canal 之 calico-node SA 通常具叢集-wide 讀取） |
| 9 | 控制平面憑證 | `/etc/rancher/rke2/rke2.yaml`、`/var/lib/rancher/rke2/server/` | **皆不存在（实測確認，符合預期）** | 不構成風險：工作節點未挾帶 control-plane 憑證 |
| 10 | IMDS 執行個體角色 | IMDSv2（PUT token 後 GET `iam/security-credentials/`，只取角色名） | 角色＝`LabRole` | 中：Lab 無 `tenant-<租戶>` 角色→permissions boundary 無法実測（正式環境項，同 0.19／1.26）；未記錄任何臨時憑證 |
| 11 | 節點上平台 DaemonSet SA token | 节点 A 实跑 DS：`rke2-canal`、`kube-proxy`、`ebs-csi-node`、`efs-csi-node`、`node-exporter`、`velero/node-agent`、`external-secrets-webhook`、`rke2-traefik`、`metrics-server`、`rke2-coredns`、`rke2-snapshot-controller`、`kata-deploy` | 经 containerd 層可讀各 DS Pod 掛載 token | **高（盤點 #3 実測確認）**：可竊取面遠超「CNI＋kube-proxy 必要」清單；且 traefik／metrics-server／coredns 等平台元件依第二節清單**本應排除**——Lab 節點無租戶 taint 故全部排入，反證「DS 排除须靠 taint＋nodeAffinity 落地」 |
| 12 | 旧版路徑 | `/var/lib/kubelet/pki/` | **不存在** | 盤點文件路徑假設需修正（見第三節） |

**盤點結論（実測層）**：租戶 root 的最大槓桿依序為 #7（containerd＝宿主 root）＞ #11（大量平台 DS SA token）＞ #8（calico-node 憑證）＞ #1–#5（節點自身憑證＋私鑰，受 NodeRestriction 収敛但**憑證有效期长达一年且私鑰可讀**，節點身分可被冒用至 2027-12）。控制平面憑證確認不在工作節點（#9）。

## 二、VXLAN 偽造來源攻撃面実測（§3a：WireGuard 關、canal VXLAN 現況）

### 2.1 方法

- **模板法**：先以合法跨節點流量（attacker host-netns → victim pod）擷得一筆真实 A→B VXLAN 封包（`ab.pcap`，636 bytes）作模板，确认集群実參數：外層 UDP **8472**（canal/flannel，非文件假設之 4789）、**VNI=1**、節點介面 `ens5`、內層乙太 MAC＝兩節點 `flannel.1` MAC、內層來源＝10.42.1.254（節點 A 上合法 pod 路徑）。
- **攻撃**：以 scapy 在 attacker（节点 A、宿主網路、raw socket）复制模板後分别改写字段，发送 6 個變體（每封內層為 UDP→10.42.3.31:9999，载荷带唯一識別標籤）：

| 變體 | 外層 src | 内層 src | VNI | attack 目的 |
|---|---|---|---|---|
| T1-REPLAY-LEGIT | 172.31.0.41（合法） | 10.42.1.254（模板原值） | 1 | 对照组：模板重構必须送達 |
| T2-OUTER-1.2.3.4 | 1.2.3.4（任意偽造） | 10.42.1.0 | 1 | 外層（節點 IP）偽造 |
| T3-OUTER-NODE-C | 172.31.6.23（**真実存在之另一節點**，Ready） | 10.42.1.0 | 1 | 外層偽造＝節點身分冒用 |
| T4-INNER-SPOOF | 172.31.0.41（合法） | 10.42.0.99（**虚构跨節點 pod IP**，B 路由表有 10.42.0.0/24 via flannel.1） | 1 | 内層（pod IP）偽造、可路由 |
| T4b-INNER-9.99 | 172.31.0.41（合法） | 10.42.9.99（**完全無路由**之虚构 IP） | 1 | 内層偽造、不可路由（測 rp_filter） |
| T5-VNI2 | 172.31.0.41（合法） | 10.42.1.0 | **2** | 錯誤 VNI（測解封裝条件） |

- **三点観測**：victim 節點 `ens5` tcpdump（外層到逹）、`flannel.1` tcpdump（内層解封裝）、victim-app 日誌（応用層送達）。 victim 端 `rp_filter`：all／ens5／flannel.1 皆＝**2（loose）**。

### 2.2 結果矩陣（2026-12-16 09:11 UTC 両輪実測一致）

| 變體 | 到逹 victim ens5？ | 被解封裝？ | victim-app 收到？ | 判定 |
|---|---|---|---|---|
| T1（対照） | ✓ | ✓ | ✓ `RECV ... b'T1-REPLAY-LEGIT-12604'` | 方法有効性確認 |
| T2（外層 1.2.3.4） | ✗（pcap 中 0 封） | — | ✗ | **被挡**：AWS SourceDestCheck |
| T3（外層 172.31.6.23） | ✗（無任何 172.31.6.23→victim:8472） | — | ✗ | **被挡**：同上；即使伪造成真節點 IP 亦无效 |
| T4（内層 10.42.0.99） | ✓ | ✓ | ✓ `RECV ... b'T4-INNER-SPOOF-16901'` | **攻撃成立**：虚构跨節點 pod IP 送達 |
| T4b（内層 10.42.9.99） | ✓ | ✓ | ✓ `RECV ... b'T4b-INNER-9.99-95092'` | **攻撃成立**：無路由来源亦送達（loose rp_filter＋default route 使来源「可逹」） |
| T5（VNI=2） | ✓（pcap 見 `instance 2`） | ✗（内核無 VNI 2 之 vxlan 介面→丢弃） | ✗ | VNI 错误被内核挡；但**全集群共用 VNI=1，VNI 不構成租戶隔离** |

内層解封裝 pcap（`vic-inner3.pcap`，259 bytes）僅含三封：10.42.1.254、10.42.0.99、10.42.9.99 → 10.42.3.31:9999，与矩陣一致。

### 2.3 判定（依 CREDENTIAL-INVENTORY §3c 基準）

1. **WireGuard 關：偽造封包可達他租戶 pod → R13 維持「極高」**。任一持節點 root 者（＝本工作包攻撃位置）可**冒用任何 pod IP**（存在的、虚构的、無路由的）向任何節點上的任何 pod 送達封包；flannel/VXLAN 对内層载荷**無任何認証**，loose rp_filter 不挡。
2. **外層（節點 IP）偽造被挡，但挡它的不是集群、是雲端平台**：両節點 `SourceDestCheck=true`（AWS `describe-instances` 実測確認），ENI 層丢弃来源不符之封包。若正式環境关闭 SDCheck、或非 AWS 環境、或攻撃者已控制同 SG 内任一執行個體的網路層，T2/T3 型偽造（含冒用真節點 IP）即会成功——victim 端無从認証发送者。**SDCheck 必须列入部署文件之强制前置検査项**。
3. **SG／NACL 現況**：`sg-0a0ded879f15b2787` 具 proto `-1` 自我参照全通規則→8472 在同 SG 内全開，無專屬 8472 限制規則。緩解（文件 §3a 预期）成立且必要：專屬子網路 NACL 只放行集群節點間 8472＋DS 排除（第一節 #11 反證其必要性）。
4. **VNI 非隔離手段**：T5 證明内核会丢弃未知 VNI，但 flat overlay 下全集群同属 VNI=1，租戶間無 VNI 区隔。
5. **缓解验证建議（未実測，列後續）**：canal＝calico policy，解封装後流量经宿主 iptables FORWARD，理论上 NetworkPolicy 可依内層 src（如 10.42.0.99 非本租戶網段）丢弃 T4 型封包——需一輪実測确认 felix 規則覆蓋 flannel.1 解封装路徑。

### 2.4 存證檔案（本機，未動原檔）

| 檔案 | 内容 |
|---|---|
| `~/.hermes/profiles/mian/cache/scratch/vxlan-evidence/ab.pcap` | 合法 A→B VXLAN 模板（636 B） |
| 同目錄 `vic-inner3.pcap` | victim flannel.1 解封裝内層（259 B，三封：T1／T4／T4b） |
| 同目錄 `vic-outer3.pcap` | victim ens5 外層擷取（2.0 MB，含集群真实流量；攻撃相關：T1/T4/T4b/T5 到逹、T2/T3 零到逹、`instance 2` 一封） |
| 同目錄 `client-kubelet.crt`、`client-kube-proxy.crt`、`client-rke2-controller.crt`、`serving-kubelet.crt` | 公開憑證副本（僅 CN／有效期，無金鑰） |
| pod 内 | `attacker:/tmp/atk2.py`（攻撃脚本，可重現）、`victim-sniffer:/tmp/vic-{outer,inner}3.pcap` |

**重現要点**：victim-sniffer 与 attacker 各自 `tcpdump -ni ens5 -U -w ... udp port 8472`／`-ni flannel.1 ... udp port 9999`；attacker 端 `python3 /tmp/atk2.py`（读 `/tmp/ab.pcap` 模板→六變體 `sendp(iface='ens5')`）；victim-app 日誌见 `RECV` 标签即送達。

## 三、對 CREDENTIAL-INVENTORY-1.27b.md 之修正（文檔層，本包未改該檔）

| 文件假設 | 実測現況 | 影響 |
|---|---|---|
| kubelet 憑證路徑 `/var/lib/kubelet/pki/kubelet-client-current.pem`（#1） | RKE2 実際：`/var/lib/rancher/rke2/agent/client-kubelet.crt`（＋私鑰同目錄）；`/var/lib/kubelet/pki/` 不存在 | 掃描指令與盤點表路徑須更新；且盤點未強調「私鑰 0600 root 可直讀、有效期一年」 |
| VXLAN 埠 4789（§3a 步骤 1／代码） | canal/flannel 実測＝**8472** | 測試程序與 NACL 緩解規則之埠号須改 8472 |
| 「canal 默认为 4096 類推送」之 VNI 假设（§3a） | 実測 VNI＝**1**（全集群一致） | VNI 取值須以実測為准；且应加記「VNI 共用→無租戶隔离」結論 |
| CNI 憑證路徑 `/etc/cni/net.d/calico-tls/`（#6） | 実際：`/etc/cni/net.d/calico-kubeconfig`（無 calico-tls/） | 路徑修正 |
| 介面 `eth0`（§3a 代码 `sendp(iface="eth0")`） | AWS 節點実際＝`ens5` | 測試代码修正 |
| （未預期項）工作節點出现 `system:rke2-controller` 憑證（#3 CN） | 存在且私鑰可讀 | 需向 API server 査证其 RBAC；若為高權限則盤點風險上調 |

## 四、未解決／後續

- **3b（WireGuard 開）未測**：待 0.25 CNI 決策定案（切 Calico WireGuard）後依 §3b 程序実施；判定基準已於 §2.3 就 3a 部分给出（R13 極高）。
- **NetworkPolicy 内層 src 過濾実測**（§2.3 第 5 點）：一輪即可確認缓解有效性，建議併入 3b 前测试。
- **`system:rke2-controller` RBAC 査证**（第一節 #3）：`kubectl auth can-i --as=system:rke2-controller ...` 系列查询（本包範圍外）。
- **permissions boundary 真驗證**：Lab `iam:CreateRole` implicitDeny，IMDS 実測仅得 `LabRole`，屬正式環境項（同 0.19／1.26／0.9）。
- **結論回填**：`docs/risks-status.md` R13、`docs/OPEN-QUESTIONS.md` #38、STATUS-MATRIX 1.27b 列——属父任務，本包僅交付本檔。
- 测试残留：`vxlan-ii-test` namespace 内 attacker／victim-app／victim-sniffer pod 與背景 pcap 仍在（未删除任何资源，遵守「不得刪除」規則）；清理時程由父任務決定。
