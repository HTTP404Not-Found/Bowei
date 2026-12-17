# WORKPKG-IH — BL-057 延伸（matrix 0.17）：RDS Multi-AZ 實測（modify-db-instance）

> 執行：2026-12-16 16:44–16:56 CST（Asia/Taipei）
> 範圍：任務 0.17 延伸——對既有 `hwyuan-portal-db`（db.t3.micro，postgres 18.3）試 `aws rds modify-db-instance --multi-az`，驗證 Learner Lab 是否允許 Multi-AZ，並等待回到 `available`。
> 限制遵守：**只新增本檔與 `lab/rds-multiaz-poll.log`**；未刪除或搬移任何檔案；未寫入任何金鑰／密碼。
> 環境：`AWS_PROFILE=hwyuan`（STS role `voclabs`，帳號 175827184138）、Region us-west-2、aws-cli 1.46.1。

---

## 一、結論

| 項目 | 結果 |
|---|---|
| Learner Lab 是否允許 Multi-AZ | ✅ **允許**。`modify-db-instance --multi-az --apply-immediately` 未被政策拒絕（無 explicit deny），請求直接被接受 |
| 轉換結果 | ✅ **成功**。status：`modifying`（16:45–16:53）→ `configuring-enhanced-monitoring` → **`available`**（16:55:06 CST），`PendingModifiedValues` 已清空 |
| Multi-AZ 狀態 | `MultiAZ=true`；Primary AZ `us-west-2d`、**Secondary AZ `us-west-2c`**（同步複本，AWS 全自動 failover） |
| 其他屬性 | 端點不變（`hwyuan-portal-db.ceq66laflodq.us-west-2.rds.amazonaws.com:5432`）、db.t3.micro、20GB gp2、PubliclyAccessible=false、BackupRetention=1、AutoMinorVersionUpgrade=true 全部維持 |
| 轉換耗時 | 約 **8 分 41 秒**（RDS event：`Applying modification...` 08:45:15Z → `Finished applying...` 08:53:56Z UTC） |
| 對既有應用的影響 | Multi-AZ 轉換為同步複本重建，**端點與連線方式不變**；WORKPKG-GO 已驗證之 alembic migration 結果不受影響（同一 storage） |

**總判定：0.17 的 Multi-AZ 子任務在 Lab 帳號實測通過**——db.t3.micro + postgres 18.3 + gp2 20GB 的組合允許轉 Multi-AZ，無需升級 instance class。matrix 0.17 可標記 Multi-AZ 實測完成。

---

## 二、證據

### 2.1 轉換前狀態（16:44 CST）

```
$ aws rds describe-db-instances --db-instance-identifier hwyuan-portal-db \
    --query 'DBInstances[0].{Status:DBInstanceStatus,Class:DBInstanceClass,MultiAZ:MultiAZ,...}'
{"Status":"available","Class":"db.t3.micro","MultiAZ":false,"Engine":"postgres 18.3",
 "Endpoint":"hwyuan-portal-db.ceq66laflodq.us-west-2.rds.amazonaws.com","AZs":"us-west-2d"}
```

### 2.2 modify 請求（16:45 CST）

```
$ aws rds modify-db-instance --db-instance-identifier hwyuan-portal-db \
    --multi-az --apply-immediately \
    --query 'DBInstance.{Status:DBInstanceStatus,MultiAZ:MultiAZ}' --output json
{"Status":"available","MultiAZ":false}   # 請求被接受；MultiAZ 旗標在轉換完成後才翻轉
```

注意點（CLI 陷阱）：本機 aws-cli **1.x** 的 `modify-db-instance` 中 `--multi-az` 是布林旗標，寫法為 `--multi-az`（非 `--multi-az true`；後者會報 `Unknown options: true`）。2.x CLI 才接受顯式 `true/false` 值。

### 2.3 輪詢記錄（lab/rds-multiaz-poll.log，節選）

```
16:46:38 status=modifying multiaz=False
...
16:54:02 status=configuring-enhanced-monitoring multiaz=True
16:55:06 status=available multiaz=True
DONE
```

### 2.4 轉換後權威狀態（16:56 CST）

```
$ aws rds describe-db-instances --db-instance-identifier hwyuan-portal-db --query '...'
{"Status":"available","MultiAZ":true,"Class":"db.t3.micro","Engine":"18.3",
 "AZ":"us-west-2d","SecondaryAZ":"us-west-2c",
 "Endpoint":"hwyuan-portal-db.ceq66laflodq.us-west-2.rds.amazonaws.com","Port":5432,
 "Public":false,"Storage":20,"StorageType":"gp2","BackupRetention":1,
 "AutoMinor":true,"PendingModified":{}}
```

### 2.5 RDS events（AWS 側時間戳，UTC）

```
2026-12-16T08:45:15Z  Applying modification to convert to a Multi-AZ DB Instance
2026-12-16T08:53:56Z  Finished applying modification to convert to a Multi-AZ DB Instance
```

---

## 三、未解決事項 / 後續建議

1. **成本**：Multi-AZ 使 db.t3.micro 的 RDS 小時費翻倍（約 $0.034/hr + 儲存 ×2，list price 層級），並在 Lab session 期間持續計費。若後續任務不需要高可用，可回 `--no-multi-az`（同樣實測路徑，反向轉換約同耗時）；本包未做（範圍僅測啟用）。
2. **未做 failover 演練**：真實 reboot-with-failover（`aws rds reboot-db-instance --force-failover`）未執行——會主動切換 primary/standby，對使用中的服務有短暫中斷風險，超出本包授權範圍。如需驗證 failover 行為，建議另開工作包並在離峰時段執行。
3. **DeletionProtection=false**：維持原狀（Lab 慣例可刪除）；若 0.17 要定為常駐資源，建議後續開啟。
4. `describe-orderable-db-instance-options` 在 Lab 帳號仍會逾時（與 RDS-STATE.md 記載一致），本次未再嘗試；Multi-AZ 可用性已由實際 modify 成功證明。

---

## 四、變更清單（本包實際動作）

| 動作 | 對象 | 結果 |
|---|---|---|
| `rds modify-db-instance --multi-az --apply-immediately` | hwyuan-portal-db | ✅ Multi-AZ 啟用（secondary: us-west-2c） |
| 新增 `lab/rds-multiaz-poll.log` | — | 輪詢記錄 |
| 新增 `docs/WORKPKG-IH.md` | — | 本檔案 |
| 其他資源 | — | 未觸碰 |