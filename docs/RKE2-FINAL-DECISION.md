# RKE2 定案文件（任務 0.3）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 產生日期：2026-12-16（Asia/Taipei）｜工作包 C
> 狀態：**定案（文件層）**。 marked `[待實測]` 的項目需在正式環境或 Lab 恢复後驗證回填。
> 關聯：`lab/DEPLOY_STATE.md`（Lab 現況）、`hwyuan-infra/terraform/lab-cluster/`（正式化程式碼，未 apply）、`docs/WORKPKG-C.md`（11 項狀態）。

## 1. 版本定案

| 項目 | 定案值 | 依據 |
|---|---|---|
| Kubernetes / RKE2 | **v1.37.3+rke2r1**（Lab 實測運行中）；正式環境 pin 至通過驗收之版本（≥v1.37.2+rke2r1 已滿足） | Lab 4 節點實測 `kubectl get nodes`（2026-12-16） |
| OS | Ubuntu 24.04.5 LTS（Lab AMI `ami-07c8d811e6ed3823c`） | DEPLOY_STATE.md |
| 容器執行時 | containerd 2.3.7-k3s1（RKE2 內建） | 節點實測 |
| CNI | **rke2-canal（Lab 現況）**；正式環境目標為 Calico（WireGuard），見 §4 偏差記錄 | helm list：rke2-canal-3.33.108 |
| 版本升級路徑 | `docs/runbooks/rke2-upgrade.md`（既有）；Lab 不執行升級 | — |

## 2. 部署架構定案

### Lab（現況，簡化部署）
- 1 控制（`rke2-server`）＋3 工作（`rke2-agent`），直接 EC2＋userdata，**無 Launch Template／ASG**。
- 控制節點 `tls-san = 44.247.27.229`（公網 EIP）；本機 kubectl 經 `https://44.247.27.229:6443`。
- worker 連線 `https://172.31.8.178:9345`（控制節點私網 IP）。
- 外部存取：NodePort 30080/30081/30082/30090（SG 對 0.0.0.0/0 開 80/443/30080–30082/30090）。

### 正式環境（定案目標，Terraform 已寫、未 apply）
位置：`hwyuan-infra/terraform/lab-cluster/main.tf`＋`templates/*.tftpl`。

| 元件 | 定案 |
|---|---|
| 控制節點 | Launch Template＋ASG（min=max=desired=1，單 AZ）；etcd 資料卷為獨立 gp3（tag `Name=hwyuan-etcd-data`），userdata 冪等 attach＋掛載到 `/var/lib/rancher/rke2` |
| 內部 NLB（0.21） | `internal=true`、TCP 9345＋6443 双 listener、target group 掛 ASG（`aws_autoscaling_attachment`）→ 新控制實例自動成為 target（0.23 自動復原基礎） |
| worker 連線位址 | `server: https://<NLB DNS>:9345`（不再写死 EC2 私網 IP） |
| tls-san | NLB DNS（例 `rke2-reg.internal.hwyuan.uk`）；**不设 node-external-ip**（Lab 實測教訓，見 §5） |
| 工作節點 | ASG 3–6（desired 3），根碟 gp3 **≥50GB**（Lab 教訓：預設 6.8–8GB 導致 DiskPressure 恶性循环），IMDSv2 required、hop limit 2 |
| token | 正式環境由 Secrets Manager／SSM Parameter 注入 userdata（**不写死於程式碼、不 commit**）；Lab 現況 token 写在 userdata（已知風險，僅 Lab 可接受） |
| 磁碟 | 控制節點根碟 ≥30GB（Launch Template block_device_mappings 已定 30GB gp3 encrypted） |

## 3. config.yaml 定案欄位

```yaml
token: <注入>            # server 與 agent 同 token（Lab 現況）；正式環境建議改 cert-based 或至少 token 轮替
tls-san: [<NLB DNS>]     # 不含公網 IP（正式）；Lab 現況為公網 EIP
# node-external-ip: 不设（見 §5 教訓）
write-kubeconfig-mode: "0644"
node-label:
  - "hwyuan.uk/pool=shared"   # worker；attestor 標記（1.11 残留項）
  # 控制節點另加 node-role.hwyuan.uk/control-plane=true
```

`[待實測]`（0.3 DoD 殘留，需 Lab 恢复或正式環境驗證）：
- bootstrap token 只加 agent 的細部行為（RKE2 預設 `--disable-agent-config` 不适用時，以 token 區分 server/agent 已足夠）。
- `etcd-s3` instance profile 权限（0.24：LabRole 是否有 `s3:PutObject` 到 snapshots bucket——**關鍵測試點**，IAM 受限，正式環境用自建 role）。
- calico values 路徑（`helm charts` 目录 vs chart repo）——待 0.25 決策後回填。
- `system-default-registry` 指 ECR（正式環境；Lab 直接 pull Docker Hub/ECR public）。
- NodeRestriction（RKE2 預設启用；`--protect-kernel-defaults` 等 kubelet 参数在 0.26 一併定案）。
- service-account-issuer 指 S3（OIDC discovery 文件；正式環境配 Velero/Argo 時才需要）。

