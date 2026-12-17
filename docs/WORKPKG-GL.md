# WORKPKG-GL：BL-029 — 配額數值合理性驗證（vs 3.10 成本模型與節點容量）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 執行日期：2026-12-16（CST，UTC+8）｜執行者：subagent（工作包 GL）
> 範圍：**僅新增 `docs/WORKPKG-GL.md`**。`hwyuan-portal/backend/data/plans.yaml`、`docs/ops/plans-and-quotas.md`、`docs/cost-model.md`、`docs/pricing.md`、`docs/BACKLOG.md` 等一律唯讀引用，**未修改、未刪除、未搬移**。
> 限制遵守：未寫入任何金鑰；同一步驟未失敗 3 次（失敗 0 次）。
> 量測時間：2026-12-16 16:05–16:08 CST，`kubectl` 唯讀查詢現行叢集（5 節點快照）；成本基準引用同日工作包 AH／CV 文件。

---

## 一、結論

1. **核心倍數**：`plans.yaml` 的 `shared-std` 配額 `requests_cpu: "4"` 是單台 t3.large（2 vCPU）的 **2.00 倍**；`requests_memory_mib: 8192` 是單台 worker allocatable（7,816.2 MiB）的 **1.048 倍**（帳面 8 GiB 的 1.00 倍）；`limits_cpu: "8"` 是 **4.00 倍**；`limits.pod.max.cpu: "4"` 也是 **2.00 倍**（單一 Pod 上限即超過一台空節點的 CPU）。
   以現況各 worker 僅餘 requests 空間 695–945m 計算，`shared-std` 的 4 vCPU 是 **4.2–5.8 倍**；若只看 3.10 基準的 3 台 worker，總餘量 2.595 vCPU，則單一 `shared-std` 就吃掉 **1.54 倍**全部剩餘空間。

2. **整體規模**：6 方案 `requests_cpu` 合計 **83 vCPU**、`requests_memory_mib` 合計 **288,768 MiB（282 GiB）**，分別是 3.10 基準 3 台 worker（6 vCPU／22.9 GiB allocatable）的 **13.83 倍**與 **12.31 倍**。若所有配額同時兌現，需約 **41.5 台 t3.large**（83÷2），以成本模型自身的邊際單價 $64.4/月計約 **$2,673/月**，是 3.10 基準 $277/月的 **9.65 倍**。

3. **3.10 成本模型的密度假設與節點容量不符**：3.10 基準 3 台 worker 的 requests 已被平台／系統元件佔用 3.405 vCPU（56.75%）與 3.86 GiB，僅餘 **2.595 vCPU／19.04 GiB**。以 tenant chart 預設 request 100m/Pod 計，全叢集最多約 **26 個 Pod（≈8.7 Pod/節點）**，低於 cost-model §3 的「10–20 個輕量租戶 pod／節點」；若要多租戶共享，須先做實測 benchmark 或調整成本模型密度／價格。

4. **專屬方案配額與 3.10 定價不一致**：`dedicated-linux` 的 30 vCPU／120 GiB 等價 15.72 台 t3.large（依成本模型邊際節點單價 ≈$1,012/月，僅計節點成本、未含平台分攤），`dedicated-gpu`／`dedicated-win2022` 的 16 vCPU 也等價 8 台（≈$515/月）；但 `pricing.md` 的專屬報價（$199／$799／$279）是建立在「1 台邊際 t3.large $64.4」或「g4dn.xlarge 4 vCPU」假設上，配額所隱含的機型容量是假設值的 2–15 倍。**同一份專屬方案不能同時保留現有低價與現有高配額**，必須二選一或重算價格。

5. **建議配額（摘要）**：`shared-mini` 0.5 vCPU／1 GiB、`shared-std` **2 vCPU／6 GiB**（單台 t3.large CPU 的 1.00 倍、記憶體 0.79 倍 allocatable）、`shared-pro` 4 vCPU／12 GiB；專屬方案改為「先綁機型再定配額」：`dedicated-linux` 維持 30／120（綁 m6i.8xlarge 32／128）、`dedicated-gpu` 14／56（綁 g4dn.4xlarge 16／64）、`dedicated-win2022` 12／48（綁 m6i.4xlarge 16／64，保留 4 vCPU／16 GiB 給 Windows 與系統）。並修正 Pod 數上限（`shared-pro` 50→40、`dedicated-gpu` 40→28、`dedicated-win2022` 40→24）與單一 Pod LimitRange 上限。完整建議表見 §2.8.2，逐條推導見 §2.8.1。

6. **配額仍是「上限」不是「保留」**：即使依建議下修，`shared-std` 滿配額仍等於 1 台 t3.large（$64.4/月），是建議月價 $29 的 2.22 倍。3.10 的「$29 可行」前提（平均用量遠低於配額、10–20 租戶/節點）必須以**實測平均用量與 fair-use 政策**支撐，不能把配額當保證資源；此點與 `pricing.md` §2.4 既有警語一致，本包將其量化。

