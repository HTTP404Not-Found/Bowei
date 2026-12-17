# WORKPKG-AY — Phase 3.5 控制節點混沌／3.6 評估／3.7 輕量壓測

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16（UTC）｜叢集：RKE2 4 節點（control `i-089739bd5c907ece9`＋worker×3，us-west-2，`v1.37.3+rke2r1`）
> 依據：`docs/phase3/chaos-tests.md`、`docs/phase3/stress-test-plan.md`、`hwyuan-operators/tests/chaos-control-node.sh`
> 限制遵守：**未停止任何 EC2 執行個體**；控制節點僅經 SSM `systemctl restart rke2-server`；未觸碰其他子代理資源（OpenCost／etcd 快照／SUC 相關）；未做 teardown。

## 一、做了什麼

### 3.5 控制節點混沌（SSM 重啟 rke2-server）— 已執行

- 前置確認：SSM `DescribeInstanceInformation` → 控制節點 PingStatus=Online、AgentVersion 3.3.4793.0；基線 4/4 節點 Ready、`readyz` 通過、125 pods 快照（`/tmp/ay-baseline-pods.txt`）。
- 執行：兩輪 SSM RunShellScript `systemctl restart rke2-server`：
  - 第一輪 CMD `3f3c0cd4-b204-48bb-8a6b-f8829ae95d10`，T0=06:02:27.459Z；
  - 第二輪 CMD `3c45107f-3aa8-472b-bf4c-2f595346992e`，T0≈06:06:57Z。
  - 兩輪 `GetCommandInvocation` 均 Status=Success；rke2-server 分別於 ~24 秒、~26 秒內回到 active（未觸發 60 秒補救 `systemctl start`）。
- 監控：背景監控腳本（`ay-chaos-monitor2.sh`，0.5 秒目標間隔、實際取樣 ~4 秒／輪、180 秒）：認證式 `kubectl get --raw=/readyz`＋3 個租戶 NodePort（30080／30081／30090）。
- 結果：`/readyz` 全程 OK（60 樣本、最大間隔 3.99 秒≈取樣週期）；3 個租戶 URL 全程 200、零失敗。
- **關鍵發現（方法限制）**：crictl 顯示 kube-apiserver／etcd static pod 容器創建早於重啟、全程持續 Running（containerd-shim 存活）→ **`systemctl restart rke2-server` 不終止控制面容器，API 從未被真正中斷**。「API 不可用時間＝0 秒」是重啟方式的產物；本輪實際驗證的是服務級重啟與租戶服務連續性，未構成真正的控制面中斷測試。量測真實不可用時間需停 EC2 執行個體（任務限制：不得真停）→ 記為未驗證。
- 恢復後驗證：4 節點 Ready（節點無重啟）；workload 完好（diff 僅其他子代理新增、無刪除）；API 寫入測試通過（建立＋刪除 `ay-chaos-write-test` ns，已清理）。

### 3.6 AZ 故障 — 評估後「不做」

理由（詳見 `docs/phase3/chaos-tests.md` 3.6 實測記錄）：

1. control 與 worker-3 同在 us-west-2c；「AZ c 故障」＝同時打掉控制面，無 ASG 補替，且任務限制「不得真停」。
2. 停 worker-1／worker-2 模擬 2a／2b 故障會驅逐其他子代理正在運行的 workload（OpenCost／SUC 等）。
3. 實測 4 節點 `topology.kubernetes.io/zone` label 全空 → K8s 無 AZ 拓撲感知；whoami 2 副本集中在同一節點（worker-3／2c）→ AZ 故障必然整組中斷，結果注定失敗、無驗證價值。
4. 無 NLB（入口網站為 NodePort 直連），判準 #1「入口網站經 NLB 持續可用」在 Lab 無從測起。

### 3.7 輕量壓測 — 已執行（python 替代 k6）

- k6 在本機不可用：v0.49.0 與 v0.55.0 二進位均 `SIGSEGV`（Go runtime）崩潰 → 改用 python3 threading＋urllib 並發壓測（`ay-stress.py`），並發 20、每輪 30–45 秒（符合任務限制）。
- 三輪結果（全部請求 HTTP 200、錯誤率 0%）：

| 標的 | 窗口（UTC） | 時長 | 請求數 | rps | p50 | p95 | p99 | max |
|---|---|---|---|---|---|---|---|---|
| `44.251.163.29:30080`（demo/nginx） | 06:11:58–06:12:43 | 45s | 2491 | 54.93 | 358.5ms | 390.5ms | 418.5ms | 1397.9ms |
| `44.251.163.29:30090`（portal frontend） | 06:12:48–06:13:18 | 30s | 1111 | 36.40 | 540.0ms | 585.2ms | 613.4ms | 665.3ms |
| `34.222.228.228:30081`（whoami） | 06:13:30–06:14:00 | 30s | 1662 | 54.75 | 360.6ms | 386.1ms | 395.2ms | 414.7ms |

- 判準 #5 判定：錯誤率 0%＜1% ✓；p95：30080／30081 ＜500ms ✓，30090＝585ms ✗（超過【推定】門檻）。註：壓測自外部機器經公網 EIP，延遲含公網 RTT（基線單請求 ~357ms），叢集內視角應更低【不確定】。
- 擴容鏈路（判準 #1–#4）：**無法測** — demo/nginx 無 HPA；`whoami-hpa-test` 因 whoami 容器缺 CPU request 取不到指標（`FailedGetResourceMetric`）；cluster-autoscaler／node-attestor 未部署。
- 觀察：`hpa-test` namespace（其他子代理建立）於壓測期間消失——非本工作包所為，僅記錄。

## 二、產出

- 本檔、`lab/CHAOS-TEST.md`（執行記錄）。
- 回填 `docs/phase3/chaos-tests.md`（3.5 實測記錄新增、3.6／3.7 記錄表）與 `docs/phase3/stress-test-plan.md`（判準表、已知限制、實測記錄）。
- 壓測／監控腳本與原始結果（scratch，非倉庫範圍）：`ay-stress.py`、`ay-stress-30080.json`、`ay-stress-30090.json`、`ay-stress-30081.json`、`ay-chaos-monitor.sh`／`.log`、`ay-chaos-monitor2.sh`／`.log`。

## 三、未解決事項

- 真實控制面中斷時間（3.5 判準 #1 的強度）需 EC2 停機演練，待營運者＋使用者雙重確認後執行。
- 3.5 判準 #3（計費／事件無缺口）、#4（Argo CD 對齊）未驗證【不確定】。
- 3.7 判準 #1–#4 需先：為目標容器補 CPU request／設 HPA、部署 cluster-autoscaler 與 node-attestor。
- 節點 zone label 全空 → 拓撲感知調度與 3.6 的前置條件。
- 30090 p95 585ms 超門檻：是否判 Fail 取決於 SLA 定義（門檻為【推定】）。
- 既有腳本（`chaos-control-node.sh`、`phase3-chaos-az.sh`、`phase3-stress-test.js` 範例）內建 IP 已失效（EIP 變更），未更新（不在本工作包可寫範圍）。