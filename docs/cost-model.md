# 3.10 成本模型（COST-MODEL）

> 〔WORKPKG-HT 註記（2026-12-16）〕本檔「4 節點／4 台」等敘述為 2026-12-16 第 5 台加入前的舊快照文字，依「只插入、不刪舊字」原則保留原文。叢集現況實為 **5 節點**：第 5 台 `hwyuan-worker-kvm`（`i-0eacd984ee9376403`、`m8i.large`、Nested Virtualization enabled、`172.31.6.23`／`184.35.219.188`、us-west-2c、RKE2 worker、Ready、供 Kata/KVM 驗證）。⚠️ 此節點為手動 launch、不在 terraform 管理內，**Lab 重設後可能消失**；是否長期保留待 owner 確認。權威值見 `docs/WORKPKG-GG.md` §2.1，詳情見 `docs/WORKPKG-GV.md`、`docs/WORKPKG-HT.md`。

> 〔WORKPKG-JY 註記（2026-12-16）〕§1–§5 的「4 節點／32 GiB EBS／IPv4×4／NLB・ALB 無／≈$277/月」為舊快照，依「只插入、不刪舊字」原則保留。**最新實測成本模型見 §6**：5 節點（含 m8i.large）、EBS 187 GiB、公有 IPv4×11、NLB＋ALB active、RDS 現已 Multi-AZ，固定合計 **≈$440.87/月**（EZ 盤點 ≈$342.05/月 ＋ m8i $77.26 ＋ EBS 增量 $3.20 ＋ RDS Multi-AZ $14.71 ＋ IPv4 增量 $3.65）。定價基準連動見 §6.5 與 §4 註記。

> ⚠️ 本文件所有數字除「實查」標記外，一律為【推定】——是估算與建議，不是使用者要求，也不是 AWS 官方報價。實際價格請以 AWS Pricing Calculator 與帳單為準。
>
> 撰寫日期：2026-12-16

## 1. 實際資源盤點（實查，`aws ec2 describe-*`／`aws rds describe-*`，us-west-2）

> 盤點來源：`lab/AWS_RESOURCES.md`（S3／ECR／SNS／Cognito，2026-12-16 實查驗證輸出）、`lab/RDS-STATE.md`（RDS）、本檔 §2 沿用的 EC2/EBS 盤點（`aws ec2 describe-*` 實查）。AWS_RESOURCES.md 本身不含 EC2／RDS 條目，故 EC2／RDS 以另兩份文件為準。

| 資源 | 實際規格 | 數量 |
|---|---|---|
| EC2 | t3.large（2 vCPU / 8 GiB） | 4（1 control + 3 worker） |
| EBS | gp3，每顆 8 GiB | 4 |
| RDS | db.t3.micro、postgres 18.3、20 GB gp2、Single-AZ（`lab/RDS-STATE.md`） | 1 |
| 公有 IPv4 | 4 節點皆有公網 IP（`docs/EXPOSURE-SCAN.md` 掃描結果） | 4 |
| S3 / ECR / Cognito / SNS | Lab 階段用量極小（個位數 GB 等級）【推定】（`lab/AWS_RESOURCES.md`） | — |
| NLB / ALB / NAT Gateway | 無（任務 1.5 未做） | 0 |
| Security Group | `sg-0a0ded879f15b2787` 等；SG 本身不計費 | — |

## 2. 固定成本估算（【推定】，用公開隨選價格）

> **演算法约定**：月時數一律用 **730 hr**（＝8760÷12，AWS 官方慣用值）；所有「月成本 ＝ 單價 × 數量 × 730」。單價来源：t3.large $0.0832/hr 為任務指定值；gp3 $0.08/GB-月、RDS gp2 $0.115/GB-月、公有 IPv4 $0.005/hr 為記憶中的公開價【推定】；RDS db.t3.micro $0.017/hr 見 `lab/RDS-STATE.md`。

### EC2（主要成本）

