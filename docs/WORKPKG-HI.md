# WORKPKG-HI：3.7 容量壓測 — Pod 排程上限實測、實際佔用與「10–20 租戶/節點」假設驗證

> 執行日期：2026-12-16（CST，UTC+8），量測時間 16:16–16:37
> 執行者：subagent（工作包 HI）
> 範圍：專用 namespace `hl-bench` 內建立 44 個租戶預設規格 Pod 做排程壓測＋輕量負載量測；測完刪除 ns（已驗證 NotFound、0 殘留）。**僅新增 `docs/WORKPKG-HI.md`**；`docs/WORKPKG-GL.md`、`docs/WORKPKG-AZ.md`、`docs/cost-model.md` 等一律唯讀引用，未修改、未刪除、未搬移任何檔案。
> 限制遵守：負載刻意做輕（負載階段僅 8 Pod × 100m 上限 × 約 95 秒，遠低於「20 Pod × 100m」量級）；未寫入任何金鑰；同一步驟未失敗 3 次（失敗 1 次：首次 apply 只提交 34/44，重試即補齊，見 §四.1）。
> 環境：RKE2 `v1.37.3+rke2r1`，5 節點（1 control-plane＋4 worker，皆 t3.large 2 vCPU／8 GiB）；**無 node autoscaler**（僅 coredns autoscaler，只擴縮 coredns 副本、不加節點）→ Pending Pod 不會觸發擴節點，容量上限為硬上限。

---

## 一、結論

1. **實測排程上限＝39/44**：在 `hl-bench` 建 44 個租戶預設規格 Pod（requests 100m／128Mi、limits 1／1Gi，即 tenant chart LimitRange 預設值），**39 個 Running、5 個 Pending**；Pending 原因全部是 `Insufficient cpu`（0 個 `Insufficient memory`）。39 個排入的 Pod 合計吃掉 3.9 vCPU requests＝壓測前 4 臺 worker 總餘量 4.040 vCPU 的 **96.5%**，與靜態預測 `floor(4.040/0.1)＝40` 僅差 1（逐節點取整所致）。

2. **每節點容量公式經實測驗證**：`單節點可排 Pod 數 ≈ (allocatable − 平台元件 requests) ÷ 100m`，四臺節點全部吻合：
   | 節點 | 平台 requests | 公式預測 | 實測排入 |
   |---|---|---|---|
   | ip-172-31-38-199 | 1,250m（62.5%） | 7.5 | **7** |
   | ip-172-31-0-41 | 1,090m（54.5%） | 9.1 | **9** |
   | ip-172-31-30-184 | 1,055m（52.8%） | 9.45 | **9** |
   | ip-172-31-6-23（新節點，平台元件較少） | 565m（28.3%） | 14.35 | **14** |
   → **租戶密度完全由「節點還剩多少 requests 空間」決定**；平台元件已佔 28–63%，是密度的最大消耗者。

3. **「10–20 租戶/節點」假設：現況共享叢集不成立，實測 7–14、平均 9.75**：
   - 3.10 基準 3 臺 worker（`docs/cost-model.md` §1 的 1 個 control-plane＋3 臺 worker 的配置）：實測排入 **25 個＝8.33 租戶/節點**，與 WORKPKG-GL 靜態推算的 25.95→約 26 個（8.7/節點）**一致（差異 3.7%）**，但**低於 cost-model §3「10–20」假設的下限**。
   - 全 4 臺 worker：39 個＝**9.75/節點**，仍低於 10–20 假設；只有平台元件少的近空節點（6-23）單獨達標（14）。
   - **即使節點全空也到不了 20**：allocatable 2 vCPU ÷ 100m＝理論 20，但每臺節點固定跑系統元件（實測 3 臺基準 worker 平均 1.132 vCPU＝56.6%）；專屬節點若只剩最小 system DaemonSet（約 0.25 vCPU【推定】），上限約 **17–18/節點**。**「20」這端在 100m/Pod 規格下任何情境都不可達**，除非把每租戶 request 降到 ≤80m 或節點機型加大。
   - **記憶體從不是瓶頸**：負載最重的節點（6-23，14 Pod）只吃掉 1,792 MiB＝其記憶體餘量的 23.9%；Pending 原因無一是 memory。**瓶頸 100% 是 CPU requests**。

