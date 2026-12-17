# WORKPKG-JY：3.10 成本模型更新（EZ 實測基準＋5 節點＋m8i 成本）

> 日期：2026-12-16（Asia/Taipei）。執行 agent：JY（大包）。
> 規則遵守：只插入、不刪舊字；未刪除或搬移任何檔案；未建立、未修改、未刪除任何 AWS 資源（全部唯讀 `describe-*`）；全文繁體中文（台灣用字）；本檔不含任何金鑰／憑證／token。

## 1. 範圍

- 更新 `docs/cost-model.md`：納入 2026-12-16 實測的 5 節點（含第 5 台 `m8i.large`）、實測 EBS 容量、NLB/ALB、公有 IPv4 數量、RDS 現況，重算固定成本合計與關機情境，並標記定價基準連動。
- 新增本檔 `docs/WORKPKG-JY.md`（工作包紀錄）。
- 不在範圍：釋放未掛 EIP、停用 GuardDuty、改 RDS Multi-AZ、改價（`docs/pricing.md` 重算）——皆留待 owner／使用者決定。

## 2. 輸入（唯讀）

- `docs/RESOURCE-INVENTORY.md`（WORKPKG-EZ 盤點，≈$342.05/月 基準）。
- `docs/cost-model.md`（舊快照：4 節點 ≈$277/月）。
- `docs/WORKPKG-CV.md`、`docs/pricing.md`（定價側舊基準 $277）。
- `docs/WORKPKG-GG.md` §2.1（節點權威值）、`docs/WORKPKG-HT.md`（5 節點註記）。
- 本輪 AWS 唯讀查詢（region us-west-2、profile `hwyuan`，全部 rc=0）：
  - `aws ec2 describe-instances`（tag `project=hwyuan`、running）：5 台——`i-089739bd5c907ece9`（control，t3.large）、`i-0be8fe69d3ce5fab2`（worker-1，t3.large）、`i-09ea8faaf36422b4e`（worker-2，t3.large）、`i-0e7dea754142475b3`（worker-3，t3.large）、`i-0eacd984ee9376403`（worker-kvm，**m8i.large**）。
  - `aws ec2 describe-volumes`（上述 5 台挂载）：**8 顆 gp3 合計 187 GiB**（30+2／30／5+30／30+20／40）。
  - `aws ec2 describe-addresses`：**6 個 EIP 全部 Attach=null**（未掛載）。
  - `aws rds describe-db-instances`：`hwyuan-portal-db` db.t3.micro／postgres／20 GB／**MultiAZ=true**（與 EZ 盤點時 Single-AZ 不同）。
  - `aws elbv2 describe-load-balancers`：`hwyuan-apps-nlb`（network）＋`hwyuan-console-alb`（application）皆 active。
- m8i.large 牌價：AWS `pricing:GetProducts` 被拒（AccessDeniedException，voclabs role）；改以 instances.vantage.sh 頁面內嵌牌價資料解析——us-west-2 On-Demand Linux **$0.10584/hr**、Spot 平均 ≈$0.048/hr（與頁面顯示 $0.106／$0.048 一致）。【第三方 agregator，未向官方 API 查證】

## 3. 產出與關鍵數字（python 復算，730 hr/月）

### 3.1 固定成本合計（全時運行）≈ **$440.87/月**

| 項目 | 算式 | 每月 |
|---|---|---|
| EC2 4×t3.large | 4×$0.0832×730 | $242.94 |
| EC2 1×m8i.large | $0.10584×730 | $77.26 |
| EBS gp3 187 GiB | 187×$0.08【推定】 | $14.96 |
| RDS Multi-AZ 執行個體 | 2×$0.017×730 | $24.82 |
| RDS gp2 20 GB（Multi-AZ） | 20×$0.115×2【推定】 | $4.60 |
| NLB＋ALB base | 2×$0.0225×730【推定】 | $32.85 |
| 公有 IPv4 ×11 | 11×$0.005×730【推定】 | $40.15 |
| Route 53 ×3 zones | 3×$0.50【推定】 | $1.50 |
| Secrets Manager ×4 | 4×$0.40【推定】 | $1.60 |
| S3/ECR/EFS 上限 | 【推定】 | $0.18 |
| **合計** | | **$440.87**（≈$0.6039/hr、≈$14.70/日） |

### 3.2 與 EZ ≈$342.05/月 差異：+$98.82

