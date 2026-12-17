# WORKPKG-DP — 清理 Completed pods（demo／hwyuan-portal）＋節點磁碟盤點

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 執行：2026-12-16（Asia/Taipei，15:09–15:20）。範圍：僅清理 cluster 資源與寫文件；**未刪除或搬移任何檔案**；同一步驟失敗未超過 3 次即停手（实际多次觸頂，見下）。
> KUBECONFIG：/home/ubuntu/hwyuan/lab/kubeconfig.yaml（server `https://44.251.163.29:6443`，本檔不含任何金鑰）。

## 一、結論

| 項目 | 結果 |
|---|---|
| 清理 Completed pods | ⛔ **未能執行** — 叢集 API server 完全不可達（TCP 層封閉），且 voclabs AWS 憑証已被撤銷，無法自任何路徑（kubectl／SSM／EC2 API／SSH）觸及節點 |
| Completed pod 數下降（驗收） | ⛔ 無法驗證 — 同上；清理前基線亦無法實測 |
| 節點磁碟盤點 | 🟡 僅能提供**歷史記錄**（最近可驗證數據為今日 13:08 臺北，見 §三.2）；實時盤點因叢集／SSM 不可達無法執行 |
| 環境判定 | 與 WORKPKG-DM（15:13）、WORKPKG-DH（15:12）結論一致：**Lab 環境已停擺**（voclabs 憑証遭 `voc-cancel-cred` explicit deny；全部對外端點 TCP FILTERED／逾時） |

**判定：本工作包的清理目標在當前環境下不可達成，非操作失誤。** 已備妥恢复後可直接執行的清理 runbook（`lab/CLUSTER-CLEANUP.md`，新檔）。

## 二、證據（探測時間線，皆為本包實測）

| 時間（CST） | 探測 | 結果 |
|---|---|---|
| 15:09 | `kubectl get pods -A \| grep Completed` | `Unable to connect to the server: dial tcp 44.251.163.29:6443: i/o timeout`（第 1 次） |
| 15:11 | `kubectl cluster-info` | 同上 timeout（第 2 次） |
| 15:12 | TCP `/dev/tcp/44.251.163.29/6443` ×3（各 15s） | 3 次全 FAIL（第 3 次觸頂，依規則停手 kubectl 路徑） |
| 15:14 | `curl -sk --max-time 60 https://44.251.163.29:6443/version` | exit 124（60s 逾時，無 HTTP 回應） |
| 15:13 | `aws ec2 describe-instances`（hwyuan profile） | **AccessDenied**：`voc-cancel-cred` policy explicit deny（ec2:DescribeInstances、eks:ListClusters、ssm:DescribeInstanceInformation 同） |
| 15:14 | 其他 profile：default／lab／academy | default=AuthFailure、lab=ExpiredToken（全部為已過期 STS 臨時憑証，無長期金鑰可刷新） |
| 15:14 | 出口 IP 核對 | `api.ipify.org` → **140.245.120.154**，與 RECOVERY.md §3 記錄的 SG 放行來源**一致** → 排除「本機出口 IP 變動」假說；封鎖原因為執行個體已停止／EIP 已變／環境下架【不確定，無法查證：EC2 API 被 deny】 |
| 15:15 | 替代路徑 | Tailscale 無任何 AWS 節點；DNS（control/node/k8s/api.hwyuan.uk）無記錄指向控制面；`~/.ssh/config` 無集群節點條目 → 無 SSH 路徑 |

旁證（非本包探測）：WORKPKG-DH.md 記錄 23 個對外端點（ALB／NLB／NodePort×16）全數不可達；WORKPKG-DM.md 記錄 kubectl 3 次 timeout＋AWS explicit deny；GNP-TEST.md（15:07）已開始出現相同 API timeout。

## 三、盤點結果

### 3.1 Completed pods（清理前基線，皆為文件記錄、非實時）

| 來源 | ns | 記錄 | 時間 |
|---|---|---|---|
| WORKPKG-DA.md §1 | demo | ~15 個 `nginx-585c5579f6-*` Completed（8h 前，chaos 測試殘留），分佈 3 worker | 12-16 ~14:50 |
| WORKPKG-CN.md §三.2 | hwyuan-portal | 7 個 `backend-887c84957-*` Completed（0/1，8h／108m 前），deployment 已收斂至新 RS `8b45d945f` | 12-16 ~15:00 |
| RECOVERY.md §9 | 全集群 | 85 pods：38 Running、**47 Completed**、0 Failed（13:08 臺北實測） | 12-16 13:08 |

→ 預估待清數量：**≥22**（demo 15＋portal 7）；全集群歷史峰值 47。实际數字待 API 恢復後以 `kubectl get pods -A --field-selector=status.phase=Succeeded` 重測。

### 3.2 節點磁碟（最近可驗證記錄：RECOVERY.md，12-16 13:08 臺北）

根碟已扩容至 30GB（4 顆 vol 全部成功），`df -h /`：

| 節點 | InstanceId | 使用率 |
|---|---|---|
| control（172.31.8.178／44.251.163.29） | i-089739bd5c907ece9 | 29G／6.5G used／**24%** |
| worker-1（172.31.38.199／34.222.228.228） | i-0be8fe69d3ce5fab2 | 29G／7.9G used／**28%** |
| worker-2（172.31.30.184／44.248.204.186） | i-09ea8faaf36422b4e | 29G／6.0G used／**22%** |
| worker-3（172.31.0.41／44.247.15.1） | i-0e7dea754142475b3 | 29G／5.8G used／**21%** |

- 四節點 DiskPressure=False（13:08 實測）。更早（扩容前）CLUSTER-STATUS.md 記錄 3/4 節點 DiskPressure=True，已由扩容＋`crictl rmi --prune` 修復。
- ⚠️ 此為 **2 小時前的舊數據**；其後 cluster 持續有工作負載活動（CN 部署、chaos 測試等），实际使用率可能已上升，無法實時驗證。
- 注意：本集群為 RKE2，containerd 資料目錄為 `/var/lib/rancher/rke2/agent/containerd`（非 `/var/lib/containerd`），runbook 已按實際路徑撰寫。

## 四、未解決事項

1. **Completed pods 清理未執行**（核心驗收未达成）：需待 cluster API 恢復（執行個體重新啟動／EIP 更新／憑証核發）後，依 `lab/CLUSTER-CLEANUP.md` runbook 執行；該檔含精確指令與驗證步驟。
2. **ns `gnp-bz-test` 清理**（GNP-TEST.md 移交）：含 3 个 pod，同樣待 API 恢復；已一併寫入 runbook。
3. **磁碟實時盤點**：需 API 恢復（`kubectl get --raw .../proxy/stats/summary`）或 SSM／SSH 路徑恢復。
4. **voclabs 憑証撤銷**（`voc-cancel-cred`）：非本包可解決；若環境為永久下架，上述清理與盤點應改列「環境回收」而非「集群維護」。
5. 舊腳本內建 IP 失效問題（CHAOS-TEST.md §遗留事项第 4 點）未处理，不在本包可寫範圍。