- 單價：t3.large ≈ **$0.0832/hr**（us-west-2 隨選 Linux，任務指定值；未另行查價，若與官方價不符以官方為準）
- 4 台全時運行：$0.0832 × 4 × 730 = **$242.94/月**（≈ $0.3328/hr ≈ $7.99/日）
- 若省電模式夜間停 3 台 worker（每日 12 hr 運行）：$0.0832 × (1×730 + 3×365) = **$121.47/月**【推定，Lab 未實作】（舊稿以 30 天簡算得 ~$150，本輪改用 730 hr 精算）

### EBS gp3

- 單價：gp3 ≈ $0.08/GB-月（含 3000 IOPS / 125 MB/s 基線，免加購）【推定】
- Lab：4 × 8 GiB × $0.08 = **$2.56/月**（實查容量 × 推定單價）
- 正式環境若控制節點加 etcd 獨立卷、每節點 30–50 GiB：4 × 40 GiB × $0.08 = **$12.80/月**【推定】

### RDS PostgreSQL（`lab/RDS-STATE.md`，2026-12-16 實查 available）

- 執行個體：db.t3.micro ≈ $0.017/hr × 730 = **$12.41/月**【推定】
- 儲存：20 GB gp2 × $0.115/GB-月 = **$2.30/月**【推定】
- 小計：**$14.71/月**；備份 retention 1 天，備份儲存超出免費額度部分未計（金額極小【推定】）
- Multi-AZ=false；正式環境若改 Multi-AZ db.t3.micro ≈ 2×$12.41 + 儲存×2 ≈ **$29.4/月**【推定】

### 公有 IPv4（2024-02 起 AWS 對所有公有 IPv4 收費）

- 4 個公有 IP × $0.005/hr × 730 = **$14.60/月**【推定】（執行個體停止時 IP 释放、此費消失；EIP 保留則仍計費）

### 其他（皆【推定】，Lab 現況接近免費）

| 項目 | 估算 | 備註 |
|---|---|---|
| S3 儲存 | < $1/月（< 50 GB × $0.023/GB） | 租戶網站靜態檔少量；bucket `hwyuan-lab-artifacts-175827184138` 已建（versioning Enabled） |
| S3 請求 | ≈ $0 | 免費層內【推定】 |
| ECR 儲存 | < $1/月（約 5 GB × $0.10/GB-月） | 2 個 repo（backend／frontend），映像少 |
| ECR 傳輸 | ≈ $0 | 拉取下載在免費額度內【推定】 |
| Cognito | $0 | 50 MAU 免費層內【推定】；超出後 $0.0055/MAU |
| SNS | ≈ $0 | 1 個 topic（`hwyuan-platform-alerts`），发布量極小【推定】 |
| Route 53 | ~$0.50/月（1 個 hosted zone） | 【推定】，若用域名 |
| 資料 outbound | < $5/月（100 GB 內） | 免費層 100 GB/月【推定】 |

### 合計（Lab 現況）

**全時運行**（含 RDS 與 IPv4）：

| 項目 | 算式 | 月成本 |
|---|---|---|
| EC2 | $0.0832 × 4 × 730 | $242.94 |
| EBS | 32 GiB × $0.08 | $2.56 |
| RDS 執行個體 | $0.017 × 730 | $12.41 |
| RDS 儲存 | 20 GiB × $0.115 | $2.30 |
| 公有 IPv4 | $0.005 × 4 × 730 | $14.60 |
| 雜項（S3/ECR/R53/SNS） | 上限加總 | ≈ $2.15 |
| **合計** | | **≈ $277/月**（不含 IPv4 則 ≈ $262） |

- 日成本 ≈ $277 ÷ 30 ≈ **$9.2/日**【推定】
- **已關機情境**（EC2 全部 stop、非 hibernate）：
  - EC2 計算費 $0（stop 狀態不计 cpu/mem）；公有 IP 释放 → IPv4 費 $0
  - 仍計費：EBS $2.56 + RDS（若續跑）$14.71 + 雜項 ≈ $2.15 → **≈ $19.4/月**
  - 若 RDS 也停（Lab 可停，最多 7 天後自動重啟【推定】）：EBS $2.56 + RDS 儲存 $2.30 + 雜項 ≈ $2.15 → **≈ $7.0/月**
  - 注意：stop 期间 EBS／RDS 儲存與快照費用仍在；「關機省成本」省的是 EC2 計算費＋IPv4 費（$242.94＋$14.60）
