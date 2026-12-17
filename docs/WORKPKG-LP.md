# WORKPKG-LP：1.14③ — Kata overhead 定價係數推算（接 JU，基準 $440.87／3.10 成本模型）

- 日期：2026-12-16（Asia/Taipei）
- 執行者：WORKPKG-LP sub-agent
- 範圍：完成 `plan/docs/tasks.md` 1.14 DoD③「決定定價係數或是否改 bare metal」之**推算與建議**——以 RC `overhead.podFixed: 320Mi／250m`（HZ 已校準確認維持）乘上 3.10 成本模型（JY 實測基準 ≈$440.87/月），算出一個基準定價係數，並給出粒度修正表、效能調整、bare metal 評估
- 產物：本檔（新檔）；**未修改、未刪除、未搬移任何既有檔案**（`pricing.md`、`plans.yaml`、`cost-model.md`、`STATUS-MATRIX.md` 等一律唯讀引用；回填與拍板留上層／owner）
- 接續脈絡：`docs/WORKPKG-JU.md` §2.6③ 明示「定價係數／bare metal 決策未定，需決策工作包（數據已足）」；JU §四.1 建議之 JK 包含「1.14 定價決策」——本包 LP 即該決策之**推算部分**，獨立成包交付
- 證據來源：
  - `docs/WORKPKG-HZ.md`：穩態 RSS 263.6 MiB（三次極差 8 KB）、idle CPU ~0.6%、RC 320Mi/250m 校準確認「維持不改」
  - `docs/WORKPKG-JY.md`＋`docs/cost-model.md` §6：5 節點實測、m8i.large $0.10584/hr＝$77.26/月、t3.large $60.74/月、固定合計 ≈$440.87/月、GL 邊際節點 $64.39/月
  - `docs/WORKPKG-FR.md` §2.8：啟動 2.3×、sysbench CPU 97.6%、記憶體量級
  - `docs/WORKPKG-HY.md` §2.2／§2.5：同節點吞吐 runc 25.2 vs Kata→Kata 2.16 Gbps（單串流 8.6%）、密度公式 `(2000m−系統)/（request＋250m）`、OutOfcpu 實錄
  - `docs/WORKPKG-GL.md`：六方案配額與建議值（R1–R6）、邊際節點 $64.39/月、shared-std 建議 2 vCPU／6 GiB
- 重要註記：所有 Kata 量測為 **NV 虛擬實例（Nitro L0 內 L1）語境**（FR／JU 明示），不可與 bare metal 直接對比；m8i.large 牌價為第三方 aggregator（vantage 內嵌資料），`pricing:GetProducts` 遭拒、未向官方 API 查證（JY §6.6）

## 一、結論

1. **Kata overhead 每月成本（每 Pod，RC 帳面 320Mi／250m × 3.10 成本）**：
   - 以 KVM 節點 m8i.large（$77.26/月、2 vCPU／8 GiB）計：CPU 250m＝**$9.66**＋記憶體 320Mi＝**$3.02**＝**$12.68/月/Pod**（佔該節點月成本 16.4%；佔 GL 邊際節點 $64.39 之 19.7%）
   - 以 t3.large 基準計：$7.59＋$2.37＝**$9.96/月/Pod**
   - 實測穩態（HZ 263.6 MiB＋0.6% CPU）僅 ≈$2.72/月/Pod；**定價應採 RC 排程帳面（320Mi/250m）而非實測值**——RC 值是 kubelet 實際扣抵的資源（HY OutOfcpu 實錄），且含開機突發與 guest 記憶體膨脹緩衝（HZ 未解事項 3）；以實測值定價會少收並與排程現實脫節

2. **基準定價係數（建議值）：K＝1.2**（共享層、方案配額粒度、CPU 綁定、穩態工作負載）
   - 算式鏈：shared-std 配額粒度（2 vCPU）密度係數 1.125（CPU 綁定；記憶體軸 1.052 較低）× CPU 效能調整 1.025（sysbench 97.6%）＝ **1.153** → 上修 **1.2**（+4% 緩衝，覆蓋 guest 工作負載記憶體膨脹墊高 qemu RSS、開機突發與量測雜訊）
   - 各方案tier（GL 建議配額、含效能調整、四捨五入）：`shared-mini` **1.5**（算式 1.54）、`shared-std` **1.2**（算式 1.15）、`shared-pro` **1.1**（算式 1.09）——租戶規格越小，overhead 佔比越高，係數越高