4. **實際佔用遠低於 requests（idle 租戶）**：39 個 Running 的空閒租戶 Pod（sleep）合計 **CPU 0m**（metrics-server 解析度下）、**單個最大 3Mi**（≤ requested 128Mi 的 2.3%）。即：idle 租戶的實際用量 < request 的 1%（CPU）／~2%（記憶體）。**排程瓶頸是「帳面 requests」不是「實際用量」**——這正是超賣（overcommit）的空間，也是 GL「配額是上限不是保留」論點的實測支撐。

5. **負載下租戶會吃到 limit 上限**：8 個 busy-loop Pod（limit 100m）實測每個 **100–101m＝100–101% of limit**（CFS 節流精確生效）；節點 CPU% 上升約 10–20 個百分點（含共享叢集其他負載的雜訊）。含意：若 10–20 租戶/節點**同時活躍**，每節點需 1–2 vCPU 實際算力＝t3.large 的 50–100%＋平台元件 → **必產生 contention／throttling**；「10–20 租戶」只有在「平均用量遠低於配額、尖峰不重疊」下才可行，與 `pricing.md` §2.4 前提一致。

6. **無 autoscaler＝硬天花板**：5 個 Pending Pod 等待期間（數分鐘）沒有任何節點被加入；叢集容量到頂後新租戶直接排不進去。在導入 cluster-autoscaler／Karpenter 或建立手動擴節點 runbook 之前，**不應該對外承諾「10–20 租戶/節點」的彈性擴容**。

7. **水數與建議（摘要，詳見 §三）**：建議把 cost-model §3 密度假設由「10–20」下修為「**8–12（實測，共享池）／上限 14–17（近空或專屬節點）**」；運營水位以 requests 計：<60% 正常、60–75%  YELLOW（準備擴節點）、75–85% RED（暫停新租戶部署）、>85% 立即擴。若要守住 10–20 密度，最大槓桿是**降低平台元件 requests**（現佔 56.6%），其次才是加節點或下修每租戶 request。

---

## 二、證據

### 2.1 方法

- **Namespace**：`hl-bench`（無 `platform.hwyuan.uk/tenant` 標籤 → 不受 tenant VAP／Kyverno `t-*` 政策管轄；PSA enforce=baseline）。測完 `kubectl delete ns hl-bench`，實查 `NotFound`、全叢集 0 個 hl-bench Pod。
- **Phase A（排程容量）**：44 個裸 Pod，規格＝tenant chart LimitRange 預設（requests 100m／128Mi、limits 1／1Gi），映像 `busybox:1.36`（叢集已快取），指令 `sleep 7200`（idle、零實際負載）。一次 apply，輪詢至穩定。
- **Phase B（idle 實際佔用）**：對 39 個 Running Pod 取 `kubectl top pods`（間隔 45 秒取樣 2 次）＋ `kubectl top nodes`。
- **Phase C（輕量負載）**：刪除 8 個 idle Pod（每節點 2 個）釋放 800m requests，建 8 個 busy-loop Pod（`while true; sha1sum /dev/zero`，requests 100m／128Mi、**limits 100m／256Mi**），執行約 95 秒，取樣 `kubectl top nodes`（t+40s／t+85s）與 `kubectl top pods`。總附加算力 ≤0.8 vCPU×95s，遠低於任務上限示例（20 Pod×100m）。
- 量測工具：`kubectl`（KUBECONFIG 僅本機使用、未入檔案）、`kubectl top`（metrics-server）。原始輸出存 `~/.hermes/profiles/mian/cache/scratch/hl-bench/`（暫檔，不入 repo）。

### 2.2 壓測前快照（16:16 CST）

| 節點 | 角色 | allocatable CPU | 平台 requests | 餘量 CPU | allocatable MEM | 平台 requests | 餘量 MEM | 現有 Pod 數 |
|---|---|---|---|---|---|---|---|---|
| ip-172-31-0-41 | worker | 2.000 | 1,090m（54.5%） | **0.910** | 7,816.2Mi | 1,164Mi（14.9%） | 6,652.2Mi | 22 |
| ip-172-31-30-184 | worker | 2.000 | 1,055m（52.8%） | **0.945** | 7,816.2Mi | 1,286Mi（16.5%） | 6,530.2Mi | 23 |
| ip-172-31-38-199 | worker | 2.000 | 1,250m（62.5%） | **0.750** | 7,816.2Mi | 1,488Mi（19.0%） | 6,328.2Mi | 29 |
| ip-172-31-6-23 | worker | 2.000 | 565m（28.3%） | **1.435** | 7,776.2Mi | 264Mi（3.4%） | 7,512.2Mi | 11 |
| ip-172-31-8-178 | control-plane | 1.600 | 1,575m（98.4%） | 0.025 | 6,816.2Mi | 2,616Mi | 4,200.2Mi | 17 |

