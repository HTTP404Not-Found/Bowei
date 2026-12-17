# hwyuan Cloud 帳號刪除與資料匯出流程

> **【草稿】** 版本 v0.1-draft｜2026-12-16｜狀態：草稿，流程與 API 端點多為【推定】，待實作後回填。
> 依據：`tasks.md` 2.24 DoD（租戶可匯出應用設定與備份；刪除帳號時清除 namespace、ECR `tenants/<租戶>/`、Secrets Manager、專屬節點與 DNS 紀錄）；`decisions.md` 第 5 項（子網域回收天數，待確認）；architecture.md F／G／H。

## 1. 範圍

租戶自行匯出資料、申請刪除帳號，以及平台執行之清除範圍與驗證步驟。不涵蓋：欠費停用（見 `runbooks/tenant-suspension.md`）與濫用停權（見 `runbooks/abuse-handling.md`）。

## 2. 流程總覽（【推定】）

1. **申請匯出**：console「匯出資料」→ 產生下載包（有效期 7 天）。
2. **申請刪除**：console「刪除帳號」→ 二次確認（輸入帳號 email）→ 進入 **30 天冷靜期**。
3. 冷靜期內租戶可取消刪除（登入即提示）。
4. 冷靜期屆滿 → 平台執行清除（第 4 節）→ 完成通知（email）。
5. 清除不可回復；僅保留法令要求之帳務與稽核紀錄（去識別化，見 `retention-policy.md`）。

## 3. 資料匯出

### 3.1 匯出內容
| 項目 | 內容 | 備註 |
|---|---|---|
| 應用設定 | compose 檔（含 `x-hwyuan`）、方案、子網域、對外埠、副本數、環境變數**名稱**（不含密鑰值） | 由 DB／Git 讀取 |
| 備份 | Phase 2 自助備份（DB dump／volume 快照） | Phase 2 才提供；現階段【待實作】 |
| 用量與帳單 | 方案、時段用量、費用摘要 CSV | 不含付款工具資料 |
| 稽核紀錄 | 該租戶範圍之操作紀錄 | 不含平台內部機密 |
| 映像清單 | ECR `tenants/<租戶>/` 下映像 digest 清單 | 映像本身另以唯讀方式匯出【推定】 |

### 3.2 不匯出
- 密鑰值（Secrets Manager 內容、registry 憑證）：只匯出名稱與最後更新時間；租戶應自行保管原始憑證。
- 其他租戶資料、平台內部設定、金流商交易明細（由金流商提供）。

### 3.3 匯出方式
> **WORKPKG-OD 對齊（2026-12-16，pending-decisions B17）**：已實作者為 `GET /v1/export`（同步 JSON，含 tenant＋apps＋settings＋audit_logs；秘密只回 `secret_ref`），**以實作為準**（見 §7 實作盤點）。以下 job 制設計列為 Phase 2 演進選項【推定】。

- （Phase 2 選項）API：`POST /v1/export` → 回傳 job id；`GET /v1/export/<job>` 查狀態；完成後提供 S3 pre-signed URL（7 天有效）。
- 下載包結構（規劃產物、檔案尚未存在）：manifest.json、apps.json、compose/<app>/docker-compose.yml、usage.csv、audit.json（若 Phase 2：backups/）。
- 匯出檔保存 7 天後自動刪除【推定】。
- 限制：同時僅 1 個匯出 job；大型匯出（> 1 GiB）改非同步通知。

## 4. 刪除時清除範圍

| 項目 | 內容 | 工具／位置 | 狀態 |
|---|---|---|---|
| Kubernetes namespace | `tenant-<租戶>`：Deployment、StatefulSet、Service、PVC、Secret、ServiceAccount、NetworkPolicy | kubectl／app-reconciler | 待實作 |
| Argo CD Application | 該租戶所有 Application | Argo CD | 待實作 |
| ECR | `tenants/<租戶>/mirror/*`、`tenants/<租戶>/...`（含所有 digest） | ECR API | 待實作 |
| Secrets Manager | `tenants/<租戶>/*`（registry 憑證、應用機密） | Secrets Manager API | 待實作 |
| 專屬節點 | drain → terminate；刪 Security Group／instance profile 登錄 | node-broker | 見 `runbooks/` |
| DNS 紀錄 | `<app>-<租戶>.apps.hwyuan.uk`、`*.tcp.hwyuan.uk`（Route 53／external-dns） | Route 53 | 待實作 |
| 子網域保留 | 刪除後 30 天內不得被他人使用 | decisions.md 第 5 項（待確認） | 【推定】 |
| Cognito 使用者 | 刪除帳號 | Cognito | 待實作 |
| RDS 資料 | tenants／apps／deployments／用量明細；保留去識別化帳務摘要 | RDS | 待實作 |
| S3 | 匯出檔、備份、暫存 prefix | S3 lifecycle／API | 待實作 |
| 日誌 | 依 `retention-policy.md` 期限自然到期（不個別刪除） | Loki／S3 | 已定義 |