3. **兩条必要附加條款（否則係數會被繞過）**：
   - **Micro-Pod 條款**：overhead 是**每 Pod 固定成本**，小 Pod 係數急遽上升——100m/128Mi（tenant chart 預設值）之 Pod 係數＝**3.5**（CPU、記憶體兩軸同為 3.5）。若允許 shared-std 租戶滿開 20 個預設值 Kata Pod，排程佔用 20×350m＝7 vCPU＝**3.5 台 t3.large 等價＝$225.4/月**，對 $29 月價缺口 **$196.4/月**。建議：Kata 租戶之 LimitRange 下修最小 container request（≥250m，係數 ≤2.0），或對 <250m 的 Kata Pod 加價／計數限制
   - **網路密集型另計**：Kata→Kata 同節點單串流僅 runc 之 8.6%（2.16 Gbps）；基準係數 1.2 只覆蓋 CPU／記憶體型工作負載。網路密集型租戶須另加 premium 或直接限制（跨節點 ENI 路徑未測，見 §五.2，無法現在定價）

4. **bare metal 評估：現階段不建議改 bare metal，走定價係數路線**。理由：
   - Lab 無 bare metal 執行個體、`pricing:GetProducts` 遭拒 → 牌價與實測皆不可得，切換決策無證據基礎
   - 全部 1.14 數據為 NV L1 語境；改 bare metal 需整套重測（啟動／CPU／吞吐／overhead），成本遠高於套用已校準之 RC 係數
   - 定價係數路線可立即落地：RC 320Mi/250m 經 HZ 三次穩態驗證「合理且保守、維持不改」，密度公式已有實錄
   - **重評觸發條件**：(a) 實際租戶 Kata 用量顯示密度／成本缺口超出係數覆蓋範圍；(b) 租戶要求裸金屬級網路吞吐；(c) 取得 bare metal 牌價與實測後重新比較

5. **DoD③ 判定建議**：1.14③ 之「決定定價係數或是否改 bare metal」→ 本包給出**定價係數建議值（K＝1.2＋tier 表＋附加條款）並建議不改 bare metal**；正式拍板權屬 owner／使用者（本包未改 `pricing.md`、未改任何價格）。拍板後 1.14 可升「完成」（JU §三 之矩陣建議「部分」可併此升「完成」，附本包註記）。

## 二、推算過程

### 2.1 資源單價基礎（JY／cost-model §6.1，730 hr/月）

| 機型 | 單價/hr | 月成本 | $/vCPU-月 | $/GiB-月 |
|---|---|---|---|---|
| m8i.large（KVM 節點，2 vCPU／8 GiB） | $0.10584【第三方牌價源】 | **$77.26** | $38.63 | $9.66 |
| t3.large（2 vCPU／8 GiB） | $0.0832（任務指定值） | **$60.74** | $30.37 | $7.59 |
| GL 邊際節點（t3＋IPv4） | — | $64.39 | $32.20 | — |

- 集群固定成本基準 ≈**$440.87/月**（JY §3.1；含 m8i 第 5 節點、EBS 187 GiB、RDS Multi-AZ、NLB＋ALB、IPv4×11 等）
- m8i／t3 節點價比＝1.272（NV 本身無額外費用，JY §3.2；價差來自機型家族）

### 2.2 Kata overhead 月成本（每 Pod）

RC `overhead.podFixed: 320Mi／250m` × 單價：

| 軸 | 算式（m8i basis） | 每月/Pod | t3 basis |
|---|---|---|---|
| CPU 250m | 0.25 × $38.63 | **$9.66** | $7.59 |
| 記憶體 320Mi（0.3125 GiB） | 0.3125 × $9.66 | **$3.02** | $2.37 |
| **合計** | | **$12.68** | **$9.96** |

- 佔比：CPU 250/2000＝**12.5%**、記憶體 320/8192＝**3.91%** → **CPU 綁定**
- 合計＝m8i 節點月成本之 16.4%、GL 邊際節點之 19.7%
- 對照實測穩態（HZ）：263.6 MiB→$2.49＋idle 0.6%→$0.23＝**$2.72/月/Pod**；RC 帳面為實測之 **4.66 倍**。差額即「排程保留＋開機突發＋guest 膨脹」保險——**定價用 RC 帳面**（理由見 §一.1）；HZ 亦建議 RC 維持 320Mi/250m 不下修

### 2.3 基準係數定義與粒度修正

**定義**：K＝（租戶實際排程佔用成本）÷（租戶 request 成本）＝1＋overhead/request（取 CPU、記憶體兩軸最大值）。overhead 為每 Pod 固定成本 → **K 是 Pod 粒度的函數，不是單一常數**：