---

## 二、證據

### 2.1 輸入一：`plans.yaml` 六方案配額（唯讀）

來源：`hwyuan-portal/backend/data/plans.yaml`（215 行，task 2.22 資料層）。六方案 CPU／記憶體／Pods 等配額原值如下（均為【推定】）：

| 方案 id | tier | requests_cpu | requests_memory_mib | limits_cpu | limits_memory_mib | pods | services | nodeports | pvc | requests_storage_gib | 預設 container request |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `shared-mini` | shared | 1 | 2,048 | 2 | 4,096 | 5 | 5 | 0 | 1 | 1 | 100m／128Mi |
| `shared-std` | shared | 4 | 8,192 | 8 | 16,384 | 20 | 15 | 5 | 3 | 20 | 100m／128Mi |
| `shared-pro` | shared | 16 | 32,768 | 32 | 65,536 | 50 | 40 | 20 | 10 | 200 | 100m／128Mi |
| `dedicated-linux` | dedicated | 30 | 122,880 | 60 | 245,760 | 60 | 60 | 50 | 10 | 500 | 500m／512Mi |
| `dedicated-gpu` | dedicated | 16 | 61,440 | 32 | 122,880 | 40 | 40 | 20 | 5 | 500 | 500m／512Mi |
| `dedicated-win2022` | dedicated | 16 | 61,440 | 32 | 122,880 | 40 | 40 | 20 | 5 | 500 | 500m／512Mi |

LimitRange 原值（單一容器 max／Pod max，CPU：vCPU；記憶體：MiB）：

| 方案 | container.max | pod.max |
|---|---|---|
| `shared-mini` | 1／1,024 | 1／2,048 |
| `shared-std` | 2／4,096 | 4／8,192 |
| `shared-pro` | 4／8,192 | 8／16,384 |
| `dedicated-linux` | 8／32,768 | 16／65,536 |
| `dedicated-gpu` | 8／32,768 | 16／65,536 |
| `dedicated-win2022` | 8／32,768 | 16／65,536 |

### 2.2 輸入二：節點容量（2026-12-16 16:05–16:08 CST 實查）

查詢指令（唯讀，未改動叢集）：

```bash
kubectl get nodes -o custom-columns='NAME:.metadata.name,CPU:.status.allocatable.cpu,MEM:.status.allocatable.memory,PODS:.status.allocatable.pods'
kubectl describe node <node>   # 取 Allocated resources
kubectl get pods -A -o json    # 以 Python 彙總各 Node 的 requests
```

節點規格與量測（t3.large 帳面 2 vCPU／8 GiB）：

| 節點 | 角色 | CPU cap／alloc | 記憶體 cap／alloc | 現況 requests（CPU／記憶體） | requests 餘量（CPU／記憶體） |
|---|---|---|---|---|---|
| `ip-172-31-0-41` | worker | 2／2 | 8,003,776Ki／8,003,776Ki（7.633 GiB） | 1,100m／1,180Mi（55%／15%） | 900m／6,636Mi |
| `ip-172-31-30-184` | worker | 2／2 | 8,003,776Ki（7.633 GiB） | 1,055m／1,286Mi（52%／16%） | 945m／6,530Mi |
| `ip-172-31-38-199` | worker | 2／2 | 8,003,776Ki（7.633 GiB） | 1,250m／1,488Mi（62%／19%） | 750m／6,328Mi |
| `ip-172-31-6-23`（快照前 11 分鐘新增） | worker | 2／2 | 7,962,840Ki（7.594 GiB） | 1,305m／1,208Mi（65%／15%） | 695m／6,608Mi |
| `ip-172-31-8-178` | control-plane,etcd | 1,600m／1,600m | 8,003,776Ki／6,979,776Ki（6.656 GiB） | 1,575m／2,616Mi（98%／38%） | 25m／4,364Mi |

重點：
- worker allocatable＝**2 vCPU／7,816.2 MiB（7.633 GiB）／110 Pods**（t3.large 帳面 8 GiB → allocatable 為 95.4%）。
- control 節點已套用 0.26 kubelet 保留參數（`system-reserved` 200m＋`kube-reserved` 200m、記憶體各 500Mi）→ allocatable 1,600m／6,979,776Ki（`docs/WORKPKG-CF.md`、`lab/NODE-RESERVE-TEST.md`）；**worker 尚未套用**（仍為 2 vCPU／8,003,776Ki），此為後續未解決事項（§三.2）。
- 3.10 成本模型基準為「4×t3.large＝1 control＋3 worker」（`docs/cost-model.md` §1）；量測當下叢集為 5 節點（control＋4 worker，多出的 `ip-172-31-6-23` 為快照前新增）。本文倍數計算以 **3.10 基準（3 worker）** 為主，並標註 4 worker 現況。
- 3 台基準 worker 現況平台 requests 合計：**3,405m CPU（56.75%）／3,954 MiB（3.86 GiB）**；剩餘 **2,595m（2.595 vCPU）／19,494.6 MiB（19.04 GiB）**。含第 4 台則為 3.290 vCPU／25.49 GiB。

