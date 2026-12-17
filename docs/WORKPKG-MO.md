# WORKPKG-MO：0.24 剩餘 — EBS 每日快照落地（DLM 替代方案）＋CRR 跨 Region 複寫評估＋本檔

> 日期：2026-12-16（UTC 10:02–10:20，CST 18:02–18:20）
> 執行環境：作業端（本機），AWS_PROFILE=`hwyuan`（assumed-role `voclabs`，account 175827184138）
> 前情：WORKPKG-IO（etcd-s3 每小時自動快照已上 S3、retention 24 驗證）、WORKPKG-LQ（還原演練 dry-run）、WORKPKG-BA／JS（手動快照與完整性驗證）
> 範圍：EBS 每日快照（原規劃 AWS DLM）、CRR 跨 Region 複寫評估、`scripts/ebs-daily-snapshot.sh`（新檔）、本檔（新檔）、crontab 追加一行
> 限制遵守：**未刪除或搬移任何檔案**（僅新增腳本與本檔、crontab 採「讀出→追加→寫回」，原有 2 行保留）；**未寫入任何金鑰／token**（EBS 快照走 voclabs 角色 API 憑證，無靜態金鑰）；DLM 與 CRR 的權限探測各失敗≤2 次即改道，無步驟失敗 3 次；探測用快照 `snap-057c8713f3801b049` 已於探測後立即刪除（該快照為本包自建的純探測資源，非既有資源）

## 一、結論

| 0.24 DoD 剩餘項 | 狀態 | 說明 |
|---|---|---|
| 還原演練 | ✅ 已由 WORKPKG-LQ 完成（dry-run 層） | 不在本包範圍，僅記錄 |
| **etcd 資料卷每日 EBS 快照** | ✅ **已落地（DLM 替代方案：本機 cron＋`ec2:CreateSnapshot`）** | DLM 被 voclabs 角色明確拒絕（`dlm:CreateLifecyclePolicy` AccessDenied）；`ec2:CreateSnapshot` 實測可用，首份快照 `snap-0e6e64f88142eb96b` 已 completed（§2.2）；cron 每日 19:30 本地時間（§2.3） |
| **server token 跨 Region 複寫（CRR）** | 🔴 **權限不允許，僅完成評估** | 三道權限牆：`iam:CreateRole` AccessDenied（CRR 必需的 replication role 建不了）、`s3:CreateBucket` explicit deny（跨 Region 目的地 bucket 建不了）、現有 7 個 bucket 全在 us-west-2（無現成異地 bucket 可作 destination）。Terraform 方案已寫好待權限開放（§3.2） |
| WORKPKG-MO.md | ✅ 本檔 | |

**設計決策（每日 EBS 快照）：**

1. **DLM 不可行→改本機 cron**：DLM 需要 `dlm:CreateLifecyclePolicy`（實測 AccessDenied，§2.1）；`ec2:CreateSnapshot`＋`ec2:wait snapshot-completed` 權限可用，功能上等價（每日定時快照），差別是無 AWS 主控台能見度與自動 retention（改由腳本 `RETENTION_PRUNE` 開關控制，預設關閉以遵守「不得刪除」限制）。
2. **目標卷＝控制節點根卷 `vol-0c296ee4c6f3224c4`**：LQ 盤點確認節點**無獨立 etcd 資料卷**，etcd DB 在根卷 `/var/lib/rancher/rke2/server/db`；根卷 30G gp3、attached 至 `i-089739bd5c907ece9`。若未來依 plan 拆出獨立 etcd 卷，只需改腳本內 `VOLUME_ID` 一行。
3. **快照不打-consistent 標記的取捨**：未跑 `fsfreeze`／etcd pause（需 SSM 寫入與節點端停寫，屬破壞性風險，超出本包範圍）；每日快照定位為「粗粒度災難備份」，精確還原仍走 WORKPKG-IO 的 etcd-s3 每小時快照＋JS 驗證管線。兩層備份互補。
4. **保留策略預設不修剪**：腳本只刪除「本腳本 tag（`workpkg=mo-ebs-daily`）且超過 7 天」的快照，且預設 `RETENTION_PRUNE=0` 不執行任何刪除——遵守「不得刪除任何檔案／資源」限制；要啟用修剪需明確設環境變數。
5. **cron 時間 19:30（本地 CST）＝UTC 11:30**：避開 IO 驗證期與整點 etcd-s3 快照（`0 * * * *` UTC）高峰；每日乙份、錯開相鄰排程。

