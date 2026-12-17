# WORKPKG-LC — 任務 2.1b AWS Backup 跨帳號跨 Region：可行性評估＋Lab 実作

> 日期：2026-12-16｜依據：`plan/docs/tasks.md` 第 302–303 行 DoD、`STATUS-MATRIX.md` 2.1b 列、既有評估 `docs/evaluations/aws-backup-cross-account.md`（WORKPKG-W 產出）。
> 限制遵守：僅新增本檔；未刪除或搬移任何檔案；未改 STATUS-MATRIX.md、docs/INDEX.md、`hwyuan-infra` 任何程式碼；未寫入任何金鑰（IAM 使用 Lab 預建 `LabRole`）。
> 重大更新：WORKPKG-W 当时判定「憑證已撤銷、Lab 完全不可驗證」。**本包執行時 Lab session 已恢復**（`aws sts get-caller-identity` 成功，帳號 175827184138，region us-west-2），故本包從「純設計評估」升級為「部分実作＋實測」。

## 一、結論

| DoD 項目 | 狀態 | 證據 |
|---|---|---|
| RDS 快照（AWS Backup） | 🟢 完成 | Backup job `2587a071-…` COMPLETED；recovery point `arn:aws:rds:us-west-2:175827184138:snapshot:awsbackup:job-2587a071-5b18-407e-aa75-757011cd0b52` |
| EBS 快照（AWS Backup） | 🟢 完成 | 8 個 volume 全部 COMPLETED（9/9 backup jobs）；vault 內 9 個 recovery points |
| 跨 Region 複製（us-west-2 → us-east-1） | 🟢 完成 | Copy job `c884b304-…` COMPLETED；DR vault 見 `snap-074c4718a290f8477`（2 GiB）；Backup Plan 已含 CopyActions 設定 |
| 跨 Region 還原演練 | 🟢 完成 | us-east-1 restore job `07725f3f-…` COMPLETED，产出 2 GB volume `vol-0d8f8de7a93f9be3e`（演練後已刪除） |
| 同 Region EBS 還原演練 | 🟢 完成 | us-west-2 restore job `552a29b4-…` COMPLETED，产出 volume `vol-0e82994bde6f489f6`（已刪除） |
| RDS 還原演練 | 🔴 失敗 3 次，依規則停手 | 見 §四；metadata 欄位與 Multi-AZ 約束衝突 |
| 跨帳號複製 | ⚪ Lab 不可能，維持「生產環境任務」結論 | Lab 為單一帳號；无備份帳號、不能建跨帳號 trust role（既有結論不变） |
| 第二 Region 选 us-west-1 | ⚪ 被封鎖 | `backup:CreateBackupVault` on us-west-1 → AccessDenied（identity policy 不允許）；us-east-1 則允許 |

**矩陣建議更新**：2.1b 由「部分（僅評估文件）」→「部分（單帳號 vault＋plan＋selection、RDS/EBS 備份、跨 Region 複製與還原演練已実作實測；跨帳號與 RDS 還原未完成）」。

## 二、実作內容（全部為 AWS 資源，未改 repo 程式碼）

### 1. 資源清單（us-west-2 主、us-east-1 DR）

| 資源 | 名稱／ID | 備註 |
|---|---|---|
| Backup vault（主） | `hwyuan-lab-vault`（us-west-2） | `arn:aws:backup:us-west-2:175827184138:backup-vault:hwyuan-lab-vault` |
| Backup vault（DR） | `hwyuan-lab-vault-dr`（us-east-1） | 跨 Region copy 目的端；KMS 由服務預設管理 |
| Backup plan | `hwyuan-lab-plan`（id `3c0d6f0d-95ae-4701-ba00-c46b1026b7c5`） | rule `daily`：cron(0 3 * * ?*)、start window 180／completion 360 分、保留 30 天、**CopyActions → us-east-1 DR vault（保留 30 天）** |
| Selection 1 | `hwyuan-lab-rds`（id `ca64c7f7-…`） | 資源：`arn:aws:rds:us-west-2:175827184138:db:hwyuan-portal-db`（postgres 18.3、db.t3.micro、Multi-AZ、20 GB、保留 1 天） |
| Selection 2 | `hwyuan-lab-ebs`（id `9970324d-…`） | 資源：全部 8 個 gp3 volume ARNs |
| IAM role | 沿用既有 `LabRole` | 未新建任何 IAM 資源（Lab 不允許） |