| Pod request（CPU） | k_cpu＝(r＋250m)/r | Pod request（記憶體） | k_mem＝(r＋320Mi)/r |
|---|---|---|---|
| 100m（tenant chart 預設） | **3.50** | 128Mi（預設） | **3.50** |
| 250m | 2.00 | 256Mi | 2.25 |
| 500m（專屬層預設） | 1.50 | 512Mi | 1.63 |
| 1 vCPU | 1.25 | 1 GiB | 1.31 |
| 2 vCPU（shared-std 建議配額） | **1.125** | 6 GiB（shared-std） | 1.052 |
| 4 vCPU（shared-pro 建議配額） | 1.0625 | 12 GiB（shared-pro） | 1.026 |

- 以方案配額為計費粒度時取配額列（shared-std：CPU 1.125 綁定）；以實際 Pod 為粒度時（多小 Pod 租戶）用左表——兩者差距即 §一.3 之「繞過風險」

### 2.4 效能調整（FR §2.8／HY §2.2 實測）

| 面向 | 實測 | 調整 | 納入基準係數？ |
|---|---|---|---|
| CPU 運算（sysbench 1t/10s，同節點同映像） | Kata 12,375 vs runc 12,670 events＝**97.6%** | ×1/0.976＝**1.025** | ✅ 納入 |
| Pod 啟動（create→Running） | 中位 3.75s vs 1.63s＝**2.3×** | 彈性／冷啟動敏感產品另計 | ❌（穩態係數不含） |
| 記憶體 | 客體 2GiB、宿主 RSS ~263.6MiB（prealloc=off 按需） | 已含於 overhead 320Mi 帳面 | ✅（以 RC 值計） |
| 網路吞吐（同節點） | Kata→Kata 單串流 **2.16 Gbps＝runc 8.6%**；P=4 補回至 6.50；runc→Kata 24.7（收端無瓶頸，瓶頸在客體送端 virtio-net TX＋qemu） | 網路密集另計 premium／限制 | ❌（另列條款；跨節點 ENI 未測） |

### 2.5 各方案基準係數表（GL 建議配額 × §2.3 × §2.4）

| 方案 | 配額（GL 建議） | 密度係數（綁定軸） | ×效能 1.025 | **建議係數（取整）** |
|---|---|---|---|---|
| `shared-mini` | 500m／1 GiB | 1.50（CPU） | 1.537 | **1.5** |
| `shared-std` | 2 vCPU／6 GiB | 1.125（CPU） | 1.153 | **1.2**（上修含緩衝） |
| `shared-pro` | 4 vCPU／12 GiB | 1.0625（CPU） | 1.089 | **1.1** |
| 專屬方案（dedicated-*） | 綁定專屬機型 | 專屬節點不共租，overhead 由機型餘量吸收 | — | 不適用共享係數；照 GL R5 先綁機型再定價 |

- 示意（**非拍板**）：若 `shared-std` 維持 $29，Kata 版本 ≈ $29×1.2 ≈ **$34.8**；實際價格與方案結構（獨立 SKU vs 加購項）由 owner／使用者決定

### 2.6 密度校驗（HY §2.5 公式，KVM 節點實錄）

KVM 節點（m8i.large，2 vCPU）實測系統元件 requests 555m → 可排產能＝(2000−555)/(r＋250)：

| Pod request | Kata 可排 Pod 數 | runc 對照（無 overhead） | 密度損失 |
|---|---|---|---|
| 100m | 4.13 | 14.45 | 3.5× |
| 250m | 2.89 | 5.78 | 2.0× |
| 500m | 1.93 | 2.89 | 1.5× |
| 1000m | 1.16 | 1.45 | 1.25× |

- HY 實錄佐證：iperf 測試期間新 Kata Pod 被 kubelet 拒——`OutOfcpu: requested 250, used 2055, capacity 2000`；6  Pod（含 3 Kata）即推到節點上限。**密度規劃必須把 overhead 列為每 Pod 固定成本**（HY 結論，本包量化為係數）
- 2 vCPU 節點上 overhead 佔比極大（HY 附帶發現）→ 若正式環境要跑 Kata 密度，應考慮更大機型之 KVM 節點（每 Pod 250m 佔比下降），或接受低密度＋高係數

### 2.7 Micro-Pod 洩漏量化（係數必要附加條款之證據）

shared-std 租戶滿開 20 個預設值（100m/128Mi）Kata Pod：