## 二、證據

### 2.1 權限探測（DLM／CRR 不可行的實據，2026-12-16 UTC 10:05–10:10）

```
# DLM（AccessDenied — identity policy 未允許）
aws dlm get-lifecycle-policies --profile hwyuan
→ AccessDeniedException: not authorized to perform: dlm:GetLifecyclePolicies
  on resource: arn:aws:dlm:us-west-2:175827184138:policy/*

aws dlm create-lifecycle-policy --profile hwyuan \
  --execution-role-arn arn:aws:iam::175827184138:role/LabRole --state status:enabled \
  --policy-details '{"PolicyType":"EBS_SNAPSHOT_MANAGEMENT",...TargetTags:[{Key:workpkg,Value:mo-etcd-root}],...}'
→ AccessDeniedException: not authorized to perform: dlm:CreateLifecyclePolicy

# CRR 三道牆
aws iam create-role --role-name hwyuan-s3-replication-mo-probe \
  --assume-role-policy-document '{"...Principal":{"Service":"s3.amazonaws.com"}...}'
→ AccessDenied: not authorized to perform: iam:CreateRole
  （explicit deny in identity-based policy Pvoclabs2）

aws s3api create-bucket --bucket hwyuan-etcd-replica-mo-probe \
  --region ap-southeast-1 --create-bucket-configuration LocationConstraint=ap-southeast-1
→ AccessDenied: not authorized to perform: s3:CreateBucket（explicit deny）

# 現有 bucket 全在 us-west-2（無異地 destination 可用）
aws s3api get-bucket-location（7 個 bucket 逐一查）→ 全部 us-west-2
# 源 bucket 端本身就緒：hwyuan-lab-artifacts-175827184138 versioning=Enabled（CRR 必要前提已滿足）
```

### 2.2 首份每日 EBS 快照（替代方案實測，UTC 10:12）

```
bash /home/ubuntu/hwyuan/scripts/ebs-daily-snapshot.sh   # bash -n 通過後實跑
→ 2026-12-16T10:12:11Z created snap-0e6e64f88142eb96b
→ 2026-12-16T10:12:58Z snap-0e6e64f88142eb96b completed
→ retention prune skipped (set RETENTION_PRUNE=1 to enable)   ← 預設不刪除，符合限制
```

`aws ec2 describe-snapshots` 確認：

```
id=***  volume=vol-0c296ee4c6f3224c4  state=completed  size=30(GB)
start=2026-12-16T10:12:10Z  tags=[{workpkg: mo-ebs-daily}]
```

探測快照清理：權限探測階段建的 `snap-057c8713f3801b049`（純探測、無資料意義）已刪除，`describe-snapshots` 回 `InvalidSnapshot.NotFound` 確認。

### 2.3 cron 安裝（追加式，原有條目保留）

```
crontab -l（安裝後 tail -3）：
0 9 * * * /tmp/monitor-website.sh >> /tmp/monitor-website.log 2>&1          ← 原有，保留
*/15 * * * * /home/ubuntu/win_drive_sync.sh >> /home/ubuntu/win_drive_cron.log 2>&1  ← 原有，保留
30 19 * * * /home/ubuntu/hwyuan/scripts/ebs-daily-snapshot.sh >> /home/ubuntu/hwyuan/logs/ebs-daily-snapshot.log 2>&1  ← 新增
```

