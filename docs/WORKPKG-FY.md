# WORKPKG-FY — BL-040：Velero 臨時憑證自動刷新方案（仿 ecr-secret-refresh）

日期：2026-12-16（臺北時間）
執行：子代理（工作包 FY）
範圍：`hwyuan-gitops/platform/velero/cred-refresh-cronjob.yaml`（新檔）、`hwyuan-gitops/platform/velero/kustomization.yaml`、本檔
限制遵循：未刪除或搬移任何檔案；未把任何金鑰寫進 repo；同一步驟失敗未達 3 次（第一次測試 job 腳本錯誤 1 次，修正後通過）。耗用 ≤25 次模型呼叫。

## 結論

**驗收達成（有設計＋有實作）**：已新增並套用 CronJob `velero/velero-cred-refresh`，每 2 小時用節點 IMDS（LabRole）重新產生 `velero/cloud-credentials` secret（同 `ecr-secret-refresh` 手法，不嵌入金鑰）；測試 job 成功刷新 secret，刷新後憑證可正常存取 S3，Velero BSL 維持 Available，實測 backup `fy-cred-verify` Completed（122/122 items）。

**關鍵發現（修正 BL-040 前提）**：目前叢集內 Velero 主 Deployment **並沒有掛載或消費** `cloud-credentials` secret——pod spec 只有 `plugins`/`scratch`/`kube-api-access` 三個 volume，env 僅 `VELERO_SCRATCH_DIR`、`VELERO_NAMESPACE`、`POD_NAME`、`LD_LIBRARY_PATH`，ServiceAccount `velero` 也沒有 IRSA `role-arn` 註解。AWS SDK 走預設憑證鏈＝節點 IMDS 的 `LabRole`（probe 驗證：STS ARN 為 `assumed-role/LabRole/i-0eacd984ee9376403`，且可列出 `s3://hwyuan-velero-175827184138`）。因此：

- 就「現行實際路徑」而言，備份不會因 voclabs 使用者 session 憑證逾期而失敗（IMDS 角色憑證由 AWS 自動輪替約每 6 小時）；backlog「逾期後 daily-backup 必失敗」的描述只對「secret 路線」成立。
- 仍依需求交付 secret 刷新 CronJob：把 secret 維持在未逾期狀態（保底），且未來若 chart 改成 `credentials.useSecret: true`（掛載 secret＋`AWS_SHARED_CREDENTIALS_FILE`）可直接沿用，不必再補工。

## 設計

檔案：`hwyuan-gitops/platform/velero/cred-refresh-cronjob.yaml`（已加入 `platform/velero/kustomization.yaml` resources）。

| 元件 | 設計 |
|---|---|
| ServiceAccount | `velero-cred-refresh`（ns `velero`） |
| RBAC | Role＋RoleBinding：僅限 ns `velero` 的 `secrets`，verbs `get/create/update/patch`（無 delete、無跨 namespace） |
| CronJob | `velero-cred-refresh`，`schedule: "0 */2 * * *"`，`concurrencyPolicy: Forbid`，`backoffLimit: 2`，`activeDeadlineSeconds: 300`，成功/失敗歷史各保留 3 |
| 映像 | `amazon/aws-cli:latest`（與 `ecr-secret-refresh` 相同，pod 內含 bash／curl／python3；本次觀測 digest `sha256:376715c9991e3370ee6580edaf4eaf488a4d9a04274b35bd9db76771f9e0d959`） |
| 憑證來源 | pod 直接打 IMDSv2（`PUT /latest/api/token` → `GET /latest/meta-data/iam/security-credentials/<role>`），取得 `AccessKeyId/SecretAccessKey/Token/Expiration`；**不嵌入、不列印金鑰** |
| 產出格式 | Secret `cloud-credentials`（type `Opaque`）：`cloud`＝`aws`；`credentials`＝shared-credentials INI `[default]` + `aws_access_key_id`/`aws_secret_access_key`/`aws_session_token`（與 WORKPKG-BS §二.3 手工建立格式一致） |
| 更新方式 | 以 in-cluster ServiceAccount token 呼叫 K8s API：`PATCH /api/v1/namespaces/velero/secrets/cloud-credentials`（`application/strategic-merge-patch+json`）；404 時改 `POST` 建立；非 200/201 則印出回應並 exit 1 |
| 安全護欄 | Python 解析 IMDS 回應時檢查 4 個欄位皆非空；剩餘有效期 ≤15 分鐘即失敗且不覆寫舊 secret；憑證只存在 shell 變數／管線中，不落地成檔案、不寫 repo |

排程選 2 小時：EC2 角色憑證有效期約 6 小時，2 小時刷新有 3 倍餘裕，且 `concurrencyPolicy: Forbid` 避免重疊。

## 實作與驗證證據

1. **語法與套用**：`kubectl kustomize hwyuan-gitops/platform/velero` 通過；`kubectl apply -f hwyuan-gitops/platform/velero/cred-refresh-cronjob.yaml` → ServiceAccount/Role/RoleBinding/CronJob created；`kubectl -n velero get cronjob velero-cred-refresh` → SCHEDULE `0 */2 * * *`、SUSPEND False。
2. **CronJob 實測**：`kubectl -n velero create job fy-cred-refresh-test2 --from=cronjob/velero-cred-refresh` → pod `Completed`，log：
   - `INFO: code=Success credentials expire at 2026-12-16T14:26:59Z`
   - `OK: velero/cloud-credentials secret refreshed (http 200) for role LabRole at 2026-12-16T07:57:27Z`
