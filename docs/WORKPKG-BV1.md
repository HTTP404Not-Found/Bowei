# WORKPKG-BV1：Lab session 又到期（voc-cancel-cred）→ 依 WORKPKG-UE 流程重開

日期：2026-12-17（CST）｜承接：UE（同日 05:19–05:55 第二次同模式事故）、BB3（_NODES→ConfigMap→CronJob 流程）、BO1（上游包，其 nginx HTTP 複測曾被本次憑證撤銷中斷）

## 背景

1. 17:36:55 Lab session 到期被平台收回 → STS 失效，AWS API 回 `policy/voc-cancel-cred` explicit deny → SSM tunnel（127.0.0.1:16443）中斷、`*.apps.hwyuan.uk`／console／LB 全部 timeout（BO1 回報）。
2. 17:52 `awslab-sync` 得 `expires=2026-12-17T17:36:55+08:00`（已過期）；勘查確認 `creds.json`（fetched_at 15:00）已失效、`awsacademy status` → LAB **stopped**（Canvas session 本身仍 alive）。
3. 根因與 UE 相同：session 到期 → voc-cancel-cred → 5 台 EC2 被平台停止。處置照 WORKPKG-UE §1–§6 流程。

## 處置步驟

| # | 動作 | 結果 |
|---|---|---|
| 1 | `awsacademy status`（XDG_CONFIG_HOME=/home/ubuntu/.hermes/bot-desktop/xdg） | AUTH ✓（session alive）、LAB ✗ stopped |
| 2 | `awsacademy start`（同一機制 encapsulates Vocareum `getawsstatus`→`startaws`→`getaws`；與 `lab_start_every3h.sh` watchdog 相同路徑，session.json cookies 仍有效） | Lab ready；remaining **3h59m40s**；budget 13%（$6.74/$50.00）；creds fetched_at 18:01:05、expiration **22:00:44+08:00** |
| 3 | `awslab-sync` → `aws sts get-caller-identity`（AWS_PROFILE=hwyuan） | `synced [hwyuan] aid=…5SYQMV region=us-west-2`；ARN `AROASR4A55IFLTYQX4KSC:user3871534=…`、account 175827184138 ✓ |
| 4 | `ec2 describe-instances`（Name tag） | 5 台全 **stopped**（InstanceId／私網 IP 與 UE 相同） |
| 5 | `ec2 start-instances` ×5 → 等 90s | 全 **running**；公網 IP 全數換新（下表） |
| 6 | `ssm describe-instance-information` | 5/5 **Online**（agent 3.3.4793.0） |
| 7 | SSM tunnel | port 16443 已由 session-manager（pid 1588932）LISTEN、pidfile 18:03 更新——watchdog 自動拉起，**未手動 restart**（同 UE 觀察）；kubectl 直通 |
| 8 | `kubectl get nodes` | **5 nodes Ready**，v1.37.3+rke2r1（control-plane/etcd：ip-172-31-8-178） |
| 9 | 端點驗證（见下表） | 全數通過 |
| 10 | `_NODES_FALLBACK` 更新（BB3 流程） | 见下节 |

### 節點與新公網 IP（AWS 權威值，18:03）

| 節點 | InstanceId | 私網 IP | 新公網 IP |
|---|---|---|---|
| hwyuan-control | i-089739bd5c907ece9 | 172.31.8.178 | **54.244.26.3** |
| hwyuan-worker-1 | i-0be8fe69d3ce5fab2 | 172.31.38.199 | **44.246.206.216** |
| hwyuan-worker-2 | i-09ea8faaf36422b4e | 172.31.30.184 | **16.147.16.167** |
| hwyuan-worker-3 | i-0e7dea754142475b3 | 172.31.0.41 | **34.222.164.27** |
| hwyuan-worker-kvm | i-0eacd984ee9376403 | 172.31.6.23 | **34.216.112.200** |

私網 IP 未變 → kubeconfig 免改（同 UE 結論）。worker IMDS hop limit=2（UE 所改）隨 metadata options 保留，ebs-csi-node 5/5 正常佐證生效。

## _NODES_FALLBACK 更新（照 WORKPKG-BB3 流程）

1. `hwyuan-site/tools/status_check.py`：`_NODES_FALLBACK` 五筆改為上表新 IP；兩处註解標明「2026-12-17 18:03 Lab 重啟後，WORKPKG-BV1 權威更新」。
2. 重生成 `lab/site-status/tools-configmap.yaml`：PyYAML literal block（`|-`）由 tools/ 兩檔重建，檔頭註記改 BV1；**round-trip 驗證 data 與來源檔位元組一致**（29,681 bytes）。
3. `kubectl apply` → `configmap/hwyuan-status-tools configured`；叢集內確認 5 個新 IP 已生效。
4. 觸發一輪：`kubectl create job hwyuan-status-check-bv1-180800 --from=cronjob/hwyuan-status-check -n site-demo` → **Complete（6s）**，報告寫回 ConfigMap `hwyuan-site`（18:06:56）。

