# modules/rds — 0.17 RDS PostgreSQL（含 Multi-AZ 設計段）

> 本模組為正式環境參考實作；Learner Lab 根模組以 `multi_az = false` 呼叫省成本。

## 資源

| 資源 | 內容 |
|---|---|
| `aws_db_subnet_group.this` | private subnet group（DB 只能放私有子網） |
| `aws_db_instance.this` | PostgreSQL（engine_version 可參數化，Lab 現況 18.3） |

## DoD 對照（tasks.md 0.17）

| DoD 要求 | 本模組實作 | 狀態 |
|---|---|---|
| Multi-AZ | `var.multi_az`（預設 false＝Lab；正式環境設 true） | ✅（參數化） |
| 私有子網 | `db_subnet_group_name` 指向 private subnet group；`publicly_accessible = false` | ✅ |
| 自動備份 | `backup_retention_period`（預設 1＝Lab；正式環境建議 ≥7） | ✅（參數化） |
| 密碼存 Secrets Manager | `manage_master_user_password = true`（預設）；`master_password` 僅為相容留底的 sensitive 變數 | ✅ |
| 儲存加密 | `storage_encrypted = true` | ✅ |

## Multi-AZ 設計（0.17 正式環境參數化建議）

- `multi_az = true`：RDS 在第二個 AZ 維護同步 standby，失效時自动 failover（DNS endpoint 不變，
  应用层无需改連線字串）；代價是實例費用約双倍＋failover 時 60–120 秒連線中斷。
- 建議正式環境參數組合：`multi_az = true`、`backup_retention_period = 7`（或依 RPO 加長）、
  `instance_class = db.t4g.medium` 以上、`storage_type = "gp3"`（本模組 validation 已允许 gp3）、
  `allocated_storage` 依實際容量（`max_allocated_storage` 自動为两倍，autoscaling 上限）。
- `storage_type` 已參數化（gp2/gp3，validation 限制）；`instance_class`、`engine_version`、
  `db_subnet_group_name` 皆可带入，Lab 與正式環境共用同一模組、以 tfvars 區分。
- 連線安全：`vpc_security_group_ids` 只放应用层（portal/traefik-admin）SG，不可放寬到 0.0.0.0/0。

## 未實作（本包範圍外）

- maintenance_window／backup_window／deletion_protection／final_snapshot_identifier：
  目前 hardcode（`skip_final_snapshot = true`、`deletion_protection = false` 為 Lab 假設），
  正式環境上線前应以變數參數化（見 `modules/rds/main.tf` 行 114–116 註解）。【不確定】是否需要
  Performance Insights／CloudWatch alarm，屬 0.19b 監控範圍。