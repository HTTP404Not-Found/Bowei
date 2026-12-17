# CHAOS-TEST — Phase 3 混沌／壓測演練記錄（工作包 AY）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16（UTC）｜執行者：子代理 AY｜叢集：RKE2 4 節點（control `i-089739bd5c907ece9`＋worker×3，us-west-2a/2b/2c，`v1.37.3+rke2r1`）
> 限制遵守：未停止任何 EC2 執行個體；未觸碰其他子代理資源；未做 teardown。
> 設計文件：`docs/phase3/chaos-tests.md`、`docs/phase3/stress-test-plan.md`；工作包報告：`docs/WORKPKG-AY.md`。

## 0. 環境前置確認

| 項目 | 結果 |
|---|---|
| SSM 可用性 | `DescribeInstanceInformation`：PingStatus=Online、AgentVersion 3.3.4793.0 → **可用** |
| SSM 執行能力 | `send-command`／`get-command-invocation` 測試回 `Status: Success`（含 `systemctl is-active rke2-server`） |
| 基線健康 | 4/4 節點 Ready；`kubectl get --raw='/readyz'` → ok；125 pods 快照（`/tmp/ay-baseline-pods.txt`） |
| 租戶服務基線 | 30080（demo/nginx）／30081（whoami）／30090（portal frontend）全 HTTP 200 |

## 1. 3.5 控制節點混沌（SSM 重啟 rke2-server）

### 執行

| 輪次 | SSM CommandId | T0（UTC） | rke2-server 恢復 active | 服務级停機 |
|---|---|---|---|---|
| 1 | `3f3c0cd4-b204-48bb-8a6b-f8829ae95d10` | 06:02:27.459Z | 06:02:52Z | ~24 秒 |
| 2 | `3c45107f-3aa8-472b-bf4c-2f595346992e` | ≈06:06:57Z | 06:07:23Z（ActiveEnterTimestamp） | ~26 秒 |

命令（SSM RunShellScript，於控制節點執行）：

```bash
systemctl restart rke2-server
sleep 20
systemctl is-active rke2-server
```

兩輪均在 60 秒內恢復 → 未觸發補救 `systemctl start`。執行個體本身未重開（`uptime -s=2026-12-16 04:30:20`）。

### 監控（`ay-chaos-monitor2.sh`，180 秒、0.5 秒目標間隔、實際取樣 ~4 秒）

探測：認證式 `kubectl get --raw='/readyz'`＋無認證 healthz＋3 個租戶 NodePort。

| 序列 | 樣本數 | 失敗 | 最大取樣間隔 |
|---|---|---|---|
| API_READYZ | 60 | 0 | 3.99 秒（≈取樣週期） |
| 30080／30081／30090（各） | 60 | 0（全 200） | 3.99 秒 |

### 關鍵發現：API 從未被真正中斷

- crictl（`--runtime-endpoint unix:///run/k3s/containerd/containerd.sock`）顯示 kube-apiserver（container `27a27c5e971ec`）與 etcd（container `4aee0fadc5c61`）創建時間早於兩輪重啟、全程 Running（ATTEMPT=1／0）。
- journal 顯示 unit 停止後 containerd-shim 存活（"left-over process … Ignoring"）→ **`systemctl restart rke2-server` 只重啟 rke2-server 服務本體，static pod 容器不受影響**。
- 結論：「API 不可用時間＝0 秒」是重啟方式的產物，非控制面韌性證據。要測真實中斷需停 EC2 執行個體（本任務限制不得真停）→ **記為未驗證**。
- 本輪實际驗證到的：服務級重啟 ~24–26 秒恢復、租戶服務全程可用、重啟後集群完整。

### 恢復後驗證

- 4/4 節點 Ready，conditions 無异常。
- Pod diff（基線 125 → 演練後）：無刪除；仅見其他子代理新增（descheduler、opencost、hpa-test 等）。
- API 寫入測試：`kubectl create ns ay-chaos-write-test` → 成功；`delete` → 成功（已隨手清理，無 teardown 残留）。

### 判準對照（chaos-tests.md 3.5）

| # | 判準 | 結果 |
|---|---|---|
| 1 | 停機期間租戶 NodePort 全 200 | 通過（但無真實停機窗口，驗證強度有限） |
| 2 | 恢復時間 ≤ RTO【推定】30 分鐘 | 通過（服務級 ~26 秒；真實控制面 RTO 未測） |
| 3 | 計費／事件無缺口 | 未驗證【不確定】 |
| 4 | Argo CD 重新對齊 | 未驗證【不確定】 |