- 排程佔用＝20×(100m＋250m)＝**7,000m＝3.5 台 t3.large 等價**
- 邊際成本＝3.5×$64.39＝**$225.4/月**；配額粒度收入 $29 → **缺口 $196.4/月**（成本為收入 7.8 倍）
- 結論：不設最小 Pod 粒度條款，任何「配額級」係數（1.1–1.5）都會被小 Pod 策略繞過；§一.3 之 LimitRange 最小值（≥250m）或加價條款為必要配套

### 2.8 與既有文件之接軌

| 文件 | 接軌點 |
|---|---|
| `docs/WORKPKG-JU.md` §2.6③ | 「定價決策未定」→ 本包補上推算與建議值；拍板後 JU 矩陣建議之 1.14 列可升「完成」 |
| `docs/WORKPKG-GL.md` §三.1 | GL 要求「補跑 benchmark（含 Kata Pod 實際開銷）後再定案配額與定價」→ Kata 開銷側已由本包量化；**租戶實際平均用量側仍需 3.7 壓測**（GL 未解事項 1），係數之「實測平均用量×安全係數」驗證（GL R6）待其完成 |
| `docs/WORKPKG-HZ.md` §2.5 | RC 320Mi/250m「維持不改」→ 本包直接以 RC 值為計價帳面，兩者一致 |
| `docs/cost-model.md` §6.5／`docs/pricing.md` | 成本基準 $440.87、六方案毛利待重算 → 本包只給**係數**，不改價；pricing.md 重算時應把 Kata 係數列為獨立變數（§四） |
| `hwyuan-portal/backend/data/plans.yaml` | 若拍板採納，Kata SKU／加購項需新增欄位（如 `kata_pricing_factor`）→ 屬回填工作，需另開工作包＋跑 `pytest tests/test_plans_data.py`（GL §三.9 慣例） |

## 三、bare metal 評估細節（DoD③ 之另一選項）

| 面向 | 現況 | 判定 |
|---|---|---|
| 牌價 | `pricing:GetProducts` 遭拒（voclabs role）；Lab 無 bare metal 執行個體 | **不可得**【不確定】 |
| 實測 | 1.14 全部數據為 NV L1 語境（FR／JU 明示不可與裸金屬對比） | 需整套重測，未做 |
| 隔離強度 | Kata VM＋IMDS 可達（HY §2.3：VM 隔離≠IMDS 隔離）；bare metal＋runc 無 VM 隔離層 | 若賣點是「強隔離」，bare metal 反而不如 Kata＋GNP 路線 |
| 成本 | 無數據；定性：bare metal 單價通常數倍於 large 級執行個體【推定，未查證】 | 無法支持 $29–79 档位 |
| **結論** | **現階段不改 bare metal**；以定價係數（§一.2–3）落地，重評觸發條件見 §一.4 | ✅ 建議 |

## 四、建議落地方式（僅建議，本包未執行任何修改）

1. **拍板**：owner／使用者確認基準係數（建議 K＝1.2／shared-std 層；tier 表 §2.5）與兩條附加條款（§一.3）
2. **回填**（拍板後另開工作包）：`docs/pricing.md` 毛利表以 $440.87 基準＋Kata 係數重算；`plans.yaml` 視產品形式新增 Kata 欄位或獨立 SKU；`STATUS-MATRIX.md` 1.14 列升「完成」（附 JU §三＋本包註記）；`docs/WORKPKG-JU.md` §四.1 之 JK 包定價部分標記由 LP 完成
3. **配套**（拍板後）：Kata 租戶 namespace 之 LimitRange 最小 container request（建議 ≥250m）；網路密集型工作負載之 fair-use 條款（HY 吞吐數據為依據）
4. **驗證**（BL-029／GL 未解事項 1）：3.7 壓測取得租戶實際平均用量後，回算係數是否覆蓋（GL R6：以「實測平均用量×安全係數」定價，不以配額加總當需求）

## 五、未解決事項

