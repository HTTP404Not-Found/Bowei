# Phase 3.7 壓力測試計畫（stress-test-plan）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 依據：tasks.md 3.7 DoD、`docs/phase3/chaos-tests.md` 3.7 節。
> 腳本：`hwyuan-operators/tests/phase3-stress-test.js`（k6）。
> 標記：`[待實測]` 需實際演練後回填；`【推定】` 為建議值，與實際情況不符時以實際為準。

## 1. 目標

驗證負載上升時的完整擴容鏈路：

**k6 加壓 → HPA 擴 Pod → Pod Pending → Cluster Autoscaler（CA）擴節點 → 新節點 Ready → node-attestor 驗證並標記**

並記錄 **Pending → Ready 時間**（DoD 要求）。

## 2. 壓測標的

| 項目 | 值 |
|---|---|
| 工具 | k6（`hwyuan-operators/tests/phase3-stress-test.js`） |
| 目標 URL | `http://<node ip>:30080`，經 `NODE_URL` 環境變數傳入 |
| 端點 | 入口網站／租戶 API 路徑（`ENDPOINT`，例如健康檢查或實際租戶 API）；若 30080 為 tcp-gateway 純 TCP listener，改用 `PROTO=tcp` |
| 情境 | ramping VU：10 VU 起、每 30 秒 +10 VU、最高 100 VU（`VUS_MAX`），達標後持續 10 分鐘（`SUSTAIN`），再降壓 1 分鐘 |

執行範例：

```bash
NODE_URL=http://44.247.27.229:30080 ENDPOINT=/healthz \
  k6 run hwyuan-operators/tests/phase3-stress-test.js

# 自訂峰值與持續時間：
NODE_URL=http://<node ip>:30080 VUS_MAX=150 SUSTAIN=15m k6 run hwyuan-operators/tests/phase3-stress-test.js
```

## 3. 前置條件

- [x] `metrics-server` 已部署（HPA 生效前提）——已確認：`lab/CLUSTER-STATUS.md`（2026-12-16）metrics-server Running；HPA 物件建立與指標鏈路已驗證（`lab/CHART-TEST.md`，cpu 0%→30%/70%），scale-up 驗證未完成 `[待實測]`
- [ ] 目標服務已設定 HPA（`kubectl get hpa -A` 可見；CPU 或自訂指標門檻【推定】70%）
- [ ] Cluster Autoscaler 正常運作（`kubectl -n kube-system logs deploy/cluster-autoscaler` 無报错）
- [ ] node-attestor 已部署且新節點驗證流程可用（未通過驗證的節點不可排程）
- [ ] 節點池有足夠 EC2 配額（避免 CA `MaxInstanceGroupSize` 或配額封死）
- [ ] 磁碟水位正常（先前觀測 DiskPressure=True 會直接阻塞部署與擴容，見 `docs/ISOLATION-TEST.md`）

## 4. 執行步驟（HPA→CA→attestor 驗証）

### 4.1 記錄基線

```bash
kubectl get hpa -A -o wide > baseline-hpa.txt
kubectl get nodes -o wide > baseline-nodes.txt
date -u +%FT%TZ   # 記錄壓測起始時間
```

### 4.2 啟動 k6 壓測

```bash
NODE_URL=http://<node ip>:30080 k6 run hwyuan-operators/tests/phase3-stress-test.js 2>&1 | tee k6-run.log
```

k6 會在 setup/teardown 輸出起止時間戳，作為 Pending→Ready 時間的對照基準。

### 4.3 監控與驗証（另開終端機，壓測期間每 15–30 秒執行）

**步驟 A：HPA 擴 Pod**

```bash
watch -n 10 'kubectl get hpa -A; kubectl get pods -A -o wide | grep -E "Running|Pending"'
```

- 驗証：目標 Deployment 副本數上升、新 Pod 進入 Running（或 Pending）。
- 記錄：HPA 觸發時間、副本數變化（起始→峰值）。

**步骤 B：CA 擴節點**

```bash
kubectl get nodes -o wide                       # 新節點出現、狀態
kubectl -n kube-system logs -l app=cluster-autoscaler --tail=50 -f
```

- 驗証：HPA 擴出的 Pod 因排不下而 Pending → CA 日誌出現 scale-up 事件 → 新節點 `Ready`。
- 記錄：**Pending Pod 出現時間 → 新節點 Ready 時間**（DoD 要求的 Pending→Ready 時間）。

**步骤 C：node-attestor 標記新節點**

