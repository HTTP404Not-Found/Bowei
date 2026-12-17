# hwyuan Cloud 日誌與稽核保留政策（草案）

> **【草稿】** 版本 v0.1-draft｜2026-12-16｜狀態：草稿；保留期限皆為【推定】，且 **`[待確認 法規需求]`**（臺灣個資法、商業會計、稅務等實際要求**不確定**，需法務確認）。
> 依據：`tasks.md` 2.23 DoD（Loki、Flow Logs、CloudTrail、audit_logs 的保留期與刪除規則定案並設定 `[待確認 法規需求]`）；architecture.md H（備份）、I（濫用偵測）、資料流 E（帳務）。

## 1. 適用範圍

本政策規範平台所產生之營運日誌、稽核紀錄與備份資料之保存期限、刪除方式與例外（證據保全）。

## 2. 保留期一覽

| 資料類別 | 存放位置 | 保留期（【推定】） | 刪除方式 | 法規確認 |
|---|---|---|---|---|
| 租戶應用日誌 | Loki（S3 後端） | 30 天 | Loki retention + compactor | `[待確認 法規需求]` |
| 平台元件日誌 | Loki | 30 天 | 同上 | `[待確認 法規需求]` |
| VPC Flow Logs | S3（`<flow-logs-bucket>`，待確認 bucket 名） | 90 天 | S3 lifecycle expiration | `[待確認 法規需求]` |
| DNS 查詢日誌（Resolver／Firewall） | CloudWatch Logs／S3（待確認） | 90 天 | Log group retention／S3 lifecycle | `[待確認 法規需求]` |
| CloudTrail 管理事件 | CloudWatch Logs＋S3 | 90 天（CW）／365 天（S3） | Log group retention＋S3 lifecycle | `[待確認 法規需求]` |
| 平台操作稽核 audit_logs | RDS PostgreSQL | 365 天 | 定期 purge job／partition drop | `[待確認 法規需求]` |
| 計量／帳務紀錄 | RDS PostgreSQL | **不確定**（建議至少 3 年，待法務／會計確認） | 不自動刪除（待定案） | `[待確認 法規需求]` |
| etcd 快照 | S3（etcd-s3） | 24 份（架構既定：每小時 1 份 ≈ 24 小時） | S3 lifecycle／etcd-s3 自動輪替 | 架構既定 |
| EBS 資料卷快照 | EBS Snapshot（DLM） | 7 天【推定】 | DLM policy | `[待確認]` |
| RDS 自動備份 | AWS RDS | 7 天【推定】 | RDS backup retention | `[待確認]` |
| ECR 未拉取映像 repo | ECR（PTC／mirror／tenants） | 30 天未拉取即刪【architecture 標待確認天數】 | ECR lifecycle policy | `[待確認 天數]` |
| 租戶自助備份（Phase 2） | S3（`tenants/<租戶>/`） | 待定 | 待定 | 待定 |
| 濫用調查證據 | 依案件 | 調查終結＋法律程序終結 | 個案刪除並記錄 | 第 6 節 |

> 註：保留期為建議值，非現行設定；所有期限皆須在法務確認 `[待確認 法規需求]` 後才可對外承諾。

## 3. 刪除規則與設定方式

### 3.1 Loki（日誌）
- 以 `retention_period` 設定租戶與平台日誌之有效期限（示意，實際 config 路徑待確認）：
  ```yaml
  # loki config（片段，[待實測]）
  limits_config:
    retention_period: 720h   # 30 天
  compactor:
    retention_enabled: true
    delete_request_store: s3
  ```
- 刪除由 compactor 週期執行；需監看 compactor 指標確認刪除成功。
- 平台日誌與租戶日誌以不同 tenant／標籤分開，保留期可各自調整。

### 3.2 VPC Flow Logs（S3 lifecycle）
- Bucket 之 lifecycle 規則示意（實際 bucket 名待確認）：
  ```bash
  aws s3api put-bucket-lifecycle-configuration --bucket <flow-logs-bucket> --lifecycle-configuration '{
    "Rules":[{"ID":"flowlogs-90d","Status":"Enabled","Filter":{"Prefix":"AWSLogs/"},
    "Expiration":{"Days":90}}]}'
  ```
- 若改用 CloudWatch Logs，設定：
  ```bash
  aws logs put-retention-policy --log-group-name <log-group> --retention-in-days 90
  ```

### 3.3 CloudTrail
- CloudTrail 須開 S3（含 log file validation）與 CloudWatch Logs；兩邊各自設保留：
  ```bash
  aws logs put-retention-policy --log-group-name <cloudtrail-log-group> --retention-in-days 90
  ```
- S3 lifecycle 對 CloudTrail 前綴設 365 天 expiration（待確認是否需 versioning）。