## 5. 執行步驟（營運者／系統，[待實測]）

1. **前檢**：確認冷靜期已滿、無 legal hold、無未結帳務（欠費需先結清或由營運者核准）。
2. **列出待刪資源**（dry-run，先存清單）：
   ```bash
   kubectl get ns -l platform.hwyuan.uk/tenant=<租戶>
   kubectl -n tenant-<租戶> get all,pvc,secret,sa
   aws ecr describe-repositories --query 'repositories[?starts_with(repositoryName, `tenants/<租戶>/`)].[repositoryName]'
   aws secretsmanager list-secrets --query 'SecretList[?starts_with(Name, `tenants/<租戶>/`)].[Name]'
   aws route53 list-resource-record-sets --hosted-zone-id <zone-id>
   ```
3. **刪除**（依序：應用 → namespace → ECR → Secrets → 專屬節點 → DNS → Cognito → DB → S3）。
   - 指令皆為示意，實際清單與順序依 reconciler 實作：
     ```bash
     kubectl delete ns tenant-<租戶>
     aws ecr delete-repository --repository-name tenants/<租戶>/<repo> --force
     aws secretsmanager delete-secret --secret-id tenants/<租戶>/<key> --force-delete-without-recovery
     ```
   - 刪除應為 idempotent（可重跑）；每次執行寫入 audit_logs。
4. **驗證**：重跑第 2 步查詢應為空；資料庫 tenant 狀態標記 `deleted`；寄送完成通知。
5. **失敗處理**：資源殘留時告警（SNS `platform-alerts`），由營運者人工清理並記錄。

## 6. 例外

1. **legal hold／調查中**：暫停刪除（見 `retention-policy.md` 第 5 節）。
2. **欠費**：未結清前僅停用，不進入刪除。
3. **部分刪除**（僅刪應用）不等於帳號刪除；帳號刪除一律走完整流程。

## 7. 實作現況（對照 backend，唯讀盤點）

> 盤點日期 2026-12-16；來源：`hwyuan-portal/backend/app/routers/account.py`（task 2.24 已落地之端點）與 `tests/test_account.py`。

| 文件設計 | 實作現況 | 差距 |
|---|---|---|
| 資料匯出 API | ⚠️ 已實作但形式不同：`GET /v1/export`（**同步 JSON**，回傳 tenant＋apps＋settings＋audit_logs），非 §3.3 原設計之 `POST /v1/export` job 制＋pre-signed URL（§3.3 已由 WORKPKG-OD 對齊：以實作為準，job 制列 Phase 2 選項） | 無下載包結構、無 7 天保存機制（pending-decisions B17 收斂中） |
| 匯出內容 | ✅ apps（含 image、run_options、replicas、資源、subdomain）與 settings（quota、ecr_prefix）；秘密只回 `secret_ref`，**不含明文**（與文件 §3.2 一致）；✅ 已含租戶自身稽核紀錄（`audit_logs` 欄位，等同 §3.1 `audit.json` 內容；另有 `GET /v1/tenants/me/audit-logs` 獨立端點） | 無 compose 檔原文、無用量／帳單 CSV、無映像清單 |
| 帳號刪除 API | ✅ `DELETE /v1/tenants/me`：盤點 namespace、ECR prefix、secrets、DNS、Cognito、database 六類清理 task 並寫 audit log（`account.delete_requested`）；**不真刪**（`deleted` 永遠 False） | 文件 §2 之 30 天冷靜期、取消刪除、執行清除 worker 均未實作；目前為 dry-run 盤點 |
| ECR 前綴 | ⚠️ 實作以 `tenant.namespace` 為 ECR prefix；文件假設 `tenants/<租戶>/` | 命名慣例需統一（影響清理指令與 lifecycle policy） |
| 備份匯出（Phase 2） | ❌ 未實作 | 待 2.1a 租戶自助備份 |
| 刪除後法務保存 | ❌ 無去識別化帳務摘要邏輯 | 待 retention-policy 定案（A5／A6） |

## 8. 待確認事項

- [ ] 冷靜期 30 天、匯出檔 7 天、子網域回收 30 天均為【推定】。
- [ ] 匯出 API 路徑與格式（`/v1/export`）待 API 文件確認。
- [ ] 是否提供映像檔匯出、備份匯出（Phase 2）。
- [ ] 刪除後帳務與稽核資料的保存年限（見 `retention-policy.md`，法規需求 `[待確認]`）。
- [ ] 子網域回收期與 PSL 申請之關係（0.6a）。
