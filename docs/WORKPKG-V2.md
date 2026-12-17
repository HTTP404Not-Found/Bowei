# WORKPKG-V2：EBS CSI 資料面修復 — 驗證與記錄（hop=2 + GNP 當前組合）

> 日期：2026-12-17 05:54–06:00（台北）｜執行者：sub-agent（Hermes，工作包 V2）
> 依據：`docs/WORKPKG-RC1.md`（安全底線：worker hop=1 + 租戶 GNP）、`docs/WORKPKG-UE.md`（05:19–05:55 Lab 重啟 + 4 台 worker hop 1→2 修復）
> KUBECONFIG：`~/hwyuan/lab/kubeconfig.yaml`（SSM tunnel 127.0.0.1:16443）｜AWS_PROFILE=hwyuan（us-west-2）
> 範圍紅線：**未改 `STATUS-MATRIX.md`**；**本包未做任何叢集/gitops/hop limit 變更**（修復已由 UE 包完成，V2 僅驗證與記錄）；文件未寫入任何金鑰/憑證值。

## 結論（TL;DR）

- **EBS CSI 資料面全數恢復**：`ebs-csi-node` 5/5 節點全 3/3 容器 Running；`ebs-csi-controller` 2/2 pod（5/5 容器）Running；ArgoCD `platform-ebs-csi` **Synced + Healthy**（rev `0be8b48b`）。
- **PVC `backend-data` Bound**（gp3、1Gi、volumeHandle `vol-0a1330c133daf81eb`）；VolumeAttachment `csi-03c570e2…` attached=true @ ip-172-31-0-41。
- **backend v11 Running**：image `…hwyuan-portal-backend:lab-amd64-v11`（digest `sha256:93812efd…`）、deploy rev 18、pod `backend-8d8bd6f99-pxndl` 1/1 Running、0 重啟；**`/health` → HTTP 200**，body `{"status":"ok"}`。
- **租戶 GNP 未倒退**：租戶 pod → `169.254.169.254` 實測仍 **BLOCKED**（timeout）；非租戶對照組可達 IMDS（HTTP 401，hop=2 生效）。
- 安全權衡：當前組合為 **hop=2 + 租戶 GNP**（詳見下文），與 WORKPKG-LH §5 建議一致（Lab 保持 2，真 IRSA 上線後再評估降 1）。

## 事故與修復簡史

1. **RC1（安全底線 1）**：4 台 worker `HttpPutResponseHopLimit` 2→1，並建立 Calico GNP `rc1-deny-tenant-imds`（order=10，Deny `169.254.169.254/32`，selector：`platform.hwyuan.uk/tier in {shared,dedicated} || has(platform.hwyuan.uk/tenant)`）＋ `rc1-tenant-egress-baseline`。
2. **副作用（本包接手時的症狀）**：hop=1 使 pod 網路需 2 跳才能達 IMDS → `ebs-csi-node` 在 worker 上 CrashLoopBackOff（`GetInstanceIdentityDocument` timeout）；且 node `spec.providerID` 為 `rke2://<nodename>`（無 instance-id），driver 的 kubernetes fallback metadata source 亦不可用 → backend v11 的 PVC 卡 ContainerCreating（driver 未註冊、無法 mount）。
3. **UE 修復（2026-12-17 05:19–05:55）**：Vocareum/EC2 重啟 Lab 後，4 台 worker `modify-instance-metadata-options --http-tokens required --http-put-response-hop-limit 2`（control 節點原本即為 2）→ `ebs-csi-node` 5/5 全 3/3、全部 EBS PVC mount 恢復；另以 JSON merge patch 清除 `ebs-csi-controller` 的 nodeSelector 漂移（移除 control-plane selector，收斂回 Git 的 os-only），ArgoCD 恢復 Synced。UE 並實測：**node `spec.providerID` 無法用 API patch 修正（不可變）**。
4. **V2（本包）**：照 UE 包交接指示，不再變更 hop limit（已在 2），僅做現況驗證與安全記錄。

## 現況驗證（05:54–05:59 台北實測）

### 元件狀態

| 項目 | 狀態 | 證據 |
|---|---|---|
| `ebs-csi-node`（DaemonSet） | 5/5 節點、全 3/3 容器 Running | control（node-7nvq6，13 次重啟為事故期歷史累計，近 30+ 分鐘穩定）；4 台 worker 0 重啟 |
| `ebs-csi-controller`（Deployment） | 2/2 pod、5/5 容器 Running | worker-1/worker-2 上；nodeSelector 已收斂為 `kubernetes.io/os: linux`（== Git） |
| ArgoCD `platform-ebs-csi` | Synced + Healthy | revision `0be8b48b`（git-source `hwyuan-gitops.git`，path `platform/ebs-csi`，automated prune+selfHeal） |
| PVC `backend-data` | **Bound** | gp3 StorageClass、1Gi、`vol-0a1330c133daf81eb`；VA attached=true |
| backend v11 | **Running** | `lab-amd64-v11`、rev 18、pod 1/1、0 重啟、@ ip-172-31-0-41 |
| backend `/health` | **HTTP 200** | port-forward 18000→8000，`curl /health` → 200 `{"status":"ok"}` |
| frontend（順帶確認） | Running | 1/1 |