### 3.4 audit_logs（RDS）
> **WORKPKG-OD 更新（2026-12-16）**：schema 已確認（`AuditLog`：`audit_logs` 表，`created_at` 索引已補，migration `f5e6d7c8b9a0`）；purge 已實作（WORKPKG-IN API＋WORKPKG-MN 排程器：CLI／背景執行緒／CronJob，dry-run 預設、legal hold 409），詳見 §6。下列示意保留為設計記錄。

- 以 `created_at` 欄位定期清除（批次刪除避免鎖表）：
  ```sql
  -- 示意；實際欄位以 DB schema 為準（已確認：created_at，含索引）
  DELETE FROM audit_logs WHERE created_at < now() - interval '365 days';
  ```
- 已以排程 job 執行並記錄刪除筆數（`purge_runs` 表）；Loki／S3／CloudWatch 類別仍由 infra 端執行（見 §6、§7）。

### 3.5 備份與快照
- etcd 快照：`etcd-s3` 保留 24 份（架構既定）。
- EBS 快照：Data Lifecycle Manager 設 7 天（待確認）。
- RDS：`BackupRetentionPeriod` 7 天（待確認）。
- ECR：repository creation template 套 lifecycle（30 天未拉取刪除，[待確認天數]）。

### 3.6 稽核日誌保留查詢 API 設計（2.23）

目的：讓營運者與租戶（僅限自身範圍）能以 API 查詢稽核日誌之保留狀態、執行刪除規則與 legal hold 檢查，作為 purge job 與合規稽核之控制面。與既有 `admin.py` 之 `GET /v1/admin/audit-logs`（列表查詢）互補；本節為**保留期管理**之設計，實作狀態見第 6 節。

#### 3.6.1 端點

| 端點 | 方法 | 權限 | 用途 |
|---|---|---|---|
| `/v1/admin/retention` | GET | 營運者 | 回傳目前保留政策（各類別之保留期、刪除方式、最後 purge 時間與刪除筆數） |
| `/v1/admin/retention/policies` | POST／PATCH | 營運者 | 建立／修改保留政策（類別、保留期、生效日）；每次修改寫入 audit_logs |
| `/v1/admin/retention/purge` | POST | 營運者 | 手動觸發一次性 purge（dry-run 參數：`?dry_run=true` 只回傳將刪除之筆數與範圍，不實際刪除） |
| `/v1/admin/audit-logs/export` | GET | 營運者 | 依條件（時間範圍、租戶、action）匯出稽核日誌（JSON／CSV），供法律程序與外部稽核 |
| `/v1/tenants/me/audit-logs` | GET | 租戶本人 | 租戶查詢自身範圍之稽核紀錄（account-deletion 匯出內容之一；不含平台內部條目） |
| `/v1/admin/legal-holds` | GET／POST／DELETE | 營運者 | legal hold 之查詢、設定（案號、範圍、起始日）與解除；解除後下次 purge 才刪除 |

#### 3.6.2 資料模型（建議新增，對齊 `models.py` 風格）

```python
class RetentionPolicy(Base):
    __tablename__ = "retention_policies"
    id            str (PK)
    category      str      # loki_tenant | loki_platform | flow_logs | dns_logs |
                           # cloudtrail | audit_logs | billing | ebs_snapshot |
                           # rds_backup | ecr_repo | tenant_backup
    retention_days int | None   # None＝不自動刪除（如帳務待定案）
    delete_method str           # compactor | lifecycle | log_retention | purge_job | manual
    legal_hold    bool = False  # 暫停自動刪除（第 5 節）
    hold_case     str | None    # 案號
    updated_by    str           # operator sub
    updated_at    datetime

class PurgeRun(Base):
    __tablename__ = "purge_runs"
    id             str (PK)
    category       str
    dry_run        bool
    started_at     datetime
    finished_at    datetime | None
    deleted_rows   int | None
    detail         JSON   # 刪除明細摘要（bucket/log group/SQL 條件）
```

- 既有 `audit_logs` 表之 `created_at` 已為 purge 依據；建議補 `created_at` 索引以加速批次刪除（schema 現況：`tenant_id` 有索引、`created_at` 無）。
- 所有 purge 與政策修改寫入 `audit_logs`（actor="system"）。

#### 3.6.3 量測與監控

| 指標 | 來源 | 告警門檻（【推定】） |
|---|---|---|
| 每类别最舊未刪日誌 age | purge job 結束時計算 | 超過保留期 1.5 倍（代表 purge 失效） |
| purge 刪除筆數／失敗數 | `purge_runs` 表 | 失敗 > 0 → SNS `platform-alerts` |
| legal hold 生效中案件數 | `retention_policies.legal_hold` | 超過 90 天未解除 → 提醒覆核 |
| CloudTrail S3 物件數 vs lifecycle 規則 | AWS 抽查（每季，第 4 節） | 規則不存在或天數不符 |
| Loki compactor 刪除延遲 | compactor 指標 | retention 過期資料仍被查詢到 |

#### 3.6.4 驗證指令（purge 後）