### 2.3 輸入三：3.10 成本模型（唯讀）

- `docs/cost-model.md`：Lab 全時 4×t3.large（1 control＋3 worker）＝$242.94/月；＋EBS $2.56、RDS $14.71、IPv4 $14.60、雜項 $2.15 → **≈$277/月**；**邊際節點＋$64.4/月**（$60.74 運算＋$3.65 IPv4）；§3「t3.large 單台可跑約 10–20 個輕量租戶 pod」；EBS gp3 $0.08/GiB-月【推定】。
- `docs/pricing.md`：建議月價 shared-mini **$0**、shared-std **$29**、shared-pro **$79**、dedicated-linux **$199**、dedicated-gpu **$799**（以 g4dn.xlarge $0.526/hr 假設）、dedicated-win2022 **$279**；§2.4 已明記「shared-std requests 4 vCPU 已超過單台 t3.large（2 vCPU）」，並假設實際均用量遠低於配額——**但未量化倍數，也未檢查專屬方案配額與其定價假設機型是否一致**。
- `docs/BACKLOG.md` BL-029：狀態「量測未做／待 3.10 成本模型與 benchmark 驗證」。本包完成「成本模型＋節點容量」的靜態合理性驗證；真人 workload benchmark 仍未做（列 §三.1）。

### 2.4 計算一：`shared-std` 過載倍數（逐項）

分母採「單台 t3.large」的不同定義，避免只報一個漂亮數字：

| 指標 | 配額值 | 分母 | 倍數 | 說明 |
|---|---|---|---|---|
| `requests.cpu` | 4 vCPU | 單台 t3.large 帳面 2 vCPU | **2.00×** | 題目要求的核心倍數 |
| `requests.cpu` | 4 vCPU | 單台 worker allocatable 2 vCPU | **2.00×** | worker 未套 kubelet 保留，兩者相同 |
| `requests.cpu` | 4 vCPU | 單台 worker 現況 requests 餘量 695–945m | **4.23–5.76×** | 平台元件已佔 52–65%；已含新增第 4 台 |
| `requests.cpu` | 4 vCPU | 3 台基準 worker 合計餘量 2.595 vCPU | **1.54×** | 單一租戶滿配額即吃光全部剩餘 CPU |
| `requests.memory_mib` | 8,192 MiB | 單台 worker allocatable 7,816.2 MiB | **1.048×** | 帳面 8 GiB 為 1.00×；allocatable 為 95.4% |
| `requests.memory_mib` | 8,192 MiB | 單台 worker 現況記憶體餘量 6,328–6,636 MiB | **1.23–1.29×** | 記憶體非現況瓶頸（餘量比例高） |
| `limits_cpu` | 8 vCPU | 單台 t3.large 2 vCPU | **4.00×** | limits 不參與排程，但 8 vCPU 的 burst 上限是整台 4 倍 |
| `limits_memory_mib` | 16,384 MiB | 單台 worker allocatable 7,816.2 MiB | **2.10×** | 為帳面的 2.00× |
| LimitRange `pod.max.cpu` | 4 vCPU | 單台 t3.large 2 vCPU | **2.00×** | **單一 Pod 上限就大於一台空 worker**，空節點也排不下（還需系統元件） |
| 成本模型密度隱含平均 | 4 vCPU | 10–20 租戶/節點 → 每租戶平均 100–200m | **20–40×** | cost-model §3 密度假設下，配額是平均值的 20–40 倍 |
| 3.10 現況餘量平均 | 4 vCPU | 2.595 vCPU ÷ 30–60 租戶 → 43–87m | **46–93×** | 平台元件佔用後更緊 |

補充：`shared-std` 的 `pods: 20` 以預設 container request 100m 計，20×100m＝2 vCPU（≤4 vCPU 配額）、20×128Mi＝2,560 MiB（≤8,192 MiB），單看「預設值開滿 20 Pod」不會撞配額；但任一 Pod 只要宣告到 Pod max 4 vCPU，就會佔用 2 台 t3.large 的 CPU，配額與 LimitRange 的「單 Pod 佔整台以上」是同一問題的兩個面。

### 2.5 計算二：六方案倍數全表（vs 單台 t3.large：2 vCPU／7,816.2 MiB alloc）

