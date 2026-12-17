# WORKPKG-UE — Lab session 重啟復原（voc-cancel-cred 事故，2026-12-17 第二次）

日期：2026-12-17 05:19–05:55（台北）｜執行位置：本機（非 Lab IDE host）｜流程依據：`docs/WORKPKG-DK.md` §前置事故

## 前置事故

- 05:18 狀態：STS 可回 Account 175827184138，但 `ssm:StartSession` 被 `policy/voc-cancel-cred` explicit deny；SSM tunnel（127.0.0.1:16443）refused；console 504、grafana 502、whoami/cloud timeout。
- `~/.local/state/awsacademy/creds.json` fetched_at 停在 01:12（已過期）。
- Vocareum `a=getawsstatus` → **Lab stopped**：session 到期被平台收回，與 WORKPKG-DK 前置事故同模式。

## 處置

### 1. Vocareum 重啟（合規：只 start、不 end）

| 步驟 | 結果 |
|---|---|
| `a=getawsstatus` | stopped |
| `a=startaws` | success，剩餘時間 240 分鐘 |
| `a=getaws` | 取得新 STS（expires 2026-12-17T09:19:44+08:00） |
| 寫回 `creds.json`（0600，未印金鑰）→ `awslab-sync` | `~/.aws/credentials` `[hwyuan]` 同步完成 |
| `sts get-caller-identity` | ✓ Account 175827184138（voclabs assumed-role） |

### 2. EC2 啟動

- `describe-instances` → 5 台全部 stopped → `start-instances` → 75 秒後全部 running。
- 公網 IP 全換新（下表）；私網 IP 未變 → kubeconfig 走 SSM tunnel（127.0.0.1:16443）**無需修改**。

| 節點 | InstanceId | 私網 IP | 新公網 IP | IMDS hop limit |
|---|---|---|---|---|
| hwyuan-control | i-089739bd5c907ece9 | 172.31.8.178 | 34.222.254.229 | 未更動 |
| hwyuan-worker-1 | i-0be8fe69d3ce5fab2 | 172.31.38.199 | 54.184.208.149 | **1→2（本次改）** |
| hwyuan-worker-2 | i-09ea8faaf36422b4e | 172.31.30.184 | 35.91.194.117 | **1→2（本次改）** |
| hwyuan-worker-3 | i-0e7dea754142475b3 | 172.31.0.41 | 35.88.208.87 | **1→2（本次改）** |
| hwyuan-worker-kvm | i-0eacd984ee9376403 | 172.31.6.23 | 52.37.42.193 | **1→2（本次改）** |

### 3. SSM 與 tunnel

- `describe-instance-information` → registered=5 / **online=5**（第一轮輪詢即全上線）。
- `ssm-k8s-tunnel.sh restart` 回報「port 16443 已被其他程序佔用，不啟動」：排查發現 05:21（creds 更新後）已有新 SSM process 佔住 16443 且可用（疑似 watchdog 自動拉起）→ 不 kill，直接以 `kubectl get nodes` 實測：**5 節點 Ready**（control 带 `control-plane,etcd` taint），tunnel 無需重建。
- 備註：script pidfile（`/tmp/ssm-k8s-tunnel.pid`）不存在，tunnel 生命週期管理與 script 不一致，屬既有問題（見 WORKPKG-RC2）。

### 4. Pod 回復 — 結構性堵點（本包主要發現）

**症狀**：`backend`、`loki-0`、`prometheus-0`、`demo/postgres` 卡在 EBS PVC mount；4 台 worker 的 `ebs-csi-node` CrashLoopBackOff（ebs-plugin：`GetInstanceIdentityDocument` context deadline exceeded）。

**根因**：worker 節點 IMDS `HttpPutResponseHopLimit=1`（WORKPKG-UA3 DoD 0.20 實測值）→ Pod→IMDS 需 2 跳 → ebs-csi-node 無法初始化。另實測 node `spec.providerID` 為 `aws` spec 且 **API 不可變**，無法用 providerID 補丁繞過。

**这正是 WORKPKG-LH §5 標記的架構矛盾**：「架構 §13 要求 worker 節點 hop=1，但 module 需 2 … 建議：Lab 保持 2，或上線真 IRSA 後再改 1」。Lab 環境 lab role 無法自掛 OIDC provider → IRSA 不可行。

**處置**：4 台 worker `modify-instance-metadata-options --http-tokens required --http-put-response-hop-limit 2`（control 未動）→ `ebs-csi-node` **5/5 節點全 3/3 Running** → 全部 EBS PVC mount 恢復。

