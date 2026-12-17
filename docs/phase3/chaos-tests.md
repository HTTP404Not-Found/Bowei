# Phase 3 混沌測試設計（任務 3.5–3.7）

> 依據：tasks.md 3.5／3.6／3.7 DoD。標記：`[待實測]` 需實際演練後回填；`【推定】` 為建議值，與實際情況不符時以實際為準。
>
> 相關腳本：
> - 3.5：`hwyuan-operators/tests/chaos-control-node.sh`（既有）
> - 3.6：`hwyuan-operators/tests/phase3-chaos-az.sh`（本Phase新增，未執行）
> - 3.7：`hwyuan-operators/tests/phase3-stress-test.js`（k6，本Phase新增，未執行）；完整流程見 `docs/phase3/stress-test-plan.md`

---

## 3.5 混沌測試：控制節點

### 情境

終止控制節點（Lab：直接停止 EC2 `i-089739bd5c907ece9`；正式：ASG 補替）。

### 預期行為

| 對象 | 預期 |
|---|---|
| 租戶網站與 TCP 服務 | **持續可用**（kubelet 已與 API 建立連線，執行中的 pod 與已排定服務不依賴 API 存活性） |
| 入口網站（console） | 控制面全滅時顯示維護頁；部分可用時正常服務 `[待實測：需 1.5/1.6 部署維護頁]` |
| API 寫入（部署／擴縮） | 中斷，直到控制節點恢復 |
| 計費與事件 | 停機期間累積，恢復後**補齊**（DoD 要求） |
| 控制節點恢復 | ASG 自動補替（正式）；user-data 自動判斷 cluster-reset／S3 快照還原 |

### 判準（Pass/Fail）

1. 停機期間：租戶 NodePort 全部回 200 → **通過**；任一租戶服務不可達 → **失敗**。
2. 恢復時間 ≤ 目標 RTO【推定】30 分鐘（Lab 手工重啟；正式 ASG 路徑另測）→ 通過。
3. 恢復後：停機期間的計費記錄與事件無缺口（比對 DB 筆數／時間序列連續）→ 通過。
4. Argo CD 與租戶期望狀態（RDS）重新對齊一致 → 通過。

### 已知限制（Lab）

- Lab 控制節點**無 ASG**、無獨立 etcd 資料卷，只能模擬「停機→手工重啟＋cluster-reset」，無法驗證 ASG 自動補替。
- 入口網站維護頁需 1.5/1.6 部署後才能測；Lab 無 → 記為未驗證。

### 實測記錄（2026-12-16 演練回填）

> 方法：經 SSM RunShellScript 在控制節點 `i-089739bd5c907ece9`（PingStatus=Online、Agent 3.3.4793.0）執行 `systemctl restart rke2-server`，**未停止 EC2 執行個體**。共兩輪，並以 ~0.5 秒目標間隔背景監控（實際取樣約 4 秒／輪）：認證式 `kubectl get --raw=/readyz`＋3 個租戶 NodePort（30080／30081／30090）。

| 輪次 | 起始（UTC） | rke2-server 恢復 active | 服務級停機 | API 中斷 | 結果 |
|---|---|---|---|---|---|
| 第一輪（SSM CMD `3f3c0cd4-b204-48bb-8a6b-f8829ae95d10`） | 06:02:27.459Z | 06:02:52Z（journal） | ~24 秒 | 0 秒（見下方說明） | 通過* |
| 第二輪（SSM CMD `3c45107f-3aa8-472b-bf4c-2f595346992e`） | 06:06:57Z | 06:07:23Z（ActiveEnterTimestamp） | ~26 秒 | 0 秒（見下方說明） | 通過* |

\* **關鍵發現（方法限制）**：crictl（`--runtime-endpoint unix:///run/k3s/containerd/containerd.sock`）顯示 kube-apiserver／etcd static pod 容器創建時間早於兩輪重啟、且全程持續 Running（containerd-shim 在 unit 停止後存活）→ **`systemctl restart rke2-server` 不會終止控制面容器，API 從未被真正中斷**。監控期間 `/readyz` 60 個樣本全 OK、最大取樣間隔 3.99 秒（≈取樣週期）；3 個租戶 NodePort 全程 200、零失敗。因此「API 不可用時間＝0 秒」是重啟方式的產物；本輪驗證的是**服務級重啟＋租戶服務連續性**，未構成真正的控制面中斷測試。要量測真實 API 不可用時間需停 EC2 執行個體（任務限制：不得真停）→ 記為未驗證。