## 4. CNI 偏差記錄（0.25）

- **現況：rke2-canal**（Flannel＋Calico policy 混合），非純 Calico。4 節點 Ready、跨節點 Pod 連通已間接驗證（demo 工作負載跨節點 Running＋NodePort 外部可達）。
- **偏差影響**：Calico 特有驗證項（vxlanMode、MTU 8951、GlobalNetworkPolicy deny-all、WireGuard）在 canal 環境**不可測**；G 包 1.19a（Calico GNP）需先做 0.25 決策。
- **定案方向**：
  - Lab：**接受 canal 偏差**，1.19a/GNP 測試延後或改以「canal 環境下記錄為不適用」交付；重裝 Calico 需重建節點池（破壞性，超出工作包 C 範圍）。
  - 正式環境：Calico（RKE2 內建 `rke2-calico` chart，`helm-chart-version` pin），MTU 8951（WireGuard）或 8900（IPIP，非加密）；GNP deny-all 預設策略随租户層（F 包）部署。
- 決策記錄应回填 `docs/decisions.md`（O 包）。

## 5. Lab 實測教訓（定案依據，勿重蹈）

1. **IMDS 在 userdata 階段回空** → `node-external-ip` 變空字串、rke2-server 卡死。解法：config 不依赖 IMDS 延遲欄位；正式模板已改由 NLB DNS 取代。
2. **node-external-ip 导致 ClusterIP hairpin 不通** → kube-proxy 把 10.43.0.1:443 指向公網 IP，节点自身无法 hairpin → CNI 安装超时、全节点 NotReady。**定案：任何環境不设 node-external-ip**；外部存取靠 NLB（正式）或 NodePort（Lab）。
3. **節點根碟預設過小（6.8–8GB）** → 镜像 pull→evict 恶性循环、DiskPressure 長期 True。**定案：工作節點根碟 ≥50GB、控制節點 ≥30GB**（Terraform block_device_mappings 已落实）；这也是目前 Lab 2/4 節點 DiskPressure 的根本原因（另一子代理修复中）。
4. SSM 文件名为 `AWS-RunShellScript`（不是 AWS-RunShellCommand）。

## 6. 安全定案摘要

- kubeconfig：節點上 `/etc/rancher/rke2/rke2.yaml`；本機副本 chmod 600、含 CA＋client token，**不得外流、不 commit**（本檔與所有交付檔均不含 token 內容）。
- 6443/9345 仅对營運本機 IP／內部 NLB 開放；公網只开 NodePort 高位端口。
- RBAC：租戶層隔離依赖 VAP＋Kyverno（E/F 包）；控制平面節點加 taint（0.26）。
  - **現況（2026-12-16，WORKPKG-FV）**：taint **尚未施加**（control 節點 `spec.taints` 空）。評估發現 3 個 DaemonSet 無 toleration（`kube-system/kata-deploy`、`kube-system/rke2-traefik`、`velero/node-agent`），依「會影響則不施加」規則暫緩；前置修補與施加步驟見 `docs/WORKPKG-FV.md`。

## 7. 0.26 資源保護定案（config.yaml 层）

控制節點（正式）：
```yaml
kubelet-arg:
  - "system-reserved=cpu=200m,memory=500Mi,ephemeral-storage=1Gi"
  - "kube-reserved=cpu=200m,memory=500Mi"
  - "eviction-hard=nodefs.available<1Gi,imagefs.available<1Gi"
  - "pod-max-pids=4096"
node-taint:
  - "node-role.kubernetes.io/control-plane=true:NoSchedule"
```

> **EL 修正註（2026-12-16，依 WORKPKG-CF 実測）**：
> 1. 原稿 `eviction-hard=node-filesystem.available<1Gi` 為無效 eviction signal（kubelet 报 `unsupported eviction signal node-filesystem.available` 並 crash loop），已改为 `nodefs.available<1Gi`。
> 2. 原稿 `pod-pids-limit=4096` 非有效 kubelet flag（照套會使 kubelet 無法啟動），已改为 `pod-max-pids=4096`（經節點 `kubelet --help` 確認）。
> 3. **taint 現況**：`node-taint` 此行原注「RKE2 預設已有，確認即可」**不成立**——実測控制節點 `spec.taints` 為空（RKE2 不像 kubeadm 自動加 `node-role.kubernetes.io/control-plane:NoSchedule`）。上述 taint **尚未施加**於 Lab：加 NoSchedule 會影響無 toleration 的 DaemonSet／既有排程，需先评估（见 WORKPKG-CF §发现 #2）；在施加前，「租戶 Pod 不得排控制節點」仅靠排程慣例，無 taint 强制。（2026-12-16 WORKPKG-FV 評估結論：3 個 DaemonSet 無 toleration，**暫不施加**；詳見 `docs/WORKPKG-FV.md`）
平台元件（Traefik/metrics-server 等 DaemonSet）加 `tolerations`＋`priorityClassName: system-cluster-critical`；租戶 Pod 不得排控制節點。
Lab 現況未落实（控制節點 DiskPressure 期間尤其需要）→ `[待實測]`。