4 臺 worker 合計餘量：**4.040 vCPU／27,022.8 MiB（26.39 GiB）**。靜態預測（tenant 預設 100m／128Mi）：CPU-bound ≈40 個、mem-bound ≈211 個 → **預期 CPU 瓶頸、約 40 Pod**。control-plane 已 98.4% 佔滿且帶 taint，不排入租戶 Pod（Pending 事件證實：`1 node(s) had untolerated taint(s), 4 Insufficient cpu`）。

### 2.3 Phase A：排程結果（16:17–16:27 CST）

- 首次 apply（16:17:32–16:17:49）提交 34/44（10 個未落地，疑似 API server 過載／webhook 瞬間故障，見 §四.1）；第二次 apply 補齊 10 個（16:25–16:26）。
- **最終：44 建 → 39 Running／5 Pending**（bench-39…43）。
- **每節點分佈（Running）**：

| 節點 | 排入 Pod | 吃掉 requests | 佔該節點餘量 | 佔其記憶體餘量 |
|---|---|---|---|---|
| ip-172-31-6-23 | **14** | 1.400 vCPU | 97.6% | 23.9%（1,792Mi） |
| ip-172-31-0-41 | **9** | 0.900 vCPU | 98.9% | 17.3%（1,152Mi） |
| ip-172-31-30-184 | **9** | 0.900 vCPU | 95.2% | 17.6%（1,152Mi） |
| ip-172-31-38-199 | **7** | 0.700 vCPU | 93.3% | 14.2%（896Mi） |
| 合計 | **39** | 3.900 vCPU | 96.5%（3.9/4.04） | 18.5% |

- **Pending 事件**（5 個，節點數分鐘內反覆重發）：
  `0/5 nodes are available: 1 node(s) had untolerated taint(s), 4 Insufficient cpu. preemption: 0/5 nodes are available: 1 Preemption is not helpful for scheduling, 4 No preemption victims found for incoming pod.`
  → 唯一瓶頸是 CPU requests；無 preemption 候選（無高優先順序 Pod 可擠）。
- **時效**：已排程 Pod 於建立後約 10–20 秒內 Running（busybox 已快取、免 pull）；Pending Pod 於建立後**數秒內**即收到 FailedScheduling 事件，其後隨 scheduler requeue 週期性重發；等待期間**無節點被自動加入**（無 autoscaler）。
- 排程器行為：以 requests 剩餘空間為準把每臺 worker 填到 93–99%（LeastAllocated 傾向），填滿即轉 Pending——**與 §一.2 公式逐節點吻合（7.5→7、9.1→9、9.45→9、14.35→14）**。

### 2.4 Phase B：idle 租戶實際佔用（16:27–16:28 CST）

| 量測 | 結果 |
|---|---|
| 39 個 Running idle Pod 的 `kubectl top pods`（2 次取樣，間隔 45s） | **合計 CPU 0m**；單個最大 **3Mi**（多數 0–1Mi） |
| 對比 requests | 39 Pod 帳面請求 3.9 vCPU／4,992Mi；實際 <1% CPU、≤2.3% 記憶體 |
| `kubectl top nodes`（39 Pod 執行中 vs 壓測前） | CPU% 基本不動：0-41 24%→23%、30-184 16%→13%、38-199 20%→26%、6-23 7%→3%（共享叢集雜訊 ≥ 變化量）；記憶體各節點 ±100Mi 內波動 |

→ **idle 租戶對節點的實際算力／記憶體幾乎零貢獻**；「每節點能塞幾個租戶」純粋是 scheduler 帳面（requests）問題。注意 metrics-server 解析度有限（idle Pod 報 0m／0Mi），實際每 Pod 記憶體足跡為數 MiB 級（節點級記憶體增量同樣趨近 0）。