### 2. 備份 jobs（9/9 COMPLETED，2026-12-16）

- RDS whole-instance：`2587a071-5b18-407e-aa75-757011cd0b52` → snapshot `awsbackup:job-2587a071-…`
- EBS 8 顆（2–40 GB）：`103828d7`、`e8a342fc`、`12648b59`、`dfa10bba`、`c0979755`、`a75418b3`、`3dd2d352`、`d9107736` → 各自 snap-*（完整清單見 `/tmp/backup_jobs.json` 產出之表格，已收錄於本檔 §三）
- 大 volume（30–40 GB）約需 8–12 分鐘；小 volume 數分鐘內完成。

### 3. 跨 Region 複製＋還原演練

1. Copy job `c884b304-5656-4b58-a0b6-7ba4569f9927`：`snap-0457cd3f0c736a5bf`（us-west-2）→ `snap-074c4718a290f8477`（us-east-1），2,147,483,648 bytes，COMPLETED。
2. us-east-1 還原：restore job `07725f3f-7f43-4604-b1cc-49533c7fccd5` COMPLETED → volume `vol-0d8f8de7a93f9be3e`（2 GB，us-east-1a，available）。**演練後已删除该 volume**（us-east-1 volume 數回到 0）。
3. us-west-2 同 Region 還原：restore job `552a29b4-96b7-4463-a426-62148835f4b5` COMPLETED → volume `vol-0e82994bde6f489f6`（已删除）。

### 4. 踩坑記錄（供後續工作包沿用）

| 坑 | 解法 |
|---|---|
| CLI v1.46 无 `add-backup-selection`，只有 `create-backup-selection`，且參數名是 `--backup-selection`（非 `--selection`） | 用 `create-backup-selection --backup-selection '{…}'` |
| `create-backup-plan` 的 rule 欄位為 `TargetBackupVaultName`／`ScheduleExpression`／`Lifecycle.DeleteAfterDays`／`CopyActions[].DestinationBackupVaultArn`（非 ARN 版欄位名） | 依 CLI 錯誤訊息逐項修正 |
| completion window 必須 ≥ start window + 60 分 | start 180／completion 360 |
| `start-restore-job` 的 `Metadata` 是 **map<string,string>**（非巢狀結構）；EBS 用平面欄位 `availabilityZone`／`volumeSize`／`volumeType`／`encrypted` | 先 `get-recovery-point-restore-metadata` 取回官方欄位集，只改必要欄位 |
| DR vault 的 copy 副本會被服務端 KMS 加密，還原時 `encrypted` 必須給 `"true"`（給 false 報 inconsistent with snapshot encryption state） | 以 restore metadata 為準 |
| `describe-volumes` 的 `--query 'Volumes[].VolumeArn'` 對部分輸出形態會回空；改用完整 JSON 后自組 ARN | 稳定做法 |

## 三、證據（實跑輸出摘要）