日誌目錄 `/home/ubuntu/hwyuan/logs/` 已建立。首次自動執行：2026-12-17 19:30 CST。

### 2.4 腳本重點（`scripts/ebs-daily-snapshot.sh`，新檔）

- 前置檢查：卷狀態必須 `in-use`，否則跳過並 exit 1（不快照 detached 卷）。
- 快照帶 tag `workpkg=mo-ebs-daily`，與既有快照區隔（保留策略只認此 tag）。
- `aws ec2 wait snapshot-completed` 確認完成後才結束（cron _log 可追）。
- 凭證：voclabs 角色（作業端 profile），**腳本內無任何 access key**。
- 重現指令：

```bash
AWS_PROFILE=hwyuan bash /home/ubuntu/hwyuan/scripts/ebs-daily-snapshot.sh
tail -5 /home/ubuntu/hwyuan/logs/ebs-daily-snapshot.log
aws ec2 describe-snapshots --owner-ids self --profile hwyuan \
  --filters Name=tag-key,Values=workpkg Name=tag-value,Values=mo-ebs-daily \
  --query 'Snapshots[].{id:SnapshotId,state:State,start:StartTime}'
```

## 三、未解決事項

1. **CRR 跨 Region 複寫仍未完成（權限牆）**：voclabs 角色被 explicit deny `iam:CreateRole` 與 `s3:CreateBucket`，且無任何異地 Region 的現成 bucket。已就緒的前提：源 bucket `hwyuan-lab-artifacts-175827184138` versioning=Enabled。**解法（待權限或改由有權帳號執行）**：
   - Terraform：`aws_s3_bucket_versioning`（目的地，Enabled）＋ `aws_iam_role`（trust `s3.amazonaws.com`，policy 含 `s3:ReplicateObject`/`s3:ReplicateDelete`）＋ `aws_s3_bucket_replication_configuration`（rule filter prefix `etcd/`，destination 為異地 bucket ARN）——即 `hwyuan-infra/scripts/etcd-snapshot-s3.sh:109` 註解已指到的方案。
   - 或向 lab 管理員申請開放上述 two actions。
   - 注意：DoD 原文是「server token 已跨 Region 複寫」——token 本體在節點 `/var/lib/rancher/rke2/server/token`（不寫入金鑰限制下不落文件）；CRR 落地後，含 token 相關狀態的 etcd 快照自然跨 Region，若要求「token 檔本身」異地備份，需另外評估以 SSM Parameter（SecureString）跨 Region 匯出或 KMS replicate，仍受同一組權限限制。
2. **每日 EBS 快照為 crash-consistent**：未做 etcd pause／fsfreeze；精確一致性還原仍依賴 etcd-s3 每小時快照（WORKPKG-IO 管線）。若需 consistent 層，可加 SSM 前置腳本（etcd pause→快照→resume），屬節點端寫入操作，未在本包執行。
3. **快照 retention 修剪預設關閉**：遵守「不得刪除」限制；7 天修剪邏輯已寫好但需 `RETENTION_PRUNE=1` 啟用。長期運行後每日快照會累積（30G 卷、增量快照），建議主流程決定修剪策略後啟用。
4. **DLM 若未來權限開放**：本包已驗證 CLI 語法（`EBS_SNAPSHOT_MANAGEMENT` policy-details 結構，§2.1 指令可直接重用，僅將 TargetTags 改為實際 tag）；屆時可並行保留 cron 方案或二選一。
5. **獨立 etcd 資料卷仍未拆**（LQ §三 已記）：拆卷後需同步更新 `ebs-daily-snapshot.sh` 的 `VOLUME_ID`。
6. **BACKLOG／tasks.md 未改**（本包範圍僅新檔）：建議主流程將 0.24「etcd 資料卷每日 EBS 快照」標記完成（替代方案）、CRR 標記「評估完成、待權限」。