### 2.5 Phase C：輕量負載（16:28:00–16:29:36 CST）

- 刪除 8 個 idle Pod（每節點 2 個）→ 建 8 個 busy-loop Pod（limit 100m）→ **8/8 於 40 秒內全部排入並 Running**（釋放的 800m requests 正好容納）。
- `kubectl top pods`（t+85s）：**load-00…07 每個 100–101m**＝精確頂到 100m limit（CFS 節流），記憶體 0Mi（busybox sha1sum 足跡低於解析度）。
- `kubectl top nodes`（t+40s／t+85s，每節點 2 個負載 Pod＝+200m）：

| 節點 | 壓測前 | t+40s | t+85s |
|---|---|---|---|
| ip-172-31-0-41 | 23% | 42% | 37% |
| ip-172-31-30-184 | 13% | 28% | 21% |
| ip-172-31-38-199 | 26% | 45% | 36% |
| ip-172-31-6-23 | 3% | 15% | 14% |

  理論增量＋10pp（200m/2vCPU）；實測＋12–22pp，超出部分為共享叢集其他租戶負載波動（雜訊）。**沒有任何節點因本測試接近飽和**（峰值 45%），符合「不做太重負載」約束。
- 含意：租戶在負載下會**吃到 limit 為止**；若把 10–20 租戶/節點全部設為 active（各自跑到 100m），單節點需 1–2 vCPU 實際算力＝t3.large baseline 的 50–100%，疊上平台元件後**必然 contention／throttling**。t3.large 為 burstable 機型，持續高載下的 credit／節流通行為**本包未驗證**【不確定】（見 §四.3）。

### 2.6 與既有分析對照

| 來源 | 假設／推算 | 本包實測 | 判定 |
|---|---|---|---|
| `docs/cost-model.md` §3 | 10–20 租戶 pod/節點 | 共享池 7–14、平均 9.75；3 臺基準 8.33 | **不成立（低於下限）**，需下修為 8–12 |
| WORKPKG-GL §2.7（靜態） | 3 臺基準餘量 2.595 vCPU → 約 26 Pod（8.7/節點） | 3 臺實排 25 Pod（8.33/節點） | **吻合（差 3.7%）**，靜推可信 |
| WORKPKG-GL §2.4 | 平台元件佔 3 臺 worker 56.75% | 實查 52.8–62.5%（平均 56.6%） | 吻合 |
| WORKPKG-GL §2.7 | worker 若套用 0.26 kubelet 保留 → allocatable 1.6 vCPU | 未測（敏感度） | 推算餘量 4.04→約 2.44 vCPU → 上限約 24 Pod（−38%），**承諾密度前必須先定案保留參數** |
| WORKPKG-AZ（HPA 實測） | metrics-server 供數正常、HPA 可擴縮 | 本包 `kubectl top` 供數正常（idle 0m 屬解析度而非故障：同批 load Pod 測得 100m） | 一致 |

---

## 三、水數與建議

### 3.1 密度假設修正（建議回填 `docs/cost-model.md` §3，本包未改）

| 情境 | 建議密度假設（100m/Pod） | 依據 |
|---|---|---|
| 共享池、現況平台負載（52–63% requests 已被平台佔） | **8–12 租戶/節點** | 實測 7–14、平均 9.75；3 臺基準 8.33 |
| 近空節點（平台元件 <30%） | 上限 **14–16** | 6-23 實測 14；公式 (2−0.565)/0.1＝14.35 |
| 專屬節點（僅最小系統元件） | 上限 **17–18**【推定】 | (2−0.25)/0.1；「20」不可達 |
| worker 套用 kubelet 保留後（alloc 1.6 vCPU） | 共享池降至 **6–10** | 敏感度推算（GL §2.7），未實測 |

### 3.2 運營水數（以每 worker 的 CPU requests 佔用計，建議納入 portal/quota 告警）

| 水位 | 動作 |
|---|---|
| <60% | 正常（現況平台負載即在此帶：52.8–62.5%） |
| 60–75% | YELLOW：準備擴節點、審視平台元件 requests |
| 75–85% | RED：**暫停新租戶部署**（ResourceQuota／准入告警），新 Pod 會直接 Pending |
| >85% | 立即擴節點或降平台佔用；實測顯示填到 93–99% 即零餘量、無搶佔候選 |

