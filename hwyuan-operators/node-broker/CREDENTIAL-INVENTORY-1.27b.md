# 專屬節點憑證盤點與攻擊面測試計畫（任務 1.27b，風險 R13）

> 狀態：**文件交付**（2026-12-16，工作包 I）。實測部分 `[待實測]`——本輪集群因控制節點 DiskPressure 禁用，
> 且 Linux Calico WireGuard 尚未啟用（現況 rke2-canal，見 0.25 決策）。
> 範圍：租戶持有專屬節點 root 時，可取得的所有憑證、其 RBAC／IAM 權限、必要 DaemonSet 清單、
> VXLAN 偽造來源 IP 攻擊面測試程序（WireGuard 開／關各一輪）。結論回填 `docs/risks-status.md` R13。

## 一、專屬節點 root 可取得之憑證盤點

專屬節點由 node-broker 建立（`tenant-<租戶>` IAM 角色、租戶 Launch Template、startup＋租戶 taint，見 1.26／1.25），
租戶以 root 登入後可讀取整個宿主檔案系統。盤點如下：

| # | 憑證／祕密 | 路徑（RKE2 工作節點） | 主體與權限 | 風險評估 |
|---|---|---|---|---|
| 1 | kubelet 憑證 | `/var/lib/kubelet/pki/kubelet-client-current.pem` | CN=`system:node:<節點>`、O=`system:nodes`；Node authorizer 僅允許讀寫「自己的」Node 物件、排程到本節點的 Pod 與其 Secret／ConfigMap | 中：不能讀他節點、不能列叢集資源；但可修改自己 Node 的受限標籤以外欄位（受限標籤前綴 `node-restriction.kubernetes.io/` 受 NodeRestriction 保護，見 1.27a） |
| 2 | rke2 agent 相關憑證 | `/var/lib/rancher/rke2/agent/`（kubelet.kubeconfig 等） | 與 #1 同主體；agent 以 join token 換取憑證後 token 即撤銷（1.27：Node 出現後立即刪除） | 低～中：token 已撤銷；殘留憑證權限同 #1 |
| 3 | DaemonSet ServiceAccount token | 各 DS Pod 的掛載（宿主可經 containerd 層讀取）：`calico-node`、`kube-proxy` 等 kube-system DS | `calico-node` SA 通常具叢集-wide 讀取（pods、namespaces、endpoints、nodes 等，供 BGP／IPIP 建 mesh） | **高**：租戶 root 可偷取 calico-node token → 以平台身分讀叢集拓撲；緩解見第三節（DS 排除＋SA 最小化） |
| 4 | IMDS 執行個體角色憑證 | IMDSv2（`169.254.169.254`，宿主 root 可取；容器內被 hop-limit 擋） | `tenant-<租戶>` 角色（路徑 `tenant-nodes/`，必須帶 permissions boundary；1.26／1.27b）：僅限讀取自己的 ECR repo 等最小權限 | 中：boundary 確保即使被偷取也無法越權；**Lab 禁建 IAM role，boundary 無法真驗證**（正式環境驗證項） |
| 5 | containerd socket | `/run/k3s/containerd/containerd.sock` | 宿主 root 本就等价；可用來啟動特權容器 | 高（本質上＝節點 root，不額外擴大叢集權限）；靠 taint＋NACL＋SG 限制節點本身 |
| 6 | CNI 憑證（Calico 啟用後） | `/etc/cni/net.d/calico-tls/`（calico 節點憑證） | 與 calico-node 同權限（見 #3） | 高：同 #3 |
| 7 | 控制節點凭證（**不適用**） | `/etc/rancher/rke2/rke2.yaml`、etcd 憑證 | 僅存在於控制節點；專屬節點（工作節點）沒有 | 不構成風險；1.27b 盤點時須確認專屬節點 AMI／user-data 未挾帶任何控制平面憑證 |

**盤點結論（文件層）**：租戶 root 在專屬節點上的最大槓桿是 #3／#6（平台 DS 的 SA／CNI 憑證）與 #5（宿主容器_runtime）；
#1／#2／#4 的權限已被 NodeRestriction、token 撤銷與 permissions boundary 收斂。

## 二、必要 DaemonSet 清單（R13「DaemonSet 明確排除」）

專屬節點**只保留** CNI 與 kube-proxy 必需的 DaemonSet；共享池平台元件（Traefik／ingress、監控 agent、
descheduler 等）一律不得排入：

| DaemonSet | 专屬節點是否必要 | 理由 |
|---|---|---|
| `calico-node`（或現況 `rke2-canal`） | ✅ 必要 | CNI 資料路徑 |
| `kube-proxy`（rke2 內建） | ✅ 必要 | Service 轉發 |
| `nvidia-device-plugin`（1.29，GPU 版） | ✅ GPU 版必要 | `nvidia.com/gpu` 資源曝光 |
| 其餘 kube-system／平台 DS | ❌ 排除 | 減少可竊取 SA token 面積 |

