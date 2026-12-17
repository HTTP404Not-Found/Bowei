# 評估：租戶自助備份（任務 2.1a）

> 版本：v0.1（2026-12-16）｜工作包 W｜依據：`plan/docs/tasks.md` 第 300–301 行 DoD。
> 狀態標記：【未實測】＝未在環境中驗證；【推定】＝建議值，與實際不符時以實際為準。
> 本文件為設計評估，2.1a 維持「未開始」；未呼叫任何 aws CLI／kubectl。

## 1. 目的

讓租戶不經營運者介入，即可對自己的持久卷（PV）執行「快照備份 → 還原 → 下載備份」三項自助操作，且備份Storage成本計入租戶帳單。2.1（Velero 平台級每日備份）已提供底座，本任務在此之上加「自助」入口。

## 2. 對應 DoD 逐條

DoD 原文：「租戶可對持久卷建立快照、還原、下載備份；費用計入帳單」。

| DoD 項目 | 現況 | 設計回應 |
|---|---|---|
| 租戶可建立快照 | Velero 每日排程已有（`hwyuan-gitops/platform/velero/schedule.yaml`），但無租戶自助入口 | portal-api 開 `POST /api/tenants/<id>/backups`，產出 Velero `Schedule` 或 on-demand `Backup` CR，labelSelector 僅含該租戶 namespace（STATUS-PHASE2 已預留 `hwyuan.uk/backup: "true"` label） |
| 租戶可還原 | `platform/velero/restore-example.yaml` 僅為營運示例 | portal-api 產出 `Restore` CR（限定租戶 namespace＋PV 名稱），前端顯示進度；重名衝突時由 Velero 既有 volume snapshot 機制處理【未實測】 |
| 租戶可下載備份 | 無 | 兩條路：① Velero backup 存 S3，開預簽名 URL（presigned URL）給租戶下載 tar.gz【推定：需 velero CLI 或 S3 list 權限設計】；② 對 filesystem backup（restic/Kopia）僅提供「還原到新 PVC」不下載原始位元組。①為 DoD 字面要求，列為必做；②列為補充 |
| 費用計入帳單 | opencost（1.44）未開始，無分攤模型 | S3 儲存費＋快照費以 bucket tag／租戶 namespace 標記歸戶【推定】；正式環境接 Cost Explorer 分攤；Learner Lab 僅能驗證「費用可歸戶到租戶」的流程，金額不驗證 |

## 3. 開源元件選型

| 元件 | 版本 | 來源 | 用途 |
|---|---|---|---|
| Velero | v1.x（實作時取當前 stable，本文件不鎖死版本号【不確定：最新版本】） | https://velero.io / https://github.com/velero/velero | Backup/Restore/Schedule CRD、S3 後端 |
| velero-plugin-for-aws | 與 Velero 同版 | https://github.com/vmware-tanzu/velero-plugin-for-aws | S3 存取 |
| restic/Kopia（可選） | 跟隨 Velero image | https://restic.net / https://kopia.io | filesystem backup（defaultSnapshotMoveData 已開） |
| Velero CLI（租戶下載用） | 同 server 版 | https://velero.io/docs/ | `velero backup download`；或由後端直接產 S3 presigned URL 免 CLI |

## 4. 部署方式

- **K8s manifests**（GitOps，`hwyuan-gitops/`）：
  - `platform/velero/`：既有 RBAC 需新增「租戶受限 ServiceAccount＋Role」：僅可 list/watch/create 自己 namespace 的 `backups.velero.io`、`restores.velero.io`，不可跨 namespace、不可 delete Schedule【推定：Velero RBAC 粒度】。
  - portal-api 新增 backups router：呼叫 kubernetes client 建立上述 CR；webhook/SSE 回報進度。
- **AWS 資源**（Terraform，正式帳號）：
  - 既有 `hwyuan-lab-artifacts-175827184138` bucket（S3 名稱含數字後綴，2026-12-16 已驗證）加 lifecycle 規則（30d 後轉 IA【推定】）。
  - 租戶下載用 presigned URL 由 portal-api 以平台憑證簽發，時效 1h【推定】。
- **不修改任何 repo 程式碼**：本文件僅設計；portal-api 實作屬後續工作包。

## 5. 風險與限制

1. **Learner Lab IAM 受限**：Lab 不能建 IAM role（`docs/IAC-STATE.md`、DECISIONS-LOG #17），Velero IRSA／S3 存取在 Lab 只能沿用 `LabInstanceProfile`；自助備份的「租戶隔離憑證」在 Lab 無法完整驗證，需正式帳號補測。
2. **憑證撤銷事件**：`voc-cancel-cred` explicit deny 生效中，所有 AWS 寫入與叢集 API 冻結（STATUS-MATRIX 2026-12-16 記錄），本設計無法在 Lab 實測。
3. **下載備份的資安**：presigned URL 外洩風險 → 時效短、一次性、下載事件寫 `audit_logs`。
4. **費用歸戶依賴 1.44 OpenCost**（未開始）：2.1a 的金額驗證被其阻塞。
5. **xlarge 機型 explicit deny** 與本任務無直接關係，但自助備份若觸發大量快照 I/O，共享池節點規格受限（僅 large 級）會拖慢快照視窗【推定】。

## 6. 預期實作步驟（每步 ≤4h）

1. （4h）Velero RBAC：租戶受限 SA/Role/RoleBinding manifests＋kustomize 渲染驗證。
2. （4h）portal-api backups router：建立 Backup/Restore CR 的 API＋單元測試。
3. （4h）前端自助備份頁：建立快照、列出備份、還原、下載四操作。
4. （4h）S3 presigned URL 下載＋audit 記錄＋lifecycle 規則 Terraform（僅文件層，正式帳號 apply）。
5. （4h）文件與驗收腳本（含「費用可歸戶」的檢查清單）。

## 7. 驗收方式

1. 租戶 A 經 UI 對自己的 PVC 建立快照 → Velero Backup 完成、`audit_logs` 有記錄。
2. 租戶 A 執行還原（還原至原 PVC 或新 PVC【推定：先支援原 PVC】）→ 資料一致。
3. 租戶 A 取得下載連結並成功下載備份檔；連結過期後失效。
4. 租戶 B 嘗試操作租戶 A 的備份 → 被拒（RBAC 驗證）。
5. 費用歸戶：S3 bucket tag／namespace 標記可區分租戶（金額比對留待正式環境）。
6. 叢集端 1–4 在 Lab 阻塞期間，以 CI 的 kustomize 渲染＋fake client 單元測試替代【未實測】。