- 60 秒規則：兩輪 rke2-server 均在 ~26 秒內回到 active，未觸發補救 `systemctl start`。
- 恢復後驗證：4 節點 Ready（節點 uptime 無重啟，執行個體 `uptime -s=2026-12-16 04:30:20`）；既有 workload 完好（基線 125 pods，diff 僅見其他子代理新增，無刪除）；API 寫入測試通過（建立＋刪除 `ay-chaos-write-test` namespace，已隨手清理）。
- 判準 #3（計費／事件無缺口）、#4（Argo CD 重新對齊）：本輪未驗證【不確定】——需比對計費 DB 與 Argo CD sync 狀態，且相關資源由其他子代理操作中。

### 補充演練（2026-12-16 16:48–16:58 CST，WORKPKG-IK：cordon 安全演練）

> 詳見 `docs/WORKPKG-IK.md`。非破壞性代理演練：`kubectl cordon` 控制節點 `ip-172-31-8-178` 10 分 07 秒→觀察→uncordon；**未停止執行個體、未使 API 不可用**。

- 17 個取樣（~36 秒／次）**全數通過、0 失敗**：控制節點維持 Ready、`/readyz` 全程 ok、4 個租戶 NodePort（30080／30081／30082／30090）×5 節點公網 IP＝20 條探測路徑全程 200、控制節點上 17 個 pod **零驱逐零重建**。
- uncordon 後所有檢查恢復正常、API 寫入測試通過（測試 ns 已清理）。
- **方法定位（IK 判定）**：本輪驗證「控制節點自排程隔離後，租戶服務與控制面健康度不受影響」；3.5 DoD 的強度判準（真實停機下的 API 中斷時間、RTO、計費／事件補齊、Argo CD 對齊）**仍無法在「不得真停 EC2」限制下驗證**（與 AY 結論一致）→ 3.5 維持「部分」，本輪為補強證據而非完成。
- 附带發現（印證 BL-057）：既有文件與腳本引用之舊租戶 URL（`44.247.27.229:30080` 等）全數失效；探測位址以 `aws ec2 describe-instances` 實查為準。

---

## 3.6 混沌測試：AZ 故障

### 情境

停掉可用區 b 或 c 的全部節點；另測可用區 a（控制面所在區）故障時，在其他可用區從 S3 快照重建控制節點。

### 預期行為

| 對象 | 預期 |
|---|---|
| 入口網站（經 NLB） | **持續可用**：NLB 健康檢查剔除故障 AZ 節點，流量轉移到其他 AZ |
| 無狀態且副本數 ≥ 2 的租戶服務 | **持續可用**：剩餘 AZ 副本承接流量 |
| 有狀態單副本租戶服務 | 可能中斷至節點恢復（3.6 DoD 未要求，記錄即可） |
| AZ a（控制面）故障 | 依 `docs/runbooks/etcd-restore.md` 在其他 AZ 從 S3 快照重建控制節點 |

### 判準（Pass/Fail）

1. AZ 故障期間：入口網站 HTTP 200 → 通過。
2. AZ 故障期間：副本 ≥ 2 的無狀態租戶服務 HTTP 200（可從任意存活節點 NodePort 驗證）→ 通過。
3. 控制節點重建：依 runbook 完成，避免兩台控制節點並存（先確認舊 AZ 執行個體已終止或不會再啟動）→ 通過。
4. **RTO 記錄（DoD 核心）**：
   - EBS 應用 RTO：AZ 故障起始 → 租戶服務跨 AZ 可用。
   - 控制節點 RTO：控制面中斷 → API 可寫入＋平台元件 Healthy。

### 已知限制（Lab）

- Lab 為**單一 Region 內有限 AZ 分佈**（未做多 AZ 對稱拓撲），無法真實停掉「AZ b 或 c 全部節點」；腳本以 `TARGET_AZ` 參數設計，正式多 AZ 環境才能完整演練。
- Lab 控制節點在單一執行個體上，AZ a 故障重建只能以「重啟原執行個體」近似。

### 實測記錄（演練後回填）

| 項目 | 起始時間 | 恢復時間 | RTO | 結果 |
|---|---|---|---|---|
| EBS 應用（租戶服務跨 AZ） | — | — | — | **不做**（理由見下） |
| 控制節點重建（S3 快照） | — | — | — | **不做**（理由見下） |