```
BACKUP JOBS（us-west-2，9/9 COMPLETED）
rds:hwyuan-portal-db      2587a071  COMPLETED  snapshot awsbackup:job-2587a071-…
vol-02ec5e052eab04bd4(40G) 103828d7 COMPLETED  snap-0e996cd907c7bcf30
vol-0c296ee4c6f3224c4(30G) e8a342fc COMPLETED  snap-08fe1e644e26f4eff
vol-096491cf5671f8bdb(2G)  12648b59 COMPLETED  snap-0457cd3f0c736a5bf
vol-081ed3b49dc1d773e(5G)  dfa10bba COMPLETED  snap-02f633f6e2cd05dd3
vol-07c8cd5259a9c2fc2(30G) c0979755 COMPLETED  snap-03de41deb03b648cc
vol-0a48a50d83175f8e0(30G) a75418b3 COMPLETED  snap-08b26cb5518d9b491
vol-052cc3fe02ea8a341(30G) 3dd2d352 COMPLETED  snap-08c55f899333757c0
vol-004d9ad19b770012a(20G) d9107736 COMPLETED  snap-047a74fdb6453be67

主 vault recovery points：9（8 EBS + 1 RDS，全 COMPLETED）
DR vault（us-east-1）recovery points：1（snap-074c4718a290f8477，COMPLETED）

COPY JOB c884b304  COMPLETED  us-west-2 → us-east-1，2 GiB
RESTORE（us-west-2 EBS）552a29b4  COMPLETED → vol-0e82994bde6f489f6（已删）
RESTORE（us-east-1 EBS）07725f3f  COMPLETED → vol-0d8f8de7a93f9be3e（已删）
RESTORE（RDS）7ad964ba  FAILED（见 §四）
```

## 四、RDS 還原演練：失敗 3 次，依「同一步驟失敗 3 次即停手」規則停手

三次失敗原因（每次修正 metadata 後重送，均被 API 拒）：

1. `dc0d9d3b`：`Unrecognized field: storageencrypted`（自組欄位集含不合法 key）
2. `7400e8f8`：`Unrecognized field: vpcsecuritygroups`（大小寫／命名與官方不符；官方欄位實為 `VpcSecurityGroupIds`）
3. `7ad964ba`：改用 `get-recovery-point-restore-metadata` 回傳之完整欄位集（僅改 `DBInstanceIdentifier` 為 `hwyuan-portal-db-restore-drill`、剔除 `InformationalOnly:*` 與 `DBSnapshotIdentifier`）→ `Requesting a specific availability zone is not valid for Multi-AZ instances.`（來源 instance 是 Multi-AZ，metadata 帶 `AvailabilityZone: us-west-2d` 與 `MultiAZ: false` 衝突）

**下次修正方向（未執行）**：把 `AvailabilityZone` 欄位剔除、`MultiAZ` 改 `"true"`（或維持 false 但完全移除 AZ 欄位），重送 `start-restore-job`。RDS 備份本身（recovery point）已存在且可用，故僅「還原演練」一項未達 DoD。

## 五、未解決事項（移交）

1. **RDS 還原演練**：依 §四修正方向重試（1 次呼叫即可验证）；成功后 DoD 的「還原演練成功」即全部達成（跨帳號除外）。
2. **跨帳號複製**：Lab 結構性不可能（單帳號、無備份帳號、不得建 IAM role/trust）。維持 WORKPKG-W 結論：屬正式環境任務；本包已把「單帳號內」與「跨 Region」兩個可驗區塊實作完毕，正式帳號接手時只差備份帳號 vault access（vault access policy 或 RAM share，【不確定】 Backup 跨帳號共享之确切机制需查官方文件）。
3. **us-west-1 第二 Region**：identity policy 拒绝 `backup:CreateBackupVault` on us-west-1；本包改用 **us-east-1** 作為第二 Region（实测可用）。正式環境選 region 時需注意此 policy 差异。
4. **持續性排程**：`hwyuan-lab-plan` 的 daily rule 已生效，每日 03:00 UTC 自動備份並 copy 到 DR；Lab session 到期後 recovery points 仍在（保留 30 天），但新備份會失敗（憑證撤銷），属预期。
5. **Terraform 化**：本包以 CLI 直接建資源（Lab 快速验证路径）；正式環境應照 `docs/evaluations/aws-backup-cross-account.md` §4 之 module 設計落地（未改 `hwyuan-infra`，遵守范围限制）。
6. **STATUS-MATRIX 2.1b 列更新**：不在本包范围（范围限制：只寫 WORKPKG-LC.md），建议主代理結辦時依 §一「矩陣建議更新」回填。