| 方案 | req CPU | ×node | req MEM（MiB） | ×帳面 8GiB／×alloc | lim CPU | ×node | lim MEM（MiB） | ×帳面／×alloc | pod.max CPU | ×node |
|---|---|---|---|---|---|---|---|---|---|---|
| `shared-mini` | 1 | 0.50× | 2,048 | 0.25×／0.26× | 2 | 1.00× | 4,096 | 0.50×／0.52× | 1 | 0.50× |
| `shared-std` | 4 | **2.00×** | 8,192 | 1.00×／1.05× | 8 | **4.00×** | 16,384 | 2.00×／2.10× | 4 | **2.00×** |
| `shared-pro` | 16 | **8.00×** | 32,768 | 4.00×／4.19× | 32 | **16.00×** | 65,536 | 8.00×／8.39× | 8 | **4.00×** |
| `dedicated-linux` | 30 | 15.00× | 122,880 | 15.00×／15.72× | 60 | 30.00× | 245,760 | 30.00×／31.44× | 16 | 8.00× |
| `dedicated-gpu` | 16 | 8.00× | 61,440 | 7.50×／7.86× | 32 | 16.00× | 122,880 | 15.00×／15.72× | 16 | 8.00× |
| `dedicated-win2022` | 16 | 8.00× | 61,440 | 7.50×／7.86× | 32 | 16.00× | 122,880 | 15.00×／15.72× | 16 | 8.00× |

彙總：
- 全部 6 方案 `requests_cpu` 合計 **83 vCPU**＝3 台 worker 池（6 vCPU）的 **13.83×**＝4 節點帳面（8 vCPU）的 **10.38×**。
- 全部 6 方案 `requests_memory_mib` 合計 **288,768 MiB（282 GiB）**＝3 台 worker allocatable（22.90 GiB）的 **12.31×**。
- 僅共享三方案：requests 合計 21 vCPU（3 台池的 3.50×）／42 GiB（alloc 的 1.83×）。
- 10 個 `shared-std` 租戶全滿配額：40 vCPU（6 vCPU 池的 6.67×）／80 GiB（alloc 的 3.49×）→ 需 20 台 t3.large（CPU 綁定）＝$1,288/月，為 10×$29＝$290 收入的 4.44 倍。

**配額內部一致性檢查（原值）**：

| 檢查 | 結果 |
|---|---|
| `requests_cpu ≤ limits_cpu`、`requests_memory ≤ limits_memory` | 6 方案全部通過（`tests/test_plans_data.py::test_requests_never_exceed_limits`） |
| `pods × 預設 request ≤ requests 配額` | `shared-mini` 5×100m＝0.5≤1 ✓；`shared-std` 20×100m＝2≤4 ✓；`shared-pro` 50×100m＝5≤16 ✓；`dedicated-linux` 60×500m＝30＝30 ✓；**`dedicated-gpu`／`dedicated-win2022` 40×500m＝20＞16 ✗**（以預設值最多只能開 32 個 Pod，40 個預設 Pod 不可能同時存在） |
| `container.max ≤ pod.max ≤ namespace limits` | 6 方案皆通過 |
| `pod.max.cpu ≤ 單台 worker 2 vCPU` | 僅 `shared-mini`（1）通過；`shared-std` 4（2×）、`shared-pro` 8（4×）、專屬 16（8×，專屬節點視為例外） |

### 2.6 計算三：與 3.10 成本模型對照（滿配額情境）

以成本模型自身邊際單價 `$64.4/月`（含 IPv4）換算等價 t3.large 台數（取 CPU、記憶體需求之最大值；`mem` 以 allocatable 7.633 GiB 計）：

| 方案（原配額） | 等價 t3.large 台數 | 月成本（$64.4/台）【推定】 | 對照 `pricing.md` 建議月價 | 備註 |
|---|---|---|---|---|
| `shared-mini` | 0.50 | $32 | $0 | 免費層滿配額成本 $32/月，需 fair-use 上限 |
| `shared-std` | 2.00 | $129 | $29 | 成本/價＝4.44×；毛利 −344% |
| `shared-pro` | 8.00 | $515 | $79 | 成本/價＝6.52× |
| `dedicated-linux` | 15.72 | $1,012 | $199 | 成本/價≈5.09×（僅運算＋IPv4，未含較大機型單價差） |
| `dedicated-gpu` | 8.00（CPU／記憶體；GPU 另計） | $515＋GPU | $799 | pricing 假設 g4dn.xlarge（4 vCPU／16 GiB／$384/月），配額 16 vCPU／60 GiB 為其 4 倍 → 線性換算約 $1,536/月【推定，單價未查證】 |
| `dedicated-win2022` | 8.00 | $515 | $279 | 未含 Windows 授權，已為價 1.85× |
| **全部 6 方案** | **41.5** | **$2,673** | 合計 $1,386 | 為 3.10 成本基準 $277 的 **9.65×** |
| 僅共享三方案 | 10.5 | $676 | $108 | 為成本基準的 2.44× |