### 安全驗證（租戶隔離不倒退）

| 測試 | 結果 |
|---|---|
| GNP `rc1-deny-tenant-imds` 存在且規格正確 | order=10、egress Deny `169.254.169.254/32`、selector 如上述（`kubectl get gnp` 確認） |
| **租戶實測**：`fb-ctl-net/fb-client`（ns label `platform.hwyuan.uk/tenant=fb-test`，符合 selector）→ `wget http://169.254.169.254/latest/meta-data/` | **BLOCKED**：`wget: download timed out`（6s timeout 走滿）✓ |
| **非租戶對照**：`img-compat/busybox-sleep`（無租戶 label）→ 同一 IMDS URL | **REACHABLE**：HTTP 401（未帶 IMDSv2 token 之正常拒絕，非網路不通）→ hop=2 生效 ✓ |
| EC2 metadata options（5 台全查） | `HttpPutResponseHopLimit=2`、`HttpTokens=required`（IMDSv2 強制）、HttpEndpoint enabled |

### providerID 現況（非阻塞項）

- 5 節點 `spec.providerID` 均為 `rke2://<nodename>`（RKE2 預設，無 instance-id/AZ）。
- UE 已實測 providerID **API 不可變**，無法 patch 修正；重啟 rke2-agent 亦不會改變（RKE2 不寫入 AWS providerID）。
- **hop=2 下不構成阻塞**：ebs-csi 主要 metadata source（IMDS）可用，kubernetes fallback 用不到。
- 若未來要恢復 hop=1 的強化底線，可行路徑僅二：
  1. `ebs-csi-node` DaemonSet 改 `hostNetwork: true`（host 網路 1 hop 內可達 IMDS；RC1 已實測 kube-proxy hostNetwork pod 得 401）；controller 亦需 IMDS（無 IRSA），須一併 hostNetwork 或固定於 control 節點（hop=2），複雜度與單點風險上升。
  2. 真 IRSA：Lab role 無法自掛 OIDC provider → **不可行**（WORKPKG-LH §5、UE 包結論）。

## 安全權衡：hop=2 + GNP 為當前組合

**取捨本質**：hop=2 讓 pod 網路可達 IMDS（容許 2 跳），代價是**非租戶** workload（kube-system、demo、img-compat 等）若有漏洞/SSRF，可經 IMDSv2 取得 LabRole 臨時憑證；換取的是所有 IMDS 依賴元件（ebs-csi、ESO ec2imds、cluster-autoscaler 等）在 pod 網路下正常運作。

**當前緩解（三層）**：
1. **租戶邊界（主要）**：Calico GNP `rc1-deny-tenant-imds` 對所有符合 selector 的租戶 ns Deny IMDS — 本包實測未倒退。租戶隔離由 GNP 承擔，不依賴 hop limit。
2. **IMDSv2 強制**：全部instances `HttpTokens=required`，需先 PUT token，抵禦純 GET 型 SSRF/跨站竊取。
3. **LabRole 權限面**：`AmazonEKSWorkerNodePolicy`、`AmazonEKSClusterPolicy`、`AmazonSSMManagedInstanceCore`、`AmazonEC2ContainerRegistryReadOnly` ＋ 3 條 VocLabPolicy（AWS Academy 平台管理之自訂 policy，權限範圍由平台控制）。

**殘餘風險與建議**：
- 租戶隔離單點依賴 GNP 正確性：若 GNP 被誤刪/誤改，hop=2 下租戶 pod 即可達 IMDS。建議 GNP 維持 GitOps 管理（`policies/calico/`），並把本包「fb-client → IMDS 應 timeout」列為迴歸測試項（可直接重跑）。
- 非租戶 namespace（demo、img-compat 等）目前可達 IMDS：屬 Lab 可接受風險；上線正式環境時應收斂（IRSA + hop=1 + 最小化 namespace 名單）。
- 與 WORKPKG-LH §5 結論一致：Lab 保持 hop=2；待真 IRSA 可行後再評估「hop=1 + hostNetwork CSI」的強化組合。

## 改了哪些檔

- `docs/WORKPKG-V2.md`（新增，本檔）。
- **無**叢集變更、**無** gitops repo 變更、**無** hop limit 變更（已為 2，依 UE 包指示不動）、**未改** `STATUS-MATRIX.md`。

## 驗證結論：PASS

- PVC Bound ✓｜backend v11 Running + `/health` 200 ✓｜ebs-csi-node 5/5（3/3）、ebs-csi-controller 2/2（5/5）、ArgoCD Synced+Healthy ✓｜租戶 GNP 封鎖 IMDS 未倒退（實測 timeout）✓｜hop=2 + IMDSv2 + GNP 組合與權衡已記錄 ✓