- 正式環境假設（4 × t3.large + 160 GiB gp3 + RDS Multi-AZ + S3/ECR/Cognito 小用量 + 1 ALB ~$16 + NAT Gateway ~$32 + IPv4×4）：
  **月 ≈ $330–380**【推定】（ALB/NAT 為任務 1.5 正式架構才会有的成本；本輪把舊稿 $300–340 因納入 RDS Multi-AZ 與 IPv4 上修）

## 3. 变动成本與規模效應（【推定】）

- 每增加 1 租戶：主要增加的是 S3 儲存/請求與可能的獨立 namespace 開銷（K8s 層面邊際成本 ≈ $0）；EC2 在 4 節點容量內可承載多租戶，**邊際成本趋近於零，直到需要擴 node**。
- 擴 node 臨界點【推定】：t3.large 單台可跑約 10–20 個輕量租戶 pod（視規格而定）；超過後每 +1 台 t3.large = +$60.7/月（$0.0832 × 730）＋IPv4 $3.65/月 ≈ **+$64.3/月**。
- Windows 授權、PTC 多架構儲存、egress/跨 AZ 流量：DoD 提及，但 Lab 無此類資源，**不確定**，未列入估算。

## 4. 方案定價草案（【推定】，建議值，非使用者要求）

假設：10 個租戶分攤固定成本、目標毛利 40–60%。**成本基準以本輪重算的 ≈$277/月（含 RDS、IPv4）為準**。

> 〔WORKPKG-JY 註記〕成本基準已更新為 **≈$440.87/月**（§6）：Starter $29×10＝$290 時毛利轉負（≈−52%）；兩平點上修為 **16 個 Starter 或 6 個 Pro**（$474，毛利 ≈7%）。本表數字保留舊基準供對照；`docs/pricing.md`（WORKPKG-CV）之毛利與兩平點需依 §6 基準重算後再拍板。

| 方案 | 月費【推定】 | 內容 | 備註 |
|---|---|---|---|
| Free（試用心） | $0 | 1 個租戶、共享 namespace、無 SLA、自帶域名 | 獲客用；成本由其他租戶 Cover |
| Starter | $29/租戶/月 | 獨立 namespace、ResourceQuota、基本支援 | 10 租戶 → $290，毛利 ≈ (290−277)/290 ≈ **4%**【推定】（舊稿用 $246 基準算 15%，纳入 RDS/IPv4 後下修） |
| Pro | $79/租戶/月 | 獨立節點池可選、SLA 99.5%、每日備份 | 4 租戶即 $316，毛利 ≈ (316−277)/316 ≈ **12%**【推定】；5 租戶 $395 → 30% |
| Enterprise | $249+/租戶/月 | dedicate 節點、自訂 SLO、優先支援 | 【推定】 |

- 損益兩平【推定】（成本 $277/月）：$277 ÷ $29 ≈ **10 個 Starter 租戶**；或 **4 個 Pro 租戶**（$316 > $277）。
- 若夜間停 3 台 worker（EC2 降至 $121.47，總成本 ≈ $155/月），兩平點降至 ~6 個 Starter 或 2 個 Pro【推定】。
- 若正式環境（≈$330–380/月），Starter 兩平點升至 ~12–14 個租戶；**Starter $29 在正式環境毛利為負或持平，定價拍板時需重新考慮**（decisions.md 第 12 項結構已定、價格待使用者確認）。

## 5. 不確定事項