其他成本交叉檢查：
- **免費層**：`shared-mini` 1 vCPU／2 GiB 等價 0.5 台＝$32/月；改 0.5 vCPU／1 GiB 後 0.25 台＝$16/月，仍需以 fair-use／用量監控控管。
- **儲存**：gp3 $0.08/GiB-月 → `shared-std` 20 GiB＝$1.60、`shared-pro` 200 GiB＝$16、三個專屬方案各 500 GiB＝**$40/月**。若配額用滿，`dedicated-linux` $199 扣掉 $40 儲存後只剩 $159 可覆蓋逾 $1,000 的運算；`dedicated-win2022` $279 扣 $40 後 $239，亦不足以覆蓋 16 vCPU 等價運算＋授權。
- **10 個 `shared-std` 租戶**：以 3.10 成本基準 $277 分攤、$29×10＝$290 收入，只在「10 租戶共用 3 台 worker、平均每租戶用量 ≤約 260m CPU」時接近兩平；若 10 租戶各自跑滿 4 vCPU 配額，需 20 台 worker、$1,288/月，收入 $290，**缺口 $998/月**。這正是 `pricing.md` §2.4 所稱「前提不成立時價格須上修」的量化版本。

### 2.7 計算四：節點容量二次校驗（密度假設）

3.10 基準 3 台 worker 的 requests 明細：

| 項目 | CPU | 記憶體 |
|---|---|---|
| 3×worker allocatable 合計 | 6.000 vCPU | 22.90 GiB（23,448.6 MiB） |
| 現況平台／系統元件 requests | 3.405 vCPU（56.75%） | 3.86 GiB（3,954 MiB） |
| **租戶可用 requests 餘量** | **2.595 vCPU** | **19.04 GiB** |

- 以 tenant chart 預設 container request 100m CPU／128Mi 計：2.595 vCPU ÷ 0.1＝**25.95 → 約 26 個 Pod**（3 台 worker → 平均 **8.7 Pod/節點**）；記憶體可容 19,494.6÷128＝152 個 Pod，**CPU 為瓶頸**。
- cost-model §3 假設 10–20 租戶 pod／節點 → 3 台需 30–60 個 Pod → 需 3.0–6.0 vCPU，超出可用 2.595 vCPU（缺口 0.4–3.4 vCPU）。若每租戶 1 個 Pod、Pod 用預設 100m，**可承載約 8.7 租戶/節點，低於 10–20 的下限**。
- 若 worker 比照 control 套用 0.26 kubelet 保留（200m＋200m、500Mi＋500Mi）：allocatable 降為 **1,600m／6.66 GiB**；此時 `shared-std` 原配額 4 vCPU＝**2.50×** allocatable、8 GiB＝**1.20×**；本包建議的 2 vCPU＝**1.25×**、6 GiB＝**0.90×**。這是建議值後續必須再校準的敏感度（列 §三.2）。
- 第 4 台 worker（快照當下）使餘量增至 3.29 vCPU／25.49 GiB，仍不足以讓 10–20 租戶/節點 × 4 台（40–80 Pod 需 4–8 vCPU）成立。

### 2.8 建議配額（推導規則、完整表與驗算）

#### 2.8.1 規則

- **R1（共享天花板）**：共享方案單一租戶 `requests_cpu` 不得超過單台 worker allocatable（現況 2 vCPU）；`requests_memory` 以 allocatable 7.63 GiB 扣除平台實測峰值（約 1.5 GiB）後取整 6 GiB。`shared-mini` 取 0.25 節點（0.5 vCPU／1 GiB），`shared-std` 取 1 節點（2 vCPU／6 GiB），`shared-pro` 取 2 節點（4 vCPU／12 GiB，作為進階方案溢價）。
- **R2（burst 上限）**：`limits = 2 × requests`（limits 不參與排程，只限制 burst；避免單一租戶無上限吃 burst）。
- **R3（Pod 數與預設值對齊）**：`pods ≤ requests_cpu ÷ 預設 container request`；超出的方案下修 Pod 數，避免「配額開得出來、預設值卻排不滿」的矛盾。
- **R4（LimitRange 單 Pod 天花板）**：共享方案 `container.max` 為 `pod.max` 的 1/2，且 `pod.max ≤ 1 台 worker（2 vCPU）`（`shared-mini` 0.5／1、`shared-std` 1／2、`shared-pro` 2／4）；專屬方案 `pod.max` 不超過建議配額 CPU／記憶體，`container.max` 維持 8／32GiB。
- **R5（專屬先綁機型）**：專屬配額＝機型規格 − 系統保留（Linux 2 vCPU／8 GiB；GPU 2 vCPU／8 GiB；Windows 4 vCPU／16 GiB【推定】），機型未定前不得宣布固定配額與價格。
- **R6（配額＝上限非保留）**：容量規劃與定價使用「實測平均用量 × 安全係數」，不得以配額加總當需求；需有用量監控與 fair-use／超額處理（本包不實作）。

#### 2.8.2 建議配額表（`plans.yaml` 欄位對應）

