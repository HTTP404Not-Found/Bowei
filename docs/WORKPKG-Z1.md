# WORKPKG-Z1 — Lab session 重啟復原（voc-cancel-cred 事故後，W7c 交接）

日期：2026-12-17 09:36–09:50（台北）｜執行位置：本機（非 Lab IDE host）｜流程依據：`docs/WORKPKG-UE.md`／`docs/WORKPKG-DK.md` §前置事故

## 前置事故（W7c 確認）

- 舊 SSM tunnel 僵死、公網 6443 timeout（RC2 後節點 SG 已無公網 6443 inbound，屬预期）、`ssm:StartSession` 遇 `policy/voc-cancel-cred` explicit deny。
- 本包接手時 Vocareum session 已由外部重新 Start（09:26 台北，剩餘 239 分鐘），STS 已可用；EC2 5 台仍全部 stopped。

## 處置

### 1. Vocareum（合規：只查／取憑証，未碰 endaws）

| 步驟 | 結果 |
|---|---|
| `a=getawsstatus` | **ready**（session 已重啟，无需 startaws） |
| `a=getaws` | 取得新 STS（session end 2026-12-17T05:35:52Z＝13:35 台北，剩餘約 3h58m） |
| 寫回 `creds.json`（0600，未印金鑰）→ `awslab-sync` | `[hwyuan]` 同步完成（aid 末 6 碼 …PO7NQN） |
| `sts get-caller-identity` | ✓ Account 175827184138（voclabs assumed-role） |

### 2. EC2 啟動

- `describe-instances` → 5 台全部 stopped → `start-instances` → 約 80 秒後全部 running；私網 IP 未變，公網 IP 全換新：

| 節點 | InstanceId | 私網 IP | 新公網 IP |
|---|---|---|---|
| hwyuan-control | i-089739bd5c907ece9 | 172.31.8.178 | 34.221.244.62 |
| hwyuan-worker-1 | i-0be8fe69d3ce5fab2 | 172.31.38.199 | 44.255.175.198 |
| hwyuan-worker-2 | i-09ea8faaf36422b4e | 172.31.30.184 | 52.24.253.196 |
| hwyuan-worker-3 | i-0e7dea754142475b3 | 172.31.0.41 | 35.93.57.123 |
| hwyuan-worker-kvm | i-0eacd984ee9376403 | 172.31.6.23 | 35.88.204.144 |

- kubeconfig `server:` 指向 SSM tunnel（127.0.0.1:16443），**无需修改**。
- worker IMDS `hop-limit=2`（WORKPKG-UE 設定）跨 stop/start  persists → `ebs-csi-node` 5/5 節點正常，本次无需重調。

### 3. SSM 與 tunnel

- `describe-instance-information` → registered=5 / **online=5**（agent 3.3.4793.0）。
- 09:39 檢查發現 watchdog 已自動拉起新 tunnel（pid 770913、pidfile 存在且可用）；依任務指示仍執行 `ssm-k8s-tunnel.sh restart` → stop 舊 pid、新 tunnel pid 773623，30s 內就緒。

### 4. 驗證（09:50）

- `kubectl get nodes`：**5/5 Ready**（首輪輪詢即全 Ready），RKE2 v1.37.3+rke2r1；control 帶 `control-plane,etcd` taint。
- 集群 pod tally：**137 Running**、23 Completed；非 Running/Completed 共 11 個，全部為既有殘留（見下）。
- 關鍵 workload：backend、grafana 3/3、prometheus-stack、loki-0、demo/postgres、cluster-autoscaler、efs-csi、ebs-csi-node 5/5、ebs-csi-controller 全部 Running，**零异常**。
- 端點驗証：

| URL | 結果 |
|---|---|
| https://console.hwyuan.uk/ | **200** ✓ |
| http://cloud.hwyuan.uk/ | **200** ✓ |
| https://whoami.apps.hwyuan.uk/ | **200** ✓ |
| https://admin.hwyuan.uk/admin | **302** ✓ |
| https://grafana.hwyuan.uk/ | **302** ✓ |

## 遗留／备注

1. **grafana 短暂 liveness crash loop**：節點重啟後 grafana 启动慢，liveness probe 連續失敗被 kill（restart 6→7）；约 2 分鐘後自行穩定為 3/3，端點回 302（登入導向，与 UE 包一致）。未改 probe 設定。
2. 非 Running pod 明細（皆非本次造成，多為事故窗口或他包殘留）：
   - `ecr-secret-refresh`／`velero-cred-refresh` Error ×6（7h44m 前，事故窗口歷史記錄；下一輪排程會刷新）
   - `metrics-server-5d445d8849-pvm28` Pending（旧 RS 殘留 pod，86m 前；現行 RS `778787f9b` pod 1/1 Running、APIService True）
   - `kyverno-reports-controller` CrashLoopBackOff（20h，既有問題）
   - `t-test/demo-nginx` CrashLoopBackOff、`ua4-imds-probe`、`webhook-probe`、`ua3-evict/ua3-lr-writeburst`（他包測試殘留，UE 包已記錄）
3. 公網 6443 timeout 為 RC2 後的設計狀態（SG 無 inbound），非故障；kubectl 一律走 SSM tunnel。

## 合规声明

- **未呼叫 Vocareum `endaws`（End Lab）**；只用 `getawsstatus`／`getaws`（本次 status=ready，未觸發 `startaws`）。
- 未印出任何金鑰；憑証僅经 `creds.json`（0600）→ `awslab-sync` 流程更新。
- **未修改 STATUS-MATRIX.md**；未刪除或搬移任何檔案；本包僅新增 `docs/WORKPKG-Z1.md`。
- 集群層零变更（未 patch／未調度／未改 probe）；tunnel 依指示 restart，生命週期由 pidfile 管理。