- t3.large $0.0832/hr 為任務指定值，**未向 AWS API 查證**；gp3／RDS gp2／IPv4／S3／ECR／Cognito 單價為記憶中的公開價【推定】，上線前應以 Pricing Calculator 复核。
- **本輪（工作包 AH，2026-12-16）重算**：纳入 RDS db.t3.micro（$14.71/月，來源 `lab/RDS-STATE.md`）與公有 IPv4（$14.60/月）；Lab 全時運行由舊稿 ≈$246 上修為 **≈$277/月**；已關機情境 ≈$19.4（RDS 續跑）／≈$7.0（RDS 也停）。所有算式見 §2，可用 python 復算。
- Lab 帳單實際金額未取得（無 `ce:GetCostAndUsage` 權限或延遲），**實際成本可能與估算有落差**。
- RDS 備份儲存、CloudWatch 詳細監控等未列入（金額極小或不存在【推定】）。
- DoD 要求的 Windows 授權、PTC、egress/跨 AZ 流量項目：Lab 無對應資源，無法估算，記為**不確定**。

## 6. WORKPKG-JY 實測更新（2026-12-16）：5 節點／m8i／實測資源

> 來源：本輪 `aws ec2 describe-instances／describe-volumes／describe-addresses`、`aws rds describe-db-instances`、`aws elbv2 describe-load-balancers`（us-west-2、profile `hwyuan`，全部唯讀、rc=0）＋ `docs/RESOURCE-INVENTORY.md`（WORKPKG-EZ 盤點）＋ m8i.large 牌價（instances.vantage.sh 頁面內嵌資料，us-west-2 On-Demand Linux $0.10584/hr；AWS `pricing:GetProducts` 仍被拒、無法向官方 API 查證）。算式以 python 復算（730 hr/月），紀錄見 `docs/WORKPKG-JY.md`。

### 6.1 節點與機型（實查，5 台全 running）

| 節點 | 執行個體 | 機型 | 單價/hr | 月成本（×730） |
|---|---|---|---|---|
| `hwyuan-control` | `i-089739bd5c907ece9` | t3.large | $0.0832（任務指定值） | $60.74 |
| `hwyuan-worker-1` | `i-0be8fe69d3ce5fab2` | t3.large | $0.0832 | $60.74 |
| `hwyuan-worker-2` | `i-09ea8faaf36422b4e` | t3.large | $0.0832 | $60.74 |
| `hwyuan-worker-3` | `i-0e7dea754142475b3` | t3.large | $0.0832 | $60.74 |
| `hwyuan-worker-kvm` | `i-0eacd984ee9376403` | **m8i.large**（NV enabled） | **$0.10584**【實測牌價源：vantage 內嵌資料】 | **$77.26** |
| **EC2 小計** | | | **$0.43864/hr** | **$320.21/月** |

- m8i.large 與 t3.large 價差：$0.10584 − $0.0832 = **$0.02264/hr ≈ +$16.53/月**（m8i 為第 5 節點新增成本的主體；NV 本身無額外費用）。
- m8i.large Spot（us-west-2）≈ $0.048/hr【推定，vantage 顯示】；Lab 未用 Spot，不列入。

### 6.2 固定成本合計（全時運行，【推定】單價除標記外）

| 項目 | 算式 | 每小時 | 每月 |
|---|---|---|---|
| EC2（4×t3.large＋1×m8i.large） | 4×$0.0832＋$0.10584 | $0.43864 | $320.21 |
| EBS gp3 **187 GiB**（8 顆：30+2／30／5+30／30+20／**40**） | 187 × $0.08 ÷ 730【推定】 | $0.0205 | $14.96 |
| RDS db.t3.micro **Multi-AZ**（實查 `MultiAZ=true`，與 EZ 盤點時 Single-AZ 不同） | 2 × $0.017 | $0.0340 | $24.82 |
| RDS gp2 儲存 20 GB（Multi-AZ ×2） | 20 × $0.115 × 2 ÷ 730【推定】 | $0.0063 | $4.60 |
| NLB `hwyuan-apps-nlb` ＋ ALB `hwyuan-console-alb`（皆 active） | 2 × $0.0225【推定】＋LCU 用量另計 | $0.0450 | $32.85 |
| 公有 IPv4 **×11**（5 執行個體公網 IP＋6 未掛載 EIP） | 11 × $0.005【推定】 | $0.0550 | $40.15 |
| Route 53 zones ×3 | 3 × $0.50/月【推定】 | $0.0021 | $1.50 |
| Secrets Manager ×4 | 4 × $0.40/月【推定】 | $0.0022 | $1.60 |
| S3 ≈0.18 GB＋ECR ≤1.81 GB＋EFS 18 KB | 上限加總【推定】 | ≈$0.0003 | ≈$0.18 |
| **固定合計** | | **≈$0.6039/hr** | **≈$440.87/月**（≈$14.70/日） |