**「不做」理由（2026-12-16 評估）：**

1. **任務限制**：不得真停執行個體；且控制節點無 ASG，停掉後只能手工拉起，風險不對稱。
2. **控制面單點**：control（`i-089739bd5c907ece9`）與 worker-3 同在 us-west-2c——「AZ c 故障」＝同時打掉控制面＋1 個 worker，等同 3.5 的停機版，無法 Separate 出 AZ 變數。
3. **拓撲感知缺失**：實測 4 節點 `topology.kubernetes.io/zone` label 全空；whoami 2 副本集中在同一節點（worker-3）。停任何一個 worker AZ 都會直接驅逐該節點上其他子代理（OpenCost／SUC 等）正在運行的 workload，且副本不會跨 AZ 承接——測試結果注定失敗、無驗證價值。
4. **無 NLB**：入口網站為 NodePort 直連，判準 #1「NLB 健康檢查剔除故障 AZ」在 Lab 無從測起。
5. 若未來要在正式環境演練：需先補節點 zone label或改用 AWS provider 拓撲感知、副本分散（topologySpreadConstraints）、NLB 前置，再執行 `phase3-chaos-az.sh`（其 `TARGET_AZ` 預設 `us-west-2b` 與本叢集實況不符，需改參數）。

### 監測模式演練回填（2026-12-16 17:19–17:25 UTC，WORKPKG-JI：cordon AZ-b 唯一節點）

> 詳見 `docs/WORKPKG-JI.md`。以 `kubectl cordon ip-172-31-30-184`（worker-2，us-west-2b **唯一節點**——排程層面等同「AZ b 故障」）模擬、觀察 ~5 分鐘後 uncordon；未停執行個體、未 drain。

- **32/32 取樣全 200、零失敗**：4 個 NodePort（30080／30081／30090／30082）公網探測全程 200；cordoned 節點上 28 個 Running pod 全程 0 驱逐、0 重啟；新 pod 正確避開 cordoned 節點（排至 `ip-172-31-6-23`）；descheduler 期間 3 輪均 Complete、無 Evicted。
- **重要更正（推翻上方已知限制 #3）**：JI 實測 `topology.kubernetes.io/zone` label **全有值**（worker-1=us-west-2a、worker-2=us-west-2b、worker-3／worker-kvm／control=us-west-2c）——「4 節點 zone label 全空」記載已過時；Lab 實際為 **3 AZ 分佈**（2a／2b 各 1 節點、2c 3 節點），非單一 AZ。
- **拓撲風險實證**：hwyuan-portal backend／frontend 為**單副本且都在 worker-2（2b）**→ 真 AZ b 故障會中斷入口網站（印證「拓撲感知缺失／副本未分散」限制仍成立）。
- **判準對照（JI §4）**：#1 入口網站 🟡（NLB 健康檢查剔除故障 AZ 仍無法測）；#2 副本≥2 服務 🟡（cordon 不驅逐既有 pod，驗證價值有限）；#3 控制節點重建 **不做**（任務限制不得真停機）；#4 RTO：本輪服務零中斷→應用層 RTO≈0 秒，但反映「排程隔離」而非「節點真死」，**不回填 RTO 表**。
- **判定**：3.6 維持「部分」——真 AZ 故障（停掉全部節點）與控制節點跨 AZ 重建在 Lab 不可行；本輪為監測模式補強證據。

---

## 3.7 壓力測試

### 情境

k6 對入口網站／租戶 API 加壓 → 觸發 HPA 擴 Pod → 觸發 Cluster Autoscaler 擴節點 → node-attestor 標記新節點。

### 壓測設計【推定】

- 工具：k6；情境：HTTP 階段加壓（例如 10 VU 起、每 30 秒 +10 VU，最高 100 VU，持續 10 分鐘）。
- 目標端：入口網站 API 與至少一個租戶服務。
- 監控：`kubectl get hpa`、`kubectl get nodes`、CA 事件（`kubectl -n kube-system logs` cluster-autoscaler）、attestor 標記（節點 label）。

### 預期行為

1. 負載上升 → CPU/自訂指標超過 HPA 門檻值 → Pod 擴充。
2. Pod Pending（無足夠節點）→ CA 偵測 → 申請新執行個體 → 節點 Ready。
3. 新節點經 node-attestor 驗證後標記為可排程（未通過驗證的節點不排程）。
4. 記錄 **Pending → Ready** 的時間（DoD 要求）。