| 方案 | requests_cpu | requests_memory_mib | limits_cpu | limits_memory_mib | pods | services | nodeports | pvc | requests_storage_gib | 建議綁定機型【推定】 |
|---|---|---|---|---|---|---|---|---|---|---|
| `shared-mini` | `"500m"`（原 `"1"`） | 1,024（原 2,048） | `"1"`（原 `"2"`） | 2,048（原 4,096） | 5 | 5 | 0 | 1 | 1 | 共享池（t3.large） |
| `shared-std` | `"2"`（原 `"4"`） | 6,144（原 8,192） | `"4"`（原 `"8"`） | 12,288（原 16,384） | 20 | 15 | 5 | 3 | 20 | 共享池（t3.large） |
| `shared-pro` | `"4"`（原 `"16"`） | 12,288（原 32,768） | `"8"`（原 `"32"`） | 24,576（原 65,536） | **40**（原 50） | 40 | 20 | 10 | 200 | 共享池（t3.large） |
| `dedicated-linux` | `"30"`（維持） | 122,880（維持） | `"60"` | 245,760 | 60 | 60 | 50 | 10 | 500 | **m6i.8xlarge 32 vCPU／128 GiB** |
| `dedicated-gpu` | `"14"`（原 `"16"`） | 57,344（原 61,440） | `"28"`（原 `"32"`） | 114,688（原 122,880） | **28**（原 40） | **28**（原 40） | 20 | 5 | 500 | **g4dn.4xlarge 16 vCPU／64 GiB／1×T4** |
| `dedicated-win2022` | `"12"`（原 `"16"`） | 49,152（原 61,440） | `"24"`（原 `"32"`） | 98,304（原 122,880） | **24**（原 40） | **24**（原 40） | 20 | 5 | 500 | **m6i.4xlarge 16 vCPU／64 GiB** |

> 說明：`shared-mini` 由 1 vCPU／2 GiB 下修為 0.5 vCPU／1 GiB 屬產品定位調整（免費層＝獲客，配額即濫用上限），需 owner 確認；若維持 1／2 GiB，其倍數仍在單台 worker 內（0.5×／0.26×），非必要修正。其餘改動直接由 R1–R5 推導。`dedicated-gpu`／`dedicated-win2022` 的 `services` 同步由 40 下修至與 `pods` 一致（28／24），其餘方案 `services` 不變。

#### 2.8.3 建議 LimitRange 調整（僅列變更）

| 方案 | container.max（原→建議） | pod.max（原→建議） |
|---|---|---|
| `shared-mini` | 1／1,024 → **0.5／1,024** | 1／2,048（維持） |
| `shared-std` | 2／4,096 → **1／2,048** | 4／8,192 → **2／4,096** |
| `shared-pro` | 4／8,192 → **2／4,096** | 8／16,384 → **4／8,192** |
| `dedicated-linux` | 8／32,768（維持） | 16／65,536（維持） |
| `dedicated-gpu` | 8／32,768（維持） | 16／65,536 → **14／57,344** |
| `dedicated-win2022` | 8／32,768（維持） | 16／65,536 → **12／49,152** |

`default`／`defaultRequest` 維持不變（共享 100m／128Mi、專屬 500m／512Mi）。

#### 2.8.4 建議值驗算

| 方案（建議值） | req CPU ×node | req MEM ×alloc | pods×預設 request | 對齊結果 |
|---|---|---|---|---|
| `shared-mini` | 0.5 → **0.25×** | 1,024 MiB → 0.13× | 5×100m＝0.5 vCPU、640 MiB | ✓ |
| `shared-std` | 2 → **1.00×** | 6,144 MiB → **0.79×** | 20×100m＝2 vCPU、2,560 MiB | ✓ |
| `shared-pro` | 4 → **2.00×** | 12,288 MiB → 1.57× | 40×100m＝4 vCPU、5,120 MiB | ✓ |
| `dedicated-linux` | 30／m6i.8xlarge 32 → **93.75%** | 120／128 GiB → **93.75%** | 60×500m＝30 vCPU、30,720 MiB | ✓ |
| `dedicated-gpu` | 14／g4dn.4xlarge 16 → **87.5%** | 56／64 GiB → **87.5%** | 28×500m＝14 vCPU、14,336 MiB | ✓ |
| `dedicated-win2022` | 12／m6i.4xlarge 16 → **75%** | 48／64 GiB → **75%** | 24×500m＝12 vCPU、12,288 MiB | ✓ |