用量依存（未列入）：GuardDuty $2–5/月【推定】、NLB NLCU／ALB LCU <$5/月【推定】、RDS 備份儲存可忽略【推定】→ 含用量依存總估算 **≈$344–347（EZ 舊基準）上修至 ≈$443–448/月【推定】**。

### 6.3 與 EZ 盤點（≈$342.05/月）的差異分解

| 差異來源 | 金額/月 | 說明 |
|---|---|---|
| 第 5 節點 m8i.large | +$77.26 | EZ 盤點時未含（或 EZ 表僅列 4×t3）【不確定 EZ 表是否已含；本輪實查 5 台】 |
| EBS 147→187 GiB | +$3.20 | 新增 m8i 節點 40 GiB gp3 根碟 |
| RDS Single-AZ→Multi-AZ | +$14.71 | 本輪實查 `MultiAZ=true`；EZ 盤點記 Single-AZ |
| 公有 IPv4 10→11 | +$3.65 | 第 5 節點自帶公網 IP（非 EIP） |
| **合計差異** | **+$98.82** | $342.05 → **$440.87** |

### 6.4 關機情境（EC2 全 stop、非 hibernate）

| 情境 | 每月 | 說明 |
|---|---|---|
| EC2 全停、RDS／NLB／ALB／EIP 續留 | **≈$102.41** | EBS $14.96＋RDS Multi-AZ $29.42＋NLB/ALB $32.85＋6 未掛 EIP $21.90＋R53 $1.50＋Secrets $1.60＋雜項 $0.18 |
| 上述＋RDS 也停 | **≈$77.59** | 僅剩 RDS 儲存 $4.60＋上述固定項 |

- 6 個未掛載 EIP（$21.90/月）與 GuardDuty 仍為成本黑洞；EC2 關機**不會**停止未掛 EIP、NLB/ALB、GuardDuty 計費（`docs/RESOURCE-INVENTORY.md` §3）。本包未執行任何釋放／停用動作。

### 6.5 定價基準連動（【推定】，需 owner／使用者拍板）

- 成本基準 $277（§2 舊）／$342.05（EZ）→ **$440.87**（本輪）。
- Starter $29：10 租戶收入 $290 → 毛利 **≈−52%**；兩平點 **16 個 Starter**（$464）。
- Pro $79：6 租戶收入 $474 → 毛利 **≈7%**；兩平點 **6 個 Pro**。
- 夜停 3 台 t3 worker（每日 12 hr）＋m8i 全時：EC2 ≈$229.10 → 總成本 ≈$349.77/月【推定】，兩平點回到 ~12 個 Starter。
- `docs/pricing.md`（WORKPKG-CV）以 $277 為基準之毛利表**已過時**；六方案建議價（0/29/79/199/799/279）需依本基準重算後送使用者確認（`docs/phase3/launch-checklist.md` §5 第 3 項仍 🟡）。

### 6.6 本輪不確定事項

- m8i.large $0.10584/hr 來自第三方 aggregator（vantage 內嵌牌價資料），**未向 AWS Pricing API 查證**（`pricing:GetProducts` 被拒）；上線前應以 Pricing Calculator 複核。
- RDS `MultiAZ=true` 為本輪實查新狀態；**何時、為何啟用未確認**（非本包動作）；若為 Lab 平台自動行為，成本模型需標記為環境變數。
- 第 5 節點不在 terraform 管理內，Lab 重設後可能消失 → $77.26/月 為「存在情境」成本【推定】。
- 6 個未掛 EIP 是否可釋放、GuardDuty 是否停用：待 owner 決定，本包未處置。