### 判準（Pass/Fail）

1. HPA 按预期擴 Pod（副本數上升）→ 通過。
2. CA 擴出新節點且節點 Ready → 通過。
3. attestor 完成標記（新節點有正確 label／未被拒絕）→ 通過。
4. Pending→Ready 時間有記錄；【推定】目標 ≤ 5 分鐘（EC2 啟動＋rke2 加入叢集＋attestor）。
5. 壓測期間租戶服務錯誤率 <【推定】1%、p95 延遲 <【推定】500ms → 通過（門檻值以 cost-model／SLA 文件為準）。

### 已知限制（Lab）

- Lab 節點數少，CA 行為可能與正式環境不同；HPA 需先部署 metrics-server 才有效 `[待確認]`。
- k6 腳本：`hwyuan-operators/tests/phase3-stress-test.js`（已存在、未執行）；執行步骤與監控指令見 `docs/phase3/stress-test-plan.md`。

### 實測記錄（演練後回填）

2026-12-16 以 python3 並發壓測（k6 二進位在本機 SIGSEGV 崩潰，v0.49.0／v0.55.0 皆然）執行三輪，並發 20：

| 項目 | 起始 | 完成 | 耗時 | 結果 |
|---|---|---|---|---|
| HPA 擴 Pod | — | — | — | 無法測：`whoami-hpa-test` 因容器缺 CPU request 取不到指標（`FailedGetResourceMetric`）；demo/nginx 無 HPA |
| CA 擴節點（Pending→Ready） | — | — | — | 無法測：cluster-autoscaler 未部署 |
| attestor 標記 | — | — | — | 無法測：node-attestor 未部署 |

壓測數據（全部 HTTP 200、錯誤率 0%）：

| 標的 | 窗口（UTC） | 時長 | 請求 | rps | p50 | p95 | p99 |
|---|---|---|---|---|---|---|---|
| 30080（demo/nginx） | 06:11:58–06:12:43 | 45s | 2491 | 54.93 | 358.5ms | 390.5ms | 418.5ms |
| 30090（portal frontend） | 06:12:48–06:13:18 | 30s | 1111 | 36.40 | 540.0ms | 585.2ms | 613.4ms |
| 30081（whoami） | 06:13:30–06:14:00 | 30s | 1662 | 54.75 | 360.6ms | 386.1ms | 395.2ms |

判準 #5：錯誤率 0%＜1% ✓；p95 30080／30081 ＜500ms ✓、30090＝585ms ✗（【推定】門檻；延遲含外部→公網 EIP 的 RTT，基線單請求 ~357ms）。詳見 `lab/CHAOS-TEST.md` 與 `docs/WORKPKG-AY.md`。

### 容量壓測補充（2026-12-16 16:16–16:37 CST，WORKPKG-HI：Pod 排程上限實測）

> 詳見 `docs/WORKPKG-HI.md`。`hl-bench` ns 內建 44 個租戶預設規格 Pod（requests 100m／128Mi）做排程壓測，測完刪除、0 殘留；**無 node autoscaler**→Pending 不会觸發擴節點，容量上限為硬上限。

- **實測排程上限＝39/44**（39 Running、5 Pending，Pending 原因全部 `Insufficient cpu`、0 memory）；39 個排入 Pod 吃掉 4 臺 worker 總餘量 4.040 vCPU 的 **96.5%**，與靜態預測 `floor(4.040/0.1)＝40` 僅差 1。
- **每節點容量公式經實測驗證**：`單節點可排 Pod 數 ≈ (allocatable − 平台 requests) ÷ 100m`，四臺節點全部吻合（7／9／9／14）；平台元件已佔 28–63%，是密度最大消耗者。
- **「10–20 租戶/節點」假設：現況共享叢集不成立**，實測 7–14、平均 9.75；即使節點全空，100m/Pod 規格下「20」端任何情境不可達（除非降 request 至 ≤80m 或加大機型）。瓶頸 100% 是 CPU requests；idle 租戶實際用量＜request 的 1–2%（超賣空間的實測支撐，供 3.10 成本模型與配額修訂 BL-029 參照）。
- **與 3.7 DoD 的關係**：本輪為容量／排程上限壓測，**擴容鏈路（HPA→CA→attestor、Pending→Ready 時間）仍無法測**（CA／attestor 未部署，與 AY 輪結論一致）→ 3.7 維持「部分」。