### 5. ebs-csi-controller 漂移清理

- 恢復期間曾試把 controller 暫移到 control 節點（hop=1 時期的權宜）；但 Git 真值（git-source `0be8b48`，`platform/ebs-csi`）為 **os-only**，ArgoCD selfHeal 部分回退後殘留「有 control-plane selector、缺 toleration」的不可調度漂移（RS `59f4785c5c` 2 副本 Pending、`FailedScheduling: untolerated taint`）。
- 以 JSON merge patch 移除漂移 key，收斂回 Git 狀態：RS `65ff7dfd75` **2/2 Ready（5/5 容器）**，調度於 worker-1/worker-2（hop=2 下 IMDS 可用）。ArgoCD `platform-ebs-csi` 現為 Synced（live == Git）。

### 6. 憑証刷新鏈路驗證

- 手動觸發 `ecr-secret-refresh`（hwyuan-portal）與 `velero-cred-refresh`（velero）：**兩個 Job 均 Completed**（pod：`ecr-refresh-manual-ue-qm9x5`、`velero-cred-manual-ue-gz9lz`，保留作為證據）。
- 03:48–03:49 的 6 個 Error pod 為事故窗口歷史記錄（下次排程 06:00 即刷新）。
- Velero kopia maintain job 最新一輪 **Complete**（hop=2 生效前兩輪 Error）。

### 7. 清理

- force-delete 舊 ReplicaSet 殘留記錄 `backend-8d458b4d4-94g48`（ContainerStatusUnknown；替代 pod `backend-8d8bd6f99-pxndl` 1/1 Running，含 UC 包 v11）。

## 證據（05:55 驗証）

- `kubectl get nodes`：5 節點 Ready，RKE2 v1.37.3+rke2r1。
- 集群 pod tally：**131 Running**、20 Completed；其餘非 Running 均為歷史 Error/CronJob 記錄與他包測試殘留（t-test/demo-nginx ImagePullBackOff、ua4-imds-probe、webhook-probe）。
- 關鍵 workload：backend 1/1、grafana 3/3、prometheus-kube-prometheus-stack-0 2/2、loki-0 2/2、demo/postgres 1/1、cluster-autoscaler 1/1、efs-csi-controller 3/3、ebs-csi-node 5/5（3/3）、ebs-csi-controller 2/2（5/5）。
- 端點驗証：

| URL | 結果 |
|---|---|
| https://console.hwyuan.uk/ | **200** ✓ |
| https://admin.hwyuan.uk/admin | **302** ✓ |
| http://cloud.hwyuan.uk/ | **200** ✓ |
| https://whoami.apps.hwyuan.uk/ | **200** ✓ |
| https://grafana.hwyuan.uk/ | **302** ✓ |
| https://console.hwyuan.uk/api/health | **200** ✓ |

## 遗留问题／备注

1. **hop limit 架構決策（需上游定案）**：本次依 WORKPKG-LH §5 建議把 4 台 worker 改回 hop=2，**回退了 WORKPKG-UA3 DoD 0.20 的實測狀態**。若隔离 DoD 要求恢復 worker hop=1，下次節點重啟後 ebs-csi-node／cluster-autoscaler 會再次失效（既有 PVC mount 與已跑 pod 不受影響）。根本解為 IRSA（Lab 不可行）。
2. `cloud.hwyuan.uk` 的 **https 回 404**：IngressRoute `hwyuan-site-cloud`（ns site-demo）只绑 web entrypoint，WORKPKG-SC 的驗証方式即 http；非本次 regression。
3. `kyverno-check-legacy-policies`（Error）：Kyverno 升级稽核 job，legacy policy 未遷移 CEL 時的預期非零輸出，與本次事故無關。
4. t-test/demo-nginx ImagePullBackOff、ua4-imds-probe、webhook-probe：他包測試殘留，未處理。
5. ArgoCD `platform-ebs-csi` 已 Synced；本次對該 Deployment 的所有手動 patch 均已收斂回 Git（無殘留漂移）。

## 合规声明

- **未呼叫 Vocareum `endaws`（End Lab）**；只使用 `getawsstatus`／`startaws`／`getaws`。
- 未印出任何金鑰；憑証僅经 `creds.json`（0600）→ `awslab-sync` 流程更新。
- **未刪除或搬移任何檔案**；本包僅新增 `docs/WORKPKG-UE.md`。
- **未修改 STATUS-MATRIX.md**。
- 集群層變更全部可回退：hop limit（4 台 worker，改回 1 即可還原 UA3 狀態）、ebs-csi-controller（已收斂回 Git 狀態）。