```bash
kubectl get nodes --show-labels | grep <新節點名>
kubectl -n <attestor namespace> logs -l app=node-attestor --tail=100
```

- 驗証：新節點通過 attestor 驗證並被標記（正確 label／未被拒絕）；未通過驗證的節點維持不可排程。
- 記錄：attestor 標記完成時間、label 內容。

**步骤 D：k6 結果判讀**

```bash
grep -E 'errors|latency_ms|http_req' k6-run.log | tail -20
```

- thresholds：`errors rate<0.01`、`latency p(95)<500ms`（【推定】門檻，以 cost-model／SLA 文件為準）。

### 4.4 降壓後收縮驗證（選用）

壓測結束降 VU 後觀察 HPA 縮容與 CA 縮節點，確認收縮鏈路不誤殺（Pod 驅逐顺序、PDB 生效）。

## 5. 判準（Pass/Fail）

| # | 項目 | 判準 | 結果 |
|---|---|---|---|
| 1 | HPA 擴 Pod | 副本數上升且新 Pod 可排程 | 無法測（2026-12-16）：demo/nginx 無 HPA；`whoami-hpa-test` 因 whoami 容器缺 CPU request 取不到指標（`FailedGetResourceMetric: missing request for cpu`），副本數維持 2/2 |
| 2 | CA 擴節點 | 新節點出現且 Ready | 無法測：cluster-autoscaler 未部署（kube-system 僅見 rke2-coredns-autoscaler） |
| 3 | attestor 標記 | 新節點有正確 label／未被拒絕 | 無法測：node-attestor 未部署 |
| 4 | Pending→Ready 時間 | 有記錄；【推定】目標 ≤ 5 分鐘（EC2 啟動＋rke2 加入叢集＋attestor） | 無記錄（CA 未部署，無 Pending 事件） |
| 5 | 壓測期間品質 | 错誤率 <【推定】1%、p95 <【推定】500ms | **部分通過**（python 並發替代 k6，並發 20）：錯誤率 0%（三輪全部 200）✓；p95：30080＝390ms ✓、30081＝386ms ✓、30090＝585ms ✗（超過【推定】門檻；註：壓測自外部經公網 EIP，延遲含公網 RTT） |

## 6. 已知限制（Lab）

- Lab 節點數少，CA 行為（instance group、scale-down 延遲）可能與正式環境不同。
- 先前部署觀測到全節點 DiskPressure=True（見 `docs/ISOLATION-TEST.md`），壓測前須先紓緩磁碟，否則新 Pod 會被立即逐出、Pending→Ready 量測失真。
- 30080 在 `docs/EXPOSURE-SCAN.md` 掃描時為 CLOSED_REFUSED（服務未部署）；實際壓測前須先確认目標服務已上線。
- k6 腳本本體不含叢集側監控；步骤 A–C 的 kubectl 監控需人工或另接 prometheus/事件記錄。

## 7. 實測記錄（演練後回填）

2026-12-16 執行（k6 不可用→python3 並發替代，並發 20；CA／attestor 未部署，擴容鏈路無法測）：

| 項目 | 起始 | 完成 | 耗時 | 結果 |
|---|---|---|---|---|
| k6 壓測區間 | 06:11:58Z | 06:14:00Z | ~2 分（三輪：45s＋30s＋30s） | k6 二進位 SIGSEGV（v0.49.0／v0.55.0）→ python3 threading 替代，三輪標的 30080／30090／30081 |
| HPA 擴 Pod | — | — | — | 無法測：whoami 容器缺 CPU request（`FailedGetResourceMetric`）；demo/nginx 無 HPA |
| CA 擴節點（Pending→Ready） | — | — | — | 無法測：cluster-autoscaler 未部署 |
| attestor 標記 | — | — | — | 無法測：node-attestor 未部署 |
| 錯誤率／p95 | 06:11:58Z | 06:14:00Z | — | 錯誤率 0%（三輪全 200）✓；p95：30080＝390ms ✓、30081＝386ms ✓、30090＝585ms ✗（【推定】500ms 門檻；含公網 RTT） |

### 容量壓測補充（WORKPKG-HI，2026-12-16 16:16–16:37 CST；WORKPKG-MY 對照回填）

> 詳見 `docs/WORKPKG-HI.md`、`docs/phase3/chaos-tests.md` §3.7 同名小節。

