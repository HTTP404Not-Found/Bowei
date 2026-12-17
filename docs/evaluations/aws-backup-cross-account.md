# 評估：AWS Backup 跨帳號跨 Region（任務 2.1b）

> 版本：v0.1（2026-12-16）｜工作包 W｜依據：`plan/docs/tasks.md` 第 302–303 行 DoD。
> 狀態：設計評估。本任務本質上無法在單一 Learner Lab 帳號完成，文件定位為「正式環境設計＋Lab 可驗證的局部」。

## 1. 目的

把平台關鍵資料（RDS 快照、EBS 快照）以 AWS Backup 複製到「備份帳號」（跨帳號 isolation，主帳號被攻陷時備份仍存）與「第二 Region」，並完成一次還原演練，驗證 DR 可行性。

## 2. 對應 DoD 逐條

DoD 原文：「RDS 與 EBS 快照複製到備份帳號與第二 Region；還原演練成功」。

| DoD 項目 | 設計回應 |
|---|---|
| RDS 快照複製 | AWS Backup vault＋Backup Plan：resource 選 RDS（`aws backup` 原生支援 RDS whole-instance backup【推定：依 AWS Backup 服務文件】），cross-account copy 用 vault access（resource-based policy 或 IAM role）授予備份帳號寫入 |
| EBS 快照複製 | 同上 Backup Plan 纳入 EBS volume 資源；或既有 EBS CSI 快照＋Backup Plan 標籤選取 |
| 跨帳號 | 備份帳號建 IAM role 允許主帳號 Backup service assume（`backup.amazonaws.com` service principal【不確定：確切 principal 需以官方文件為準】）；或反向：備份帳號 role trust 主帳號 |
| 跨 Region | Backup Plan 的 cross-region copy 設定；第二 Region 建議 us-west-1 或 us-east-1（與主 Region us-west-2 同海岸【推定】；Learner Lab 僅 us-west-2，此項正式環境才做） |
| 還原演練 | 在備份帳號或第二 Region 還原一份 EBS 快照成 volume、掛到測試 EC2 驗資料；RDS 還原成新執行實例後驗一致性 |

## 3. 開源／AWS 元件選型

本任務以 AWS 原生服務為主，無開源元件需求：

| 服務 | 來源 | 用途 |
|---|---|---|
| AWS Backup | https://docs.aws.amazon.com/aws-backup/ | vault、backup plan、cross-account/region copy |
| Terraform AWS provider（`aws_backup_vault`、`aws_backup_plan`、`aws_rds_cluster` 等資源） | https://registry.terraform.io/providers/hashicorp/aws/latest/docs | IaC 化；既有 `hwyuan-infra` 根模組刻意不含 IAM，跨帳號角色放獨立 module【推定】 |
| AWS RAM（可選） | https://docs.aws.amazon.com/ram/ | 跨帳號共享 vault 的替代路徑【不確定：Backup 是否直接支援 RAM share，需查官方】 |

## 4. 部署方式（AWS 資源，非 K8s）

Terraform 新增 module `hwyuan-infra/modules/backup`（僅設計，不改檔）：

1. `aws_backup_vault`（主帳號＋備份帳號各一）。
2. `aws_backup_plan`：daily、retention 7–30d【推定】、cross_region_settings 指第二 Region vault、cross_account_settings 指備份帳號。
3. `aws_backup_selection`：以 tags（`hwyuan.uk/backup=rds|ebs`）選資源。
4. 跨帳號 IAM role（trust 關係寫死帳號 ID 變數，不含金鑰）。
5. 還原演練 script（正式帳號執行，手動）。

## 5. 風險與限制