- 建議後共享三方案 requests 合計 **6.5 vCPU／19 GiB**（原 21／42）；6 方案合計 **62.5 vCPU**（原 83，−24.7%）。共享三方案「全部同時滿配額」仍為 3 台 worker 池的 1.08 倍 CPU（0.83 倍記憶體）——配額是上限，並非同時需求，但這也再次說明必須有實測用量與 fair-use，不能把配額當保留。
- 建議後 `shared-std` 滿配額＝1 台 t3.large＝$64.4/月，對 $29 月價仍為 2.22 倍；即平均用量須 ≤ 配額 45%（約 901m CPU）才不虧邊際節點成本；若維持 10 租戶/節點密度（平均 200m），則設備需求遠低於配額、$29 才有機會接近可行。
- 以 Python 復算原始與建議表的 4 項不變式（`requests≤limits`、`pods×default≤requests`、`container.max≤pod.max`、`pod.max≤limits`）：原值有 2 項違反（`dedicated-gpu`／`dedicated-win2022` 的 `pods×default`），建議表**全部通過**。

#### 2.8.5 與 3.10 定價的一致化（建議，非本包修改）

| 方案 | 原配額隱含機型／成本 | 原建議月價 | 本包建議 | 動作 |
|---|---|---|---|---|
| `dedicated-linux` | 30／120 ≈ m6i.8xlarge；≈$1,012/月【推定】 | $199 | 維持配額、綁 m6i.8xlarge | **重算價格**（依邊際節點成本 $1,012 與 40–50% 毛利，約需 $1.7–2.0k/月；或下修配額至 t3.large 級並維持 $199 檔） |
| `dedicated-gpu` | 16／60 需 g4dn.4xlarge（16／64）；pricing 假設 g4dn.xlarge（4／16，$384/月）→ 規格約 4 倍（線性換算約 $1,536/月【推定，單價未查證】） | $799 | 14／56、綁 g4dn.4xlarge、`pods/services` 28 | **重算價格**（$799 不足） |
| `dedicated-win2022` | 16／60 需 m6i.4xlarge（16／64）；Linux 等價 $515＋授權 | $279 | 12／48、綁 m6i.4xlarge、`pods/services` 24 | **重算價格**（$279 不足） |
| `shared-std` | 2 vCPU（建議值）＝1 台 t3.large＝$64.4/月 | $29 | 2／6 GiB | 保留 $29 需「平均用量 ≤45% 配額」＋ fair-use 條款；否則上修價 |
| `shared-mini` | 0.5 vCPU＝0.25 台＝$16/月 | $0 | 0.5／1 GiB | 免費層以 fair-use／監控控管 |
| `shared-pro` | 4／12 GiB＝2 台＝$129/月 | $79 | 4／12 GiB | 若平均用量 > 約 61% 配額即虧，需 fair-use |

---

## 三、未解決事項

1. **未做真人 workload benchmark（BL-029 原始待辦）**：本包是容量算式與叢集現況靜態量測，未跑 3.7 壓測或租戶混合負載；「10–20 租戶/節點」與平均用量仍屬【推定】，建議補跑 benchmark（含 Kata Pod 實際開銷）後再定案配額與定價。
2. **worker kubelet 保留未套用**：0.26 參數目前只有 control 節點生效（`WORKPKG-CF`／`RKE2-FINAL-DECISION` §7）；worker allocatable 仍是 2 vCPU／7.63 GiB。若後續比照套用（200m＋200m、500Mi＋500Mi），allocatable 變 1,600m／6.66 GiB，本包建議的 `shared-std` 2 vCPU 會變成 1.25× allocatable，需再下修（可能 1.5 vCPU）或把系統保留另計。此決策未定。
3. **專屬機型未定案**（`plans-and-quotas.md` §8）：本包用 m6i.8xlarge／g4dn.4xlarge／m6i.4xlarge 作為【推定】綁定示例；AWS 單價未查證（Learner Lab `pricing:GetProducts` 被拒），重算 `pricing.md` 專屬價前需以 AWS Pricing Calculator／正式帳號報價複核。
4. **3.10 成本模型密度假設偏樂觀**：實查 3 台 worker 扣除平台 requests 後只剩 2.595 vCPU，以 100m/Pod 計約 26 Pod（≈8.7 Pod/節點），低於 §3 的 10–20；需決定是 (a) 調整成本模型（更多 worker／更高單價）、(b) 降低平台元件 request 佔用，或 (c) 改寫密度假設為 8–10 並重算 `pricing.md` 敏感度表。
5. **配額自動套用管線仍未落地**：`plans-and-quotas.md` §7、BACKLOG BL-025–BL-028 已列；2026-12-16 快照中 `t-fb-test` namespace 的 ResourceQuota 為 `requests.cpu 4／memory 8Gi／pods 20／PVC 10／storage 50Gi`，與 tenant chart values 預設值一致，而與 `plans.yaml` 的 `shared-std`（PVC 3／storage 20Gi）不同——表示目前套用的是 chart 預設，不是方案配額。本包建議值尚未在任何 namespace 實測套用。
6. **`dedicated-gpu`／`dedicated-win2022` 原 `pods: 40` 與預設 request 矛盾**：40×500m＝20 vCPU＞requests 16 vCPU；本包建議降為 28／24，但方案文案／portal 功能是否承諾 40 Pod 需產品確認。
7. **`shared-mini` 是否由 1 vCPU／2 GiB 降為 0.5 vCPU／1 GiB** 屬免費層產品定位變更，需 owner 拍板（不降也在單節點容量內）。
8. **NodePort／映像大小／PVC 數值未在此包重驗**：本包聚焦 CPU／記憶體／Pod 容量；`services_nodeports`（50 對應 NLB 50 listener 上限）、映像上限、卷上限等沿用 `plans-and-quotas.md` 與既有測試，未重新量測。
9. **未修改任何檔案（本檔除外）**：上述所有建議值**未回填** `plans.yaml`、`plans-and-quotas.md`、`pricing.md`；依範圍限制僅新增本文件。若要回填需另開工作包並重跑 `pytest tests/test_plans_data.py`（schema 會擋 `requests > limits`、ports 不對齊等）。
10. **金鑰**：本包未讀取、寫入或輸出任何憑證；kubectl 僅用現行 kubeconfig 執行唯讀查詢，文件未重現任何 token／kubeconfig 內容。