- 44 個租戶預設規格 Pod（100m／128Mi）排程壓測：**上限 39/44**、Pending 全為 `Insufficient cpu`；每節點容量公式 `(allocatable−平台 requests)÷100m` 四臺全吻合（7／9／9／14）。
- 「10–20 租戶/節點」假設現況不成立（實測 7–14、平均 9.75）；idle 實際用量＜request 1–2% → 超賣空間數據，供 3.10／BL-029 配額修訂參照。
- **擴容鏈路（HPA→CA→attestor）仍無法測**：CA 未部署、attestor 未部署、0 ASG（JO 確認 `ec2:RunInstances` explicit deny）→ DoD「記錄 Pending 到 Ready 時間」無從取得；3.7 維持「部分」。

## 8. UA12 重測嘗試記錄（2026-12-17，WORKPKG-UA12）：3.7 壓力測試標「待處理」

依「失敗 3 次標待處理」規則，本輪 4 次 k6 嘗試均未產出有效壓測資料：

| # | 嘗試 | 結果 | 根因 |
|---|---|---|---|
| 1 | 本機 `k6` 二進位（`~/.local/bin/k6`） | `runtime: lfstack.push invalid packing` → `fatal error: lfstack.push` | 與 §7 SIGSEGV 同根因：**宿主為 arm64**、k6 二進位為 amd64，qemu 模擬下 Go runtime 崩潰 |
| 2 | `docker run grafana/k6/run` | `pull access denied` | 映像名筆誤（正解 `grafana/k6`） |
| 3 | `docker run grafana/k6`（v2.4.0 arm64 原生）＋ repo 原腳本 | `invalid build parameters: unknown dependency : k6/net`，`RUN1_EXIT=107`／`RUN2_EXIT=107` | 腳本 `import net from 'k6/net'` 於 v2.4.0 無法解析（僅 `PROTO=tcp` 分支使用） |
| 4 | 同 #3＋stub 副本（移除 `k6/net` import、`net.dial` 分支置 null） | RUN1／RUN2 全請求 `request timeout`、0 筆成功回應 | **Lab 終止**：2026-12-16 21:0xZ 起執行個體停止（30080 連線逾時、console 502、AWS 憑據撤銷 `voc-cancel-cred`）→ 壓測標的消失 |

- **3.7 判定：「待處理」**——壓測標的（demo/nginx 30080、whoami 30081）已不存在，無法產出新的錯誤率／p95 資料；§7 既有 python3 替代記錄（30080＝390ms ✓／30081＝386ms ✓／30090＝585ms ✗）仍為唯一實測數據。
- **環境恢復後重跑路徑**（供後續工作包）：① stub 副本在 `/tmp/ua12-k6/phase3-stress-test-ua12.js`（repo 原腳本未改）；② `docker run --rm -e NODE_URL=http://<node-ip>:30080 -e ENDPOINT=/ -e VUS_MAX=50 -e SUSTAIN=1m -v /tmp/ua12-k6:/scripts grafana/k6 run /scripts/phase3-stress-test-ua12.js`；③ **掛載目錄須 world-readable（755）**——本輪失敗 #4 教訓：hermes scratch 目錄為 700，容器非 root 使用者會 `permission denied`；④ `PROTO` 不設定（HTTP 模式，避開 `k6/net`）。
- **擴容鏈路證據（Lab 終止前取得，2026-12-16 21:05Z）**：
  - **HPA 機制實測生效**：`demo/whoami-hpa-test` events——`Scaled up ReplicaSet of deployment "whoami" from 4 to 5`（~20:29Z）、`SuccessfulRescale` → `New size: 4` → `New size: 2`（reason `All metrics below target`，~20:39Z）；當時 `cpu 27%/70%、min 2 max 5 current 2`。
  - 舊「HPA 無法測」根因已解除：whoami 容器已有 `cpu 100m` request（§7 `FailedGetResourceMetric: missing request for cpu` 不再適用）；`demo/nginx` 仍無 HPA（未變）。
  - CA／attestor 仍無法測：`cluster-autoscaler` 已部署（kube-system 1/1）但 **ASG＝0**（`describe-auto-scaling-groups` → 0）；node-attestor 未部署；`ec2:RunInstances` explicit deny（JO 確認）→ DoD「記錄 Pending→Ready 時間」仍無從取得。
  - **更正**：§7 表「CA 擴節點：無法測——cluster-autoscaler 未部署」已過時——CA 現已部署（惟無 ASG，擴縮行為仍無從觀察）。
- **§5 判準表更新**：壓測品質項——新 k6 資料未取得（標的消失），以 §7 python3 替代數據為參照；CA／attestor／Pending→Ready 諸項——仍無法測。