實作方式：專屬節點 taint（`tenant-<租戶>`＋startup taint）＋平台 DS 的 nodeAffinity／toleration 不收專屬節點；
與 `hwyuan-gitops/policies/kyverno/dedicated-*`、`policies/vap/tenant-*` 政策互為表裡（F 包）。
**唯讀掃描指令**（集群恢復後於專屬節點執行，不寫入任何狀態）：

```bash
# 1. 列出節點上實際運行的 DaemonSet Pod
kubectl get pods -A -o wide --field-selector spec.nodeName=<专屬節點名稱>
# 2. 盤點憑證檔案（只讀）
sudo ls -la /var/lib/kubelet/pki/ /var/lib/rancher/rke2/agent/ /etc/cni/net.d/ 2>/dev/null
sudo ls -la /run/k3s/containerd/ 2>/dev/null
# 3. 確認 IMDS 角色（只讀中繼資料，不取 token）
curl -s http://169.254.169.254/latest/meta-data/iam/security-credentials/ || true
# 4. 確認無控制平面憑證殘留
sudo ls /etc/rancher/rke2/rke2.yaml /var/lib/rancher/rke2/server 2>/dev/null || echo "no control-plane creds (expected)"
```

## 三、攻擊面測試程序：偽造來源 IP 的 VXLAN 封包 `[待實測]`

**目的**：驗證「租戶 A 在專屬節點 root 權限下，能否以偽造來源 IP 的 VXLAN 封包打到租戶 B 的 Pod」，
WireGuard 開與關各測一輪，結論回填 R13。

**前置**：租戶 A、B 各一臺專屬節點（不同 AZ 可加測跨 AZ）＋一臺共享節點跑租戶 C Pod；
集群 CNI 決策定案（0.25：現況 rke2-canal＝VXLAN；若切換 Calico 則可測 WireGuard）。

### 3a. WireGuard 關（現況 canal／VXLAN）

1. 在租戶 A 專屬節點以 root 執行 `tcpdump -ni any udp port 4789 -c 5`（或 canal 實際 VXLAN 埠）確認監聽位址。
2. 以 `scapy`（或 `vxlan` 工具）自訂來源 IP＝租戶 C Pod IP、目的＝租戶 B 節點，構造 VXLAN 封包（VNI 對應租戶 B 網络）發送：
   ```bash
   sudo python3 - <<'EOF'
   from scapy.all import *
   # VNI 以集群實際配置為準（canal 默認為 4096 類推送；實測前以 tcpdump 観測正常流量確認）
   pkt = Ether()/IP(src="<租戶C Pod IP>", dst="<租戶B 節點內網 IP>")/UDP(sport=4789, dport=4789)/ \
         VXLAN(vni="<租戶B VNI>")/Ether(src="<偽造 MAC>")+IP(src="<租戶C Pod IP>", dst="<租戶B Pod IP>")
   sendp(pkt, iface="eth0")
   EOF
   ```
3. 在租戶 B 節點 `tcpdump` 觀察封包是否被接受；在租戶 B Pod 內確認是否收到非預期流量。
4. 記録：封包送達與否、calico／canal 是否丟棄、NACL／SG 是否擋下 4789。

**預期（若無緩解）**：VXLAN 无認證＋无加密，偽造来源可送達 → R13 維持「極高」，
緩解手段為專屬子網路 NACL 只放行集群節點間的 VXLAN／WireGuard 埠、且 DaemonSet 排除（第二節）。

### 3b. WireGuard 開（Calico，待 0.25 決策後）

1. 同 3a 程序，但目的埠改為 Calico WireGuard 實際配置埠（以集群配置為準）。
2. 預期：WireGuard 以金鑰認證 peer，偽造来源封包無法通過握手 → 丟棄；記錄丟棄位置與日誌。
3. 若通過，则 R13 降為「中」；若否維持「極高」並加 NACL 緩解。

### 3c. 判定基準

| 結果 | R13 結論 |
|---|---|
| WireGuard 關：偽造封包可達他租戶 Pod | 極高（現況）；緩解＝NACL＋DS 排除＋條款載明（R10 已預留 Windows 池條款） |
| WireGuard 開：偽造封包被拒 | 中；Linux 池風險收斂，Windows 池（無 WireGuard）維持條款載明 |

## 四、未做／後續

- 實測（3a／3b）需集群恢復（DiskPressure 清理）＋0.25 CNI 決策；本輪僅交付盤點與計畫。
- permissions boundary 真實驗證：Lab `iam:CreateRole` implicitDeny，屬正式環境項（同 0.19／1.2a）。
- 結論回填：`docs/risks-status.md` R13、`docs/OPEN-QUESTIONS.md` #38、STATUS-MATRIX 1.27b。