3. **Secret 確實更新**：`resourceVersion` 448138 → **483563**，`creationTimestamp` 維持 `2026-12-16T06:36:40Z`（原地更新、非重建）；type `Opaque`、keys `cloud`/`credentials`；`cloud=aws`；credentials 4 行 `[default]` INI；新憑證到期時間 `2026-12-16T14:26:59Z`（刷新時起算約 6 小時 29 分）。
4. **刷新後憑證可用**：把 secret 的 `credentials` 解碼後以環境變數注入 `aws cli`（不落盤）：`aws s3 ls s3://hwyuan-velero-175827184138` rc=0（看到 `backups/`、`restores/`）；`aws sts get-caller-identity` rc=0 → `assumed-role/LabRole/i-0eacd984ee9376403`、帳號 `175827184138`。
5. **Velero 端到端**：`kubectl -n velero get bsl default` → phase `Available`、lastValidationTime `2026-12-16T07:58:04Z`；建立 Backup CR `fy-cred-verify`（ns `demo`、`snapshotVolumes: false`、ttl 1h）→ phase **Completed**、items 122/122、07:58:06Z→07:58:08Z。
6. **IMDS 可達性 probe**（pod `fy-probe`）：IMDS role=`LabRole`；`aws s3 ls` 成功；`aws configure export-credentials --format process` 取得 `AccessKeyId/Expiration/SecretAccessKey/SessionToken/Version`（欄位存在、未輸出值）。

## 方案評估

| 方案 | 評估 |
|---|---|
| **CronJob＋IMDS 刷新 secret（本包實作）** | 零金鑰、零外部相依，沿用 DZ 已驗證模式；已實測成功。限制：仍是「複製」IMDS 憑證到 secret，若未來 Velero 真的改掛 secret，需注意 kubelet 同步延遲與 plugin 讀取時機；且 CronJob 失敗需告警。 |
| 保持現行 IMDS 路徑（不依賴 secret） | **目前實際已是如此**；AWS SDK 自動從 IMDS 輪替，最簡單、沒有 secret 過期問題。建議至少在文件中把這點寫明，避免後人誤以為備份依賴 `cloud-credentials`。本次未改 Deployment，以免破壞已驗證可用的備份路徑。 |
| IRSA | 正式環境最佳解（`credentials.useSecret: false`、SA 加 `eks.amazonaws.com/role-arn`、不落地憑證）；Lab 無法建立 IAM role（WORKPKG-BS §三），故本次無法實作。 |
| External Secrets Operator | 叢集已有 ESO，但需要外部憑證來源（Secrets Manager 等）且 Lab IAM 受限；同步出來的靜態憑證一樣會過期，仍需輪替來源。 |
| 長期 IAM user 金鑰 | 不採用：違反不落地金鑰原則、無輪替、Lab 也不能建立 IAM user。 |

**實作結論**：方案可落地且已驗證，成本低（1 個 CronJob＋RBAC）；但對「現況的 Velero」而言，最重要的其實是確認它走的是 IMDS LabRole，而 secret 刷新屬保底與未來相容性投資。

## 未解決事項／已知限制

1. **Secret 目前是「未被消費」狀態**：Velero Deployment 無 secret mount／無 `AWS_SHARED_CREDENTIALS_FILE`；若要正式走 secret 路線，需把 values 改 `credentials.useSecret: true`、重新 `helm template` 產生 `manifests.yaml`，並驗證更新 secret 後 plugin 是否讀到新檔（本次未改，避免影響已可用路徑）。
2. **LabRole 壽命未驗證**：Learner Lab session 結束或輪替時節點角色是否同步失效，與 WORKPKG-DZ 同一未解問題；若 LabRole 失效，IMDS 路徑與本 CronJob 會同時失敗。建議加監控告警（目前只有 `failedJobsHistoryLimit: 3` 可事後查）。
3. **映像未釘版**：`amazon/aws-cli:latest` 與 DZ 相同；正式環境建議釘 tag/digest（本次觀測 digest 見上表）。
4. **無主動告警**：尚未接 monitoring 對 CronJob failed job 發警報。
5. **測試殘留**：`fy-probe`、job `fy-cred-refresh-test`（Failed，第一次腳本錯誤）、`fy-cred-refresh-test2`（Completed）保留作證據未刪；backup `fy-cred-verify` 依 ttl 1h 由 Velero 自動回收。
6. **kustomization 已納管**：日後 ArgoCD ApplicationSet 上線時，`platform/velero/` 會一併套用本 CronJob；若到時 Velero 仍未掛載 secret，本 CronJob 屬無害冗餘。

## 重現指令

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl kustomize hwyuan-gitops/platform/velero >/dev/null
kubectl apply -f hwyuan-gitops/platform/velero/cred-refresh-cronjob.yaml
kubectl -n velero create job fy-cred-refresh-check --from=cronjob/velero-cred-refresh
kubectl -n velero logs job/fy-cred-refresh-check
# 驗證 secret 已更新（不輸出值）
kubectl -n velero get secret cloud-credentials -o jsonpath='{.metadata.resourceVersion} {.metadata.creationTimestamp}{"\n"}'
```