## 2. 3.6 AZ 故障 — 評估後「不做」

理由：

1. 任務限制「不得真停」；控制節點無 ASG，停掉只能手工拉起，風險不對稱。
2. control 與 worker-3 同在 us-west-2c：「AZ c 故障」＝同時打掉控制面＋1 worker，無法分离 AZ 變數。
3. 4 節點 `topology.kubernetes.io/zone` label 全空；whoami 2 副本集中在 worker-3 單節點 → 停任何 worker AZ 都會驅逐其他子代理 workload 且副本無法跨 AZ 承接，結果注定失敗。
4. 無 NLB（NodePort 直連），判準 #1 無從測起。

未來若要演練：先補 zone label／拓撲感知、副本分散（topologySpreadConstraints）、NLB 前置，再調整 `phase3-chaos-az.sh` 的 `TARGET_AZ`（預設 `us-west-2b` 與實況不符）。

## 3. 3.7 輕量壓測

### 工具：k6 不可用 → python3 並發替代

- k6 v0.49.0 與 v0.55.0 二進位在本機均 `SIGSEGV`（Go runtime：`lfstack.push`／`runtime.netpoll`）→ 無法使用。
- 替代：`ay-stress.py`（python3 threading＋urllib），並發 20、每輪 30–45 秒（符合任務限制 30–60 秒、並發 ≤20）。

### 結果（全部 HTTP 200、錯誤率 0%）

| 標的 | 窗口（UTC） | 時長 | 請求 | rps | p50 | p95 | p99 | max |
|---|---|---|---|---|---|---|---|---|
| `44.251.163.29:30080`（demo/nginx） | 06:11:58–06:12:43 | 45s | 2491 | 54.93 | 358.5ms | 390.5ms | 418.5ms | 1397.9ms |
| `44.251.163.29:30090`（portal frontend） | 06:12:48–06:13:18 | 30s | 1111 | 36.40 | 540.0ms | 585.2ms | 613.4ms | 665.3ms |
| `34.222.228.228:30081`（whoami） | 06:13:30–06:14:00 | 30s | 1662 | 54.75 | 360.6ms | 386.1ms | 395.2ms | 414.7ms |

原始 JSON：scratch `ay-stress-30080.json`／`ay-stress-30090.json`／`ay-stress-30081.json`。

### 判準對照（stress-test-plan.md §5）

| # | 判準 | 結果 |
|---|---|---|
| 1 | HPA 擴 Pod | 無法測：whoami 容器缺 CPU request（`FailedGetResourceMetric: missing request for cpu`）；demo/nginx 無 HPA |
| 2 | CA 擴節點 | 無法測：cluster-autoscaler 未部署 |
| 3 | attestor 標記 | 無法測：node-attestor 未部署 |
| 4 | Pending→Ready ≤5 分鐘【推定】 | 無記錄（無 Pending 事件） |
| 5 | 錯誤率 <1%、p95 <500ms【推定】 | **部分通過**：錯誤率 0% ✓；p95 30080／30081 ✓、30090＝585ms ✗ |

註：壓測自外部機器經公網 EIP，延遲含公網 RTT（基線單請求 ~357ms）；30090 的 p95 超標可能部分源於 frontend 應用層延遲，叢集內視角需重測【不確定】。

## 4. 遺留與建議

1. 真實控制面中斷演練（EC2 stop＋SSM 拉回）需營運者＋使用者雙重確認後單獨排程。
2. 3.7 擴縮容鏈路：先為目標容器補 CPU request＋HPA、部署 cluster-autoscaler／node-attestor，再重測判準 #1–#4。
3. 節點補 `topology.kubernetes.io/zone` label（或 reliance on AWS cloud provider）為 3.6 前置。
4. 既有腳本（`chaos-control-node.sh`、`phase3-chaos-az.sh`、`phase3-stress-test.js`）內建 IP 已失效（EIP 變更：control `44.247.27.229`→`44.251.163.29`、worker-1 `184.35.35.55`→`34.222.228.228`），未更新（不在本工作包可寫範圍）。
5. k6 在本機崩潰屬環境問题【不確定】；未來可嘗試其他版本或容器內執行。