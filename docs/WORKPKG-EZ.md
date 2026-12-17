# 工作包 EZ：AWS 資源盤點＋每小時成本估算

> 執行日期：2026-12-16｜執行者：subagent（工作包 EZ）
> 範圍：新增 `docs/RESOURCE-INVENTORY.md`、本檔。未改其他檔案、未刪除或搬移任何檔案、未對 AWS 做任何寫入操作（全部唯讀 `describe-*`／`list-*`）。
> 環境：`AWS_PROFILE=hwyuan`（經 `~/.local/bin/awslab-sync` 刷新，`sts get-caller-identity` 驗證通過：account 175827184138、role voclabs）。

---

## 1. 執行步驟

| # | 步驟 | 結果 |
|---|---|---|
| 1 | 刷新creds（`awslab-sync`）＋`sts get-caller-identity` | ✅ 帳號 175827184138，region us-west-2 |
| 2 | EC2／EBS／EIP／NAT／VPC 盤點（`aws ec2 describe-*`） | ✅ 4× t3.large running；7 顆 gp3 共 147 GiB；6 個未掛載 EIP；無 NAT；1 VPC |
| 3 | RDS／ELB／EFS 盤點 | ✅ 1× db.t3.micro postgres 18.3（available）；NLB＋ALB 皆 active；1 EFS（18 KB、3 mount targets） |
| 4 | Route53／ACM／Cognito／S3／SNS／ECR 盤點 | ✅ 3 public zones；2 ACM ISSUED；2 pools；2 buckets；2 topics；3 repos |
| 5 | GuardDuty／Lambda／EventBridge／Secrets／KMS／CloudTrail／CloudWatch／AMI／快照／RDS 快照 盤點 | ✅ GuardDuty 1 detector；EB 3 rules；Secrets 4；KMS CMK 0；其餘皆 0 |
| 6 | 容量實查：`s3 ls --summarize`（S3）、`ecr describe-images`（ECR）、`cloudwatch get-metric-statistics`（BucketSizeBytes 無資料，改用 ls 加總） | ✅ S3 ≈0.18 GB；ECR ≤1.81 GB（上限，未去層） |
| 7 | 價格查證：ALB/NLB 每小時價（web search 交叉：$0.0225/hr 牌價、LCU $0.008／NLCU $0.006）；Pricing API 依 skill 記載被 voclabs 拒絕，未尝试 | ✅ 單價標【推定】並注明來源 |
| 8 | Python 復算每小時／每月成本（730 hr 約定）＋關機情境 | ✅ 見 §3 |
| 9 | 撰寫 `docs/RESOURCE-INVENTORY.md` | ✅ 完成 |

失败重試紀錄：`aws elasticfilesystem describe-file-systems` 第一次因 CLI 别名解析錯誤 rc=2，改用 `aws efs describe-file-systems` 成功（1 次重试，未達 3 次停手門檻）。

## 2. 盤點結果摘要（詳表見 `docs/RESOURCE-INVENTORY.md`）

- **運算／儲存**：EC2 4× t3.large（running）、EBS gp3 147 GiB（7 顆）、RDS db.t3.micro×1、EFS×1（18 KB）。
- **網路**：NLB×1＋ALB×1（皆 active，與舊文件「無 LB」記載不符）、Route53 public zones×3、ACM 憑證×2（ISSUED）、**6 個未掛載 EIP**、無 NAT Gateway。
- **應用／安全**：Cognito×2、S3×2（≈0.18 GB）、SNS×2、ECR×3（≤1.81 GB 上限）、GuardDuty×1、EventBridge×3、Secrets Manager×4、KMS CMK 0、Lambda／CloudTrail／CloudWatch logs／alarms／自有 AMI／快照 皆 0。

## 3. 成本估算（Python 復算，730 hr/月）

固定合計（全時運行）：**≈ $0.4686/hr ≈ $342.05/月 ≈ $11.40/日**

| 項目 | 每小時 | 每月 |
|---|---|---|
| EC2 4× t3.large @ $0.0832 | $0.3328 | $242.94 |
| EBS gp3 147 GiB @ $0.08/GB-月 | $0.0161 | $11.76 |
| RDS db.t3.micro @ $0.017/hr | $0.0170 | $12.41 |
| RDS gp2 20 GB @ $0.115/GB-月 | $0.0032 | $2.30 |
| NLB @ $0.0225/hr【推定】 | $0.0225 | $16.43 |
| ALB @ $0.0225/hr【推定】 | $0.0225 | $16.43 |
| 公有 IPv4 ×10 @ $0.005/hr【推定】 | $0.0500 | $36.50 |
| Route53 ×3 ＋ Secrets ×4 ＋ S3／ECR／EFS | ≈$0.0044 | ≈$3.28 |

用量依存（未入合計）：GuardDuty $2–5/月【推定】、LCU/NLCU <$5/月【推定】→ **總估算 ≈ $0.472–0.475/hr ≈ $344–347/月**。

關機情境：EC2 stop（RDS/LB 續留）≈ $84.51/月；RDS 也停 ≈ $69.80/月。

## 4. 與既有文件的差異（僅記錄，未修改他檔）

| 文件 | 舊記載 | 實查 |
|---|---|---|
| `docs/cost-model.md` §1 | 「NLB/ALB/NAT：無（任務 1.5 未做）」 | NLB＋ALB 已存在且 active；NAT 仍無 |
| `docs/COST-ESTIMATE-CURRENT.md` | 合計 ≈$263/月；root volume 假設 4×8 GB | 實查 EBS 147 GiB；含 LB/IPv4×10/R53/Secrets 後 ≈$342/月 |
| `lab/AWS_RESOURCES.md` | 1 pool／1 topic／1 bucket／2 repos | 2／2／2／3 |

## 5. 交付與驗收

- [x] `docs/RESOURCE-INVENTORY.md`（新檔）：資源總表（含識別碼）＋每小時成本估算＋關機情境＋不確定事項。
- [x] `docs/WORKPKG-EZ.md`（本檔）。
- [x] 所有數字要嘛實查（資源識別碼、數量、容量）、要嘛標【推定】（單價）；無金鑰写入任何檔案。
- [x] 未刪除／未搬移任何檔案；未對 AWS 做寫入操作；無步驟失敗超過 3 次。

## 6. 留待主 agent 決定（本包未執行）

1. 釋放 6 個未掛載 EIP（省 $21.90/月）——屬刪除操作，超出本包範圍。
2. 停用 GuardDuty detector（離 Lab 前）——屬寫入操作。
3. 以本盤點更新 `docs/cost-model.md` §1／`docs/COST-ESTIMATE-CURRENT.md`／`lab/AWS_RESOURCES.md` 的過時記載——超出本包寫入範圍（本包僅准寫兩個新檔）。