---

## 四、驗收對照

| 驗收項 | 狀態 | 位置 |
|---|---|---|
| 取得 `plans.yaml` 六方案配額 | ✅ | §2.1 |
| 算出 `shared-std` requests 4 vCPU > 單台 t3.large 2 vCPU 的過載倍數 | ✅ **2.00×**（另列 allocatable、現況餘量、limits、Pod max 倍數） | §2.4 |
| 對照 3.10 成本模型（$277/月、$64.4/邊際節點、定價建議） | ✅ 滿配額隱含成本、專屬方案價差、密度假設 | §2.3、§2.6、§2.7 |
| 對照節點容量（capacity／allocatable／現況 requests／kubelet 保留敏感度） | ✅ 實查 5 節點快照＋3.10 基準 3 worker 推算 | §2.2、§2.4、§2.7 |
| 給出 6 方案建議配額（含 LimitRange／pods 一致性） | ✅ | §2.8 |
| 只寫 `docs/WORKPKG-GL.md`（新檔）、未刪／搬 | ✅ | 本檔 |
| 繁體中文台灣用字、不寫金鑰 | ✅ | 全文；無任何憑證內容 |
| 同一步驟失敗 3 次即停手 | ✅ 失敗 0 次 | — |

## 五、產出檔案

| 檔案 | 動作 |
|---|---|
| `docs/WORKPKG-GL.md` | 新增（本檔） |

未修改 `hwyuan-portal/backend/data/plans.yaml`、`docs/ops/plans-and-quotas.md`、`docs/cost-model.md`、`docs/pricing.md`、`docs/INDEX.md` 或任何其他檔案。

---

## 附錄：算式重現（Python，摘要）

```python
# 節點（實查 kubectl）
worker_alloc = 8003776 / 1024            # KiB → MiB = 7816.2
worker_alloc_gib = worker_alloc / 1024    # 7.633 GiB
assert abs(8192 / worker_alloc - 1.0481) < 0.001
assert 4 / 2 == 2.0                       # shared-std reqCPU / t3.large

# 3.10 基準 3 worker 餘量
sys_cpu_m = 1100 + 1055 + 1250            # 3405m（3 台原 worker）
free_cpu = 6000 - sys_cpu_m               # 2595m
sys_mem_mi = 1180 + 1286 + 1488           # 3954 MiB
free_mem_mi = 3 * worker_alloc - sys_mem_mi  # 19494.6 MiB → 19.04 GiB
pods_at_default = free_cpu / 100          # 25.95 → 約 26 Pod → 8.7/節點

# 全部方案 requests 加總
sum_cpu = 1 + 4 + 16 + 30 + 16 + 16       # 83 vCPU
sum_mem_mi = 2048 + 8192 + 32768 + 122880 + 61440 + 61440  # 288768 MiB
assert abs(sum_cpu / 6 - 13.833) < 0.01
assert abs((sum_mem_mi / 1024) / (3 * worker_alloc_gib) - 12.31) < 0.01

# 滿配額等價節點與成本（$64.4/台）
# shared-std: max(4/2, 8192/7816.2) = 2.00 台 → $128.8；原 $29 → 4.44×
# 全部 83/2 = 41.5 台 → $2672.6 → 9.65× $277
# 10 個 std 滿配額：40/2 = 20 台 → $1288，營收 $290 → 4.44×
```

重現量測指令（唯讀；kubeconfig 不入文件）：

```bash
kubectl get nodes -o custom-columns='NAME:.metadata.name,CPU:.status.allocatable.cpu,MEM:.status.allocatable.memory,PODS:.status.allocatable.pods'
kubectl describe node <worker-node> | sed -n '/Allocated resources/,/Events/p'
kubectl get pods -A -o json   # 彙總各 nodeName 的 resources.requests
kubectl get resourcequota -A
```