- m8i.large 第 5 節點：+$77.26（與 t3.large 價差 $0.02264/hr ≈ +$16.53/月；NV 無額外費用）
- EBS 147→187 GiB：+$3.20
- RDS Single-AZ→Multi-AZ：+$14.71
- 公有 IPv4 10→11：+$3.65

### 3.3 關機情境

- EC2 全停、RDS/NLB/ALB/EIP 續留：≈**$102.41/月**
- 上述＋RDS 也停：≈**$77.59/月**

### 3.4 定價連動【推定，未拍板】

- Starter $29×10＝$290 → 毛利 ≈−52%；兩平 16 個 Starter（$464）。
- Pro $79×6＝$474 → 毛利 ≈7%；兩平 6 個 Pro。
- 夜停 3 台 t3 worker（12 hr/日）＋m8i 全時：總成本 ≈$349.77/月，兩平 ~12 個 Starter。
- `docs/pricing.md`（CV 基準 $277）毛利表已過時，需重算後送使用者確認。

## 4. 修改檔案清單

| 檔案 | 動作 |
|---|---|
| `docs/cost-model.md` | 插入：開頭 WORKPKG-JY 註記、§4 註記、新增 §6（6.1–6.6）；舊字全部保留 |
| `docs/WORKPKG-JY.md` | 新增（本檔） |

未修改：`docs/RESOURCE-INVENTORY.md`、`docs/pricing.md`、任何 terraform／lab 檔案；未執行任何 AWS 寫入動作。

## 5. 驗收對照

- [x] `docs/cost-model.md` 更新到最新實測（5 節點、m8i、187 GiB EBS、NLB/ALB、IPv4×11、RDS Multi-AZ）。
- [x] 固定成本合計重算並給出與 EZ ≈$342.05 的差異分解（+$98.82 → ≈$440.87）。
- [x] 關機情境重算（$102.41／$77.59）。
- [x] 定價基準連動標記（§4 註記＋§6.5），未擅自改價。
- [x] 只插入不刪舊字；無簡體殘字（python 掃描 §6 與兩註記：僅繁簡同形字誤報）。
- [x] 無金鑰／憑證寫入。
- [x] `docs/WORKPKG-JY.md` 存在且含範圍／輸入／產出／驗收／修改清單／未解事項。

## 6. 未解決事項（留待主 agent／owner）

1. m8i.large $0.10584/hr 為第三方 aggregator 值，未向 AWS Pricing API 查證（`pricing:GetProducts` 被拒）；上線前以 Pricing Calculator 複核。
2. RDS `MultiAZ=true` 何時、為何啟用未確認（非本包動作）；若為 Lab 平台行為需標記為環境變數。
3. 第 5 節點（m8i.large）不在 terraform 管理內，Lab 重設後可能消失；$77.26/月 為「存在情境」成本。
4. 6 個未掛 EIP（$21.90/月）與 GuardDuty detector 之釋放／停用：待 owner 授權（本包未處置）。
5. `docs/pricing.md` 六方案毛利需依 $440.87 基準重算；定價仍未拍板（`docs/phase3/launch-checklist.md` §5 第 3 項 🟡）。
6. EZ 盤點表是否已含第 5 節點成本不確定（其 EC2 列僅 4×t3.large）；本輪以實查 5 台為準。

## 7. 驗證指令（唯讀，可重跑）

```bash
aws ec2 describe-instances --region us-west-2 --profile hwyuan \
  --filters Name=tag:project,Values=hwyuan Name=instance-state-name,Values=running \
  --query 'Reservations[].Instances[].{ID:InstanceId,Type:InstanceType}' --output table
aws ec2 describe-volumes --region us-west-2 --profile hwyuan \
  --filters Name=attachment.instance-id,Values=i-089739bd5c907ece9,i-0be8fe69d3ce5fab2,i-09ea8faaf36422b4e,i-0e7dea754142475b3,i-0eacd984ee9376403 \
  --query 'Volumes[].{ID:VolumeId,Size:Size}' --output table
aws ec2 describe-addresses --region us-west-2 --profile hwyuan --query 'Addresses[].{Alloc:AllocationId,Attach:InstanceId}' --output table
aws rds describe-db-instances --region us-west-2 --profile hwyuan --query 'DBInstances[].{Class:DBInstanceClass,MultiAZ:MultiAZ}' --output table
aws elbv2 describe-load-balancers --region us-west-2 --profile hwyuan --query 'LoadBalancers[].{Name:LoadBalancerName,Type:Type,State:State.Code}' --output table
```

算式復算：見 §3 表格；月時數 730 hr（8760÷12）。