```bash
# audit_logs 最舊筆齡應 < 保留期
psql -c "SELECT min(created_at), count(*) FROM audit_logs;"
# dry-run 應列出與實際一致之筆數
curl -X POST '/v1/admin/retention/purge?dry_run=true' -H 'Authorization: Bearer <token>'
```

## 4. 驗證與檢查

```bash
aws s3api get-bucket-lifecycle-configuration --bucket <flow-logs-bucket>
aws logs describe-log-groups --query 'logGroups[?retentionInDays==`90`].[logGroupName]'
kubectl -n loki get configmap loki -o yaml   # 確認 retention_period [待確認 config 名稱]
aws ecr get-lifecycle-policy --repository-name <repo>
```

- 每季抽查一次保留規則是否生效（推定）；稽核刪除例外（第 6 節）是否仍被正確保留。

## 5. 法律保全（Legal Hold）

1. 收到檢舉、訴訟、主管機關調查時，營運者得對相關租戶／應用標記 legal hold，暫停自動刪除。
2. hold 須記錄案號、範圍、起始與解除時間，僅營運者得設定與解除。
3. 解除後，超過保留期之資料於下次清理週期刪除。

## 6. 實作現況（對照 backend，唯讀盤點）

> 盤點日期 2026-12-16（工作包 IN 收尾更新；purge 排程器部分依 WORKPKG-MN 更新，WORKPKG-MZ 對齊，呼應 WORKPKG-MN §5.3 移交）；來源：`hwyuan-portal/backend/app/`（`models.py`、`routers/admin.py`、`routers/account.py`、`routers/retention.py`、`services/retention.py`）與 `tests/test_retention.py`。

| 文件設計 | 實作現況 | 差距 |
|---|---|---|
| audit_logs 存放 RDS PostgreSQL | ✅ `models.py` 之 `AuditLog`（`audit_logs` 表：tenant_id、actor、action、target、detail JSON、created_at） | ~~created_at 無索引~~ → ✅ 已補 `created_at` 索引（purge 批次刪除依據；migration `f5e6d7c8b9a0`） |
| 稽核日誌查詢 | ✅ `GET /v1/admin/audit-logs`（admin.py，倒序、limit） | ✅ 另有匯出端點 `GET /v1/admin/audit-logs/export`（json／csv，依 tenant_id／action／since／until 過濾） |
| 保留期 purge（§3.4） | ✅ `services/retention.py`＋`routers/retention.py`：`GET /v1/admin/retention`、`POST／PATCH /v1/admin/retention/policies`、`POST /v1/admin/retention/purge`（預設 dry_run=true）；`retention_policies`／`purge_runs` 表已建（migration `f5e6d7c8b9a0`）；政策修改與 purge 均寫 audit_logs | purge 端點只實作 `audit_logs`（`delete_method=purge_job`）類別之 DB 刪除；Loki／S3／CloudWatch 類別由基礎設施端執行（見下列）。~~排程器未接~~ → ✅ 已實作（WORKPKG-MN，2026-12-16）：CLI `python -m app.retention_purge --once／--loop`、in-process 背景執行緒（opt-in `RETENTION_PURGE_ENABLED`）、CronJob manifest `hwyuan-gitops/platform/retention-purge/`；dry-run 預設、legal hold 回 409、單實例鎖；新增 26 測試（全量 550 passed） |
| Legal hold（§5） | ✅ `GET／POST／DELETE /v1/admin/legal-holds`＋`legal_holds` 表；租戶層級與平台層級 hold 皆可使 purge 回 409；政策層 `legal_hold` 欄位＋`hold_case` 可經 PATCH 設定 | ✅ 本輪落地；解除後下次清理週期刪除（§5.3）符合設計 |
| Loki／Flow Logs／CloudTrail 保留設定 | ❌ 集群與 AWS 側多數為 placeholder（bucket／log group 名未定）；後端僅管理其政策記錄（`retention_policies` 含 loki_tenant／loki_platform／flow_logs／dns_logs／cloudtrail 等類別） | 見 §7 待確認事項；IaC 端 lifecycle／compactor 設定未落地 |
| 租戶自查稽核紀錄 | ✅ `GET /v1/tenants/me/audit-logs`（account.py；僅回本租戶條目，上限 1000）；`GET /v1/export` 亦含 `audit_logs` 欄位 | ✅ 本輪落地（匯出用途見 account-deletion §3.1） |

## 7. 例外與待確認（法規需求）

- [ ] **臺灣法規需求未確認**：個資法保存義務、商業會計／稅務憑證保存年限、電信／日誌保存規定（若有）——**不確定**，需法務提供明確年限後回填上表。
- [ ] 帳務紀錄是否需保存 5 年或更久（不確定，不臆測）。
- [ ] CloudTrail S3 是否需 Object Lock（WORM）——待確認。
- [ ] 實際 bucket／log group／config 名稱與 IaC 是否已建立（多數尚在 placeholder）。
- [ ] 介紹網站與 console 的存取日誌是否納入（待確認）。