理由：實測 96.5% 餘量被吃光後完全無彈性（無 autoscaler、無 preemption victim）；保留 15–25% 餘量給突發、系統 DaemonSet 升級與 descheduler 操作空間。

### 3.3 若必須兌現 10–20 租戶/節點（按槓桿大小排序）

1. **降平台元件 requests（最大槓桿）**：現佔 3 臺基準 worker 的 56.6%（3.405 vCPU）。每節點省 300m → 每節點 +3 租戶（8.7→11.7）。需先盤點元件（calico／coredns／monitoring／logging／opencost／descheduler 等）的 requests 構成（本包未拆解，見 §四.6）。
2. **加節點**：每臺新 t3.large（共享池負載下）≈ +8–10 租戶容量；近空部署 ≈ +14。成本 $64.4/月/臺（cost-model 邊際單價）。10 租戶/節點 × 3 臺需 30 Pod ＞ 現況 25 → 至少 +1 臺或搭配槓桿 1。
3. **下修每租戶 request（100m→50m）**：密度倍增，但實測負載下 Pod 會頂到 limit——50m request＋100m limit 時 20 租戶同時 active＝2 vCPU＝節點飽和＋burstable 節流風險；且 CPU 超賣過度會拖慢所有租戶。**不建議單獨使用**，須搭配用量監控與 fair-use。
4. **先定案 worker kubelet 保留**（GL §三.2 未決）：套用後容量 −38%，任何密度承諾前必須先做，否則數字會再變。

### 3.4 定價關聯（引用 GL，不重算）

- 實測密度 8.33–9.75 租戶/節點 → 每租戶分攤節點成本 ≈ **$6.6–7.7/月**（$64.4 ÷ 密度），對 shared-std $29 月價仍有毛利空間——**前提是平均用量遠低於配額**（GL：≤45% 配額，即 ≤約 900m）。
- 本包實測支援 GL 的核心論點：配額（如 shared-std 4 vCPU）是**上限不是保留**；idle 租戶實際用量 <1% requests，但排程按 requests 記帳——**賣配額時須同時賣 fair-use／用量監控**，否則尖峰重疊即 throttling。
- 在 autoscaler 落地前，對外承諾應以「硬容量＋人工擴節點 runbook」表述，不應承諾彈性。

---

## 四、未解決事項

1. **首次 apply 只提交 34/44**（10 個 Pod 物件未落地，第二次 apply 補齊）：與 control-plane requests 98.4% 飽和、WORKPKG-AZ 未解 #3/#5 記載的 kyverno vpol webhook（failurePolicy=Fail）瞬間故障一致；壓測後段另觀察到 Pod 清單查詢在 API 負載下出現不一致（部分物件短暫缺席又出現）。**控制面飽和本身就是容量風險**，建議在承諾任何密度 SLA 前先擴 control-plane／降平台 requests／修 webhook 穩定性。
2. **Kata runtimeClass 未測**：本包 Pod 走預設 runc（`hl-bench` 無 tenant 標籤）。若租戶隔離採用 Kata（GL §三.1 提及），每租戶實際開銷與排程行為可能不同，需另行 benchmark。
3. **t3.large burstable credit／節流通行為未驗證**：負載測試僅 95 秒、節點峰值 45%，未觸及持續高載；「10–20 租戶同時 active」的節流後果屬推算【不確定】。
4. **記憶體壓力／驅逐行為未測**：本次記憶體餘量充足（最高只用 23.9%）；Burstable QoS Pod 在節點記憶體壓力下的驅逐順序未驗證。
5. **單節點飽和測試未做**（按「不做太重負載」約束）：把單臺節點填到 100% requests 並觀察系統元件（DaemonSet）是否受影響，未測。
6. **平台元件 requests 構成未拆解**：56.6% 的佔用分佈到哪些元件、哪些可下調，本包未做（槓桿 3.3.1 的前提）。
7. **metrics-server 解析度**：idle／輕載 Pod 報 0m／0Mi；更細的 per-Pod 足跡需 cAdvisor 原始指標或更長觀測視窗。
8. **本包建議值未回填**任何檔案：`docs/cost-model.md` §3 密度假設、運營水數、portal 告警閾值均屬建議，需 owner 確認後另開工作包落地（本包僅新增本檔案）。

---

## 五、驗收對照