## 驗證結果（全數通過）

**端點**（18:06 重測；17:5x 首測 console/grafana 503 為 pod 剛重啟尚未就緒，非 regression）：

| 端點 | 結果 |
|---|---|
| https://console.hwyuan.uk/ | **200** ✓ |
| https://console.hwyuan.uk/api/health | **200** ✓ |
| http://cloud.hwyuan.uk/ | **200** ✓ |
| http://cloud.hwyuan.uk/status | **200** ✓ |
| https://whoami.apps.hwyuan.uk/ | **200** ✓ |
| https://admin.hwyuan.uk/admin | **302** ✓（如設計） |
| https://grafana.hwyuan.uk/ | **302** ✓（如設計，對齊 UE 基準） |

**集群**：5 nodes Ready；146 Running／23 Completed（18:09）；ebs-csi-controller 2×5/5（RS `65ff7dfd75`，無 UE §5 漂移復發）、ebs-csi-node 5×3/3、efs-csi 全正常。

**狀態頁**：`curl http://cloud.hwyuan.uk/status` →「最近檢查：2026-12-17 18:06:56｜健康 **27**／非預期 0／不可達 0」🟢；`status-report.json` 之 NodePort IP 集合＝{54.244.26.3, 44.246.206.216, 16.147.16.167, 34.222.164.27, 34.216.112.200}（全為新值）。**排程輪實證**：18:10:03 排程輪（job `hwyuan-status-check-29958370`，7s）同样 🟢 27/27——綠燈穩定。

## 改动檔案

| 檔案 | 改动 |
|---|---|
| `hwyuan-site/tools/status_check.py` | `_NODES_FALLBACK` 换新 IP＋2 处註解 |
| `lab/site-status/tools-configmap.yaml` | 由 tools/ 兩檔重生成（BV1 檔頭註記，round-trip 驗證） |
| `docs/WORKPKG-BV1.md` | 本文件 |

叢集側：`configmap/hwyuan-status-tools`（apply）、一次性 Job `hwyuan-status-check-bv1-180800`（Complete）、`configmap/hwyuan-site`（Job 寫回三鍵）、EC2 start-instances ×5。未改 `STATUS-MATRIX.md`、未刪除或搬移任何檔案。

## 遗留問題與觀察

1. **既有殘留 pod（非本次 regression，與 UE 一致）**：7 Error（`ecr-secret-refresh`／`velero-cred-refresh` 16h 前排程輪失敗、`webhook-probe`）、1 ContainerStatusUnknown（`ua3-evict`）、1 Unknown（`ua4-imds-probe`）——他包殘留；下次 06:00 排程刷新應以新creds 成功，若 image pull 失敗可照 UE §6 手動觸發 refresh Job。
2. **n8n 2×OutOfcpu／nginx Pending**（ns `t-c8818350d02170d02680`）：BO1 已記錄之容量問題（0 ASG、CA `No expansion options`、4 worker vCPU 分配 83–99%），非本次重啟造成；BO1 的 nginx HTTP 複測可於本包恢復後重做。
3. **3 小時 loop 空窗風險**：15:00 輪 session 僅 2h36m → 17:36 到期、18:00 輪才補，產生 24 分鐘空窗（本次事故直接原因）。本輪 18:01 開始、session 4h（22:00 到期），21:00 輪可覆蓋；建議評估縮短為 2h 或事件驅動（watchdog：`lab_start_every3h.sh`，pid 1101088，仍在跑）。
4. `cloud.hwyuan.uk` 的 https 回 404（IngressRoute 只绑 web entrypoint）——UE 遗留，非 regression。
5. hop limit 架構決策（Lab 保 2 vs 恢复 1）仍待上游定案（UE 遗留 #1）。

## 合规声明

- **未呼叫 Vocareum `endaws`（End Lab）**；僅使用 `awsacademy status`／`start`（內部即 `getawsstatus`／`startaws`／`getaws` 同一組端點，session.json cookies 沿用既有 mechanism，未猜憑証）。
- 未印出任何金鑰；憑証僅经 `creds.json`（0600）→ `awslab-sync` 流程更新。
- 未刪除或搬移任何檔案；未修改 `STATUS-MATRIX.md`。
- 集群層變更全部可回退（ConfigMap 由來源檔重生成、IP 清單如本文件、Job 為一次性）。