1. **Learner Lab 硬阻塞**：Lab 為單一帳號、不能建 IAM role、僅 us-west-2 → 跨帳號與跨 Region **在 Lab 完全不可驗證**；Lab 可做的僅是「單帳號內 AWS Backup vault＋plan 建立」【未實測，且 Lab 憑證已撤銷】。
2. **憑證撤銷**：`voc-cancel-cred` explicit deny 期間一切 AWS 寫入冻結。
3. **費用**：cross-region 複製會產生跨區流量費＋第二 Region 儲存費，計入成本模型（2.26 阻塞項）。
4. **RDS 支援細節**：RDS 是否支援整個 instance 的 Backup Plan（含 transaction logs）依 engine 而異【不確定：需以 AWS 官方支援矩陣為準】；PostgreSQL/MySQL 假設可支援【推定】。
5. **xlarge explicit deny**：與本任務無直接關聯，但還原演練掛載 volume 的測試 EC2 只能用 large 級機型。

## 6. 預期實作步驟（每步 ≤4h）

1. （3h）Terraform module 設計文件化：vault/plan/selection/IAM 變數表（本文件即第一版）。
2. （3h）正式帳號帳號結構與帳號 ID、第二 Region 定案（依賴 plan 負責人）。
3. （4h）主帳號 vault＋plan＋selection apply（單帳號部分，Lab 恢復後可先驗）。
4. （3h）跨帳號 trust＋備份帳號 vault apply。
5. （4h）EBS 快照跨區複製驗證＋還原演練（掛測試 EC2 驗資料）。
6. （3h）RDS 備份驗證＋還原演練（還原成新 instance 驗一致性）。

## 7. 驗收方式

1. 主帳號 RDS 與 EBS 資源出現在 Backup Plan 的備份點清單。
2. 備份帳號 vault 可見來自主帳號的復原點（cross-account copy 成功）。
3. 第二 Region vault 可見同款復原點（cross-region copy 成功）。
4. 還原演練：EBS 快照於第二 Region 還原成 volume → 掛測試執行個體 → `sha256sum` 或檔案比對一致。
5. 還原演練：RDS 備份還原成新 instance → 應用層查詢資料一致。
6. 演練記錄寫入 runbook（`docs/runbooks/`）並回填本文件「實測結果」節。

## 8. 更新（2026-12-16 晚，WORKPKG-OC 對照回填：WORKPKG-LC 單帳號實作＋實測）

LC 已將本任務從「純設計評估」升級為「部分實作＋實測」（Lab session 恢復後，帳號 175827184138、us-west-2；沿用預建 LabRole、未新建 IAM 資源、未寫入金鑰）：

- **已實作**：Backup vault×2（主 `hwyuan-lab-vault` us-west-2＋DR `hwyuan-lab-vault-dr` us-east-1）；Backup plan `hwyuan-lab-plan`（daily cron 03:00 UTC、保留 30 天、cross-Region CopyActions→DR vault）；selection×2（RDS `hwyuan-lab-rds`：hwyuan-portal-db postgres 18.3 Multi-AZ 20GB；EBS `hwyuan-lab-ebs`：8 個 gp3 volume）。
- **已達成（§7-1／3／4）**：9／9 backup jobs COMPLETED（RDS×1＋EBS×8）；跨 Region copy 成功（`snap-0457cd3f0c736a5bf`→`snap-074c4718a290f8477`，2,147,483,648 bytes）；EBS 還原演練成功（us-east-1 `vol-0d8f8de7a93f9be3e`、us-west-2 `vol-0e82994bde6f489f6`，皆驗證後刪除）。
- **未達成（§7-2／5）**：跨帳號 copy——Lab 單帳號結構性不可能（DoD 要求「備份帳號」，需 owner 第二帳號）；RDS 還原 3 次失敗依「失敗 3 次停手」暫停（`Unrecognized field: storageencrypted`／`vpcsecuritygroups`／Multi-AZ 實例不允許指定 AZ；修正方向：剔除 `AvailabilityZone`、`MultiAZ` 改 `"true"`）。
- **其他**：us-west-1 `backup:CreateBackupVault` AccessDenied（第二 Region 改用 us-east-1）；持續性排程（Lab 憑證到期後新備份會失敗）、Terraform 化、runbook 回填皆未做。任務 2.1b 维持「部分」（矩陣 v11、NV 判定）。