1. **係數未拍板**：本包僅為推算與建議；`pricing.md` 六方案、`plans.yaml`、launch-checklist §5.3（`price_cents` 全 null）之最終數字屬 owner／使用者決策（JY §3.4、JK §四.6 一致脈絡）
2. **跨節點 ENI 吞吐未測**（HY 未解事項 1）：網路 premium 無法定數；目前只能給「另計／限制」定性條款
3. **m8i.large 牌價未向官方查證**（JY §6.6）：$0.10584/hr 為第三方 aggregator；上線前以 Pricing Calculator 複核，係數之成本側可能微調（密度係數 1.125 不受單價影響，僅 $12.68/Pod 之金額側受影響）
4. **租戶實際平均用量未測**（GL 未解事項 1）：係數之「用量×安全係數」驗證待 3.7 壓測；若平均用量遠低於配額，實際密度損失小於 §2.6 表，係數可下修；反之若小 Pod 普遍，需更強之 micro-Pod 條款
5. **worker kubelet 保留未套用**（GL 未解事項 2）：若 worker 比照 control 套用 0.26 參數，allocatable 下降，§2.6 密度公式與係數需再校準
6. **KVM 節點不在 terraform 管理內**（cost-model 開頭註記）：Lab 重設後 `hwyuan-worker-kvm` 可能消失 → m8i basis 之 $12.68/Pod 為「節點存在情境」成本；正式環境 Kata 節點機型未定案
7. **開機突發之 CPU 帳面**：250m 覆蓋開機突發屬 HZ 定性判斷，未以受控實驗量化開機期 CPU 峰值（HZ 未解事項 2 之 delta 量測未成功）；若拍板前要更嚴謹，可補 10 秒窗口 delta 量測
8. **NV L1 語境限制**：所有效能數據（97.6%、2.3×、8.6%）不可外推至 bare metal 或不同世代機型；正式環境若換機型需重測

## 六、驗收對照

| 驗收項 | 狀態 | 位置 |
|---|---|---|
| Kata overhead 250m/320Mi 乘 3.10 成本（$440.87 基準／機型單價） | ✅ $12.68（m8i）／$9.96（t3）/月/Pod | §2.1–2.2 |
| 算出一個基準係數 | ✅ **K＝1.2**（算式鏈 1.125×1.025＝1.153→上修） | §一.2、§2.3–2.5 |
| 接 JU（1.14③ 決策缺口） | ✅ 給出係數路線建議＋bare metal 不建議之裁決依據 | §一.4–5、§三 |
| DoD③「定價係數或 bare metal」二選一 | ✅ 建議：定價係數，暫不改 bare metal | §一.4–5 |
| 粒度修正與附加條款（防繞過） | ✅ 粒度表＋micro-Pod 洩漏量化（$196.4 缺口） | §2.3、§2.7 |
| 只寫 `docs/WORKPKG-LP.md`；未刪／未搬任何檔案 | ✅ 本檔為唯一產物 | §七 |
| 繁體中文（台灣用字）、不寫金鑰 | ✅ 全文；無任何憑證內容 | — |
| 同一步驟失敗 3 次即停手 | ✅ 失敗 0 次 | — |

## 七、產出檔案

| 檔案 | 動作 |
|---|---|
| `docs/WORKPKG-LP.md` | 新增（本檔） |

未修改 `docs/pricing.md`、`docs/cost-model.md`、`docs/WORKPKG-JU.md`、`docs/WORKPKG-GL.md`、`docs/WORKPKG-HZ.md`、`docs/WORKPKG-JY.md`、`STATUS-MATRIX.md`、`hwyuan-portal/backend/data/plans.yaml` 或任何其他檔案；未執行任何 AWS／集群寫入動作（本包為純推算＋文書，所有輸入皆引用既有工作包之實測紀錄）。

### 附錄：算式重現（Python）

```python
# 單價（JY，730 hr/月）
m8i = 0.10584*730          # $77.2632
t3  = 0.0832*730           # $60.7360
# overhead/Pod（m8i basis）
ov = 0.25*(m8i/2) + (320/1024)*(m8i/8)   # 9.6579+3.0181 = $12.676
# 密度係數（配額粒度）
k_std = (2000+250)/2000                  # 1.125（CPU 綁定；mem (6144+320)/6144=1.052）
perf  = 1/0.976                          # 1.0246（FR sysbench）
K     = k_std*perf                       # 1.1527 -> 上修 1.2
# 粒度表
for r in (100,250,500,1000,2000): print(r, (r+250)/r)   # 3.5 / 2.0 / 1.5 / 1.25 / 1.125
# micro-Pod 洩漏（shared-std 20x100m Kata）
occ = 20*350                             # 7000m = 3.5 台
cost = occ/2000*64.39                    # $225.37 vs $29 -> 缺口 $196.37
# 密度（HY 公式，系統元件 555m）
for r in (100,250,500,1000): print(r, 1445/(r+250))     # 4.13 / 2.89 / 1.93 / 1.16
```

—— 工作包 LP 完（2026-12-16）。