| 驗收項 | 狀態 | 位置 |
|---|---|---|
| 建 N 個 Pod、實測能排多少／何時 Pending | ✅ 44 建 → 39 排入／5 Pending（`Insufficient cpu`，數秒內判定） | §2.3 |
| 量 CPU／memory 實際使用 | ✅ idle：0m／≤3Mi per Pod；負載：100–101m per Pod（頂 limit）；節點級 CPU%／MEM% 對照 | §2.4、§2.5 |
| 「10–20 租戶/節點」假設 vs 實測 | ✅ 實測 7–14（平均 9.75；3 臺基準 8.33）→ 假設不成立，建議下修 8–12 | §一.3、§2.6、§3.1 |
| vs GL「約 26 Pod 上限」 | ✅ 3 臺基準實排 25（GL 靜推 26）→ 吻合 | §2.6 |
| 水數與建議 | ✅ 密度修正＋運營水數＋槓桿排序＋定價關聯 | §三 |
| 專用 ns `hl-bench`、測完刪除 | ✅ 已驗證 `NotFound`、全叢集 0 殘留 | §2.1 |
| 不做太重負載 | ✅ 負載階段 8 Pod×100m×95s（≤0.8 vCPU 短時），節點峰值 45% | §2.5 |
| 只新增 `docs/WORKPKG-HI.md`，未刪／搬任何檔案 | ✅ | §六 |
| 繁體中文臺灣用字、不寫金鑰 | ✅ 全文無憑證內容；kubeconfig 未重現 | — |
| 同一步驟失敗 3 次即停手 | ✅ 失敗 1 次（首次 apply 34/44），重試成功 | §四.1 |
| 工作量 ≤60 次模型呼叫 | ✅ 約 15 次 | — |

## 六、產出檔案

| 檔案 | 動作 |
|---|---|
| `docs/WORKPKG-HI.md` | 新增（本檔） |

未修改／刪除／搬移其他任何檔案。壓測原始輸出（nodes.json、pods-pre.json、phaseA-pods.txt、top-*.txt、creation-times.txt 等）存於 `~/.hermes/profiles/mian/cache/scratch/hl-bench/`（暫檔，24h 自動清理，不入 repo）。

---

## 附錄：重現指令（kubeconfig 不入檔案）

```bash
export KUBECONFIG=~/hwyuan/lab/kubeconfig.yaml   # 本機路徑，勿外流

# 0) 壓測前快照
kubectl get nodes -o json                        # allocatable
kubectl get pods -A -o json                      # 各節點平台 requests（Python 彙總）
kubectl top nodes

# 1) Phase A：44 個租戶預設規格 idle Pod
kubectl create ns hl-bench
kubectl label ns hl-bench pod-security.kubernetes.io/enforce=baseline
# 44x Pod spec: busybox:1.36, command ["sleep","7200"],
#   requests cpu 100m / memory 128Mi, limits cpu 1 / memory 1Gi
kubectl apply -f pods-phaseA.yaml
kubectl get pods -n hl-bench -o wide             # 39 Running / 5 Pending
kubectl get events -n hl-bench --sort-by=.lastTimestamp | grep FailedScheduling

# 2) Phase B：idle 實際佔用
kubectl top pods -n hl-bench
kubectl top nodes

# 3) Phase C：輕量負載（8 Pod x 100m limit x ~95s）
#    先刪 8 個 idle Pod 釋放 800m，再建：
#    busybox:1.36, command ["sh","-c","while true; do sha1sum /dev/zero >/dev/null; done"],
#    requests cpu 100m / memory 128Mi, limits cpu 100m / memory 256Mi
kubectl top pods -n hl-bench -l app=hl-bench-load   # 100-101m each
kubectl top nodes

# 4) 清理（已驗證）
kubectl delete pods -n hl-bench -l app=hl-bench-load
kubectl delete ns hl-bench
kubectl get ns hl-bench                          # NotFound
kubectl get pods -A | grep -c hl-bench           # 0
```

每節點容量公式（經四節點實測驗證）：

```
可排 Pod 數 ≈ floor( (allocatable_cpu − 平台元件 requests_cpu) / 100m )
實測：(2−1.250)/0.1=7.5→7；(2−1.090)/0.1=9.1→9；(2−1.055)/0.1=9.45→9；(2−0.565)/0.1=14.35→14
```
