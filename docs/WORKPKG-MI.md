# WORKPKG-MI：2.12 Terraform env 變數化（staging 前綴）＋validate

> 日期：2026-12-16（Asia/Taipei；量測時點 18:00–18:11 CST）
> 執行者：工作包 MI sub-agent
> 範圍：`hwyuan-infra/terraform/lab/`（新增 2 檔、修改 4 檔，皆內容更新）＋本檔。未刪除或搬移任何檔案；未寫入任何金鑰；未 apply（Lab 限制）。
> 來源：`docs/WORKPKG-JT.md` 未解事項 1、`docs/WORKPKG-IG.md` §2.3／§六 IG-3、`docs/evaluations/staging-env.md` §2–§4、`plan/docs/tasks.md` L324–325（2.12 DoD「同一套 Terraform 以變數產生 staging」）。

## 結論

1. **`env` 變數化已落地程式碼層並通過 validate（驗收達成）**：`lab/` 根模組新增 `variable "env"`（allowed：`lab`／`staging`／`prod`，預設 `lab`，含 validation block）＋新檔 `env.tf` 的 `locals.effective_name_prefix` 命名層（`env="lab"` → 等於 `var.name_prefix`，向後相容；`staging`／`prod` → `${var.name_prefix}-${var.env}`，例 `hwyuan-staging`）。`main.tf`／`security.tf` 全部 15 處資源命名改用 `local.effective_name_prefix`；`outputs.tf` 新增 `env`、`effective_name_prefix` 兩個 output；新增 `envs/staging.tfvars`（只設 `env = "staging"`）。**`terraform validate` → Success！`terraform fmt -check` → 通過**。
2. **staging plan 級驗證通過（2.12 DoD 第三項的程式碼＋plan 層缺口補上）**：`terraform plan -var-file=envs/staging.tfvars`（AWS_PROFILE=hwyuan）**exit 0：28 to add, 0 to change, 0 to destroy**（與 IG 以 `-var 'name_prefix=hwyuan-staging'` 的基線同數），全部資源命名带 `hwyuan-staging-` 前綴（15 個名稱：S3 bucket×4、ECR repo×2、SNS topic×2、Cognito 池＋client、RDS identifier＋subnet group、dedicated launch template×3、outputs `env="staging"`）。
3. **向後相容確認**：預設（`env="lab"`）plan 亦 exit 0、28 to add，資源名称維持 `hwyuan-*`（與 Lab 現況 CLI 建立資源一致，零命名漂移）；`env="bogus"` 被 validation block 擋下（`Error: Invalid value for variable`）。
4. **2.12 DoD 判定**：staging ns＋最小部署 ✅（CK／IG）；驗證存活 ✅（CK／IG／JT）；「同一套 Terraform 以變數產生 staging」**程式碼層 ✅／plan 級 ✅（本包）／apply 級 ❌（Lab 限制：無 state backend、STS 憑證、額度——移交 IG-3 正式帳號）**。矩陣狀態建議維持「部分」，但偏差描述可更新為「env 變數＋locals 命名層已落地、plan 級驗證完成（hwyuan-staging，28 add）；apply 與 state 隔離待正式帳號」。

## 一、產出／修改檔案

| # | 檔案 | 性質 | 內容 |
|---|---|---|---|
| 1 | `hwyuan-infra/terraform/lab/variables.tf` | 修改 | 新增 `variable "env"`（lab／staging／prod＋validation）；`name_prefix` description 補充環境疊加規則 |
| 2 | `hwyuan-infra/terraform/lab/env.tf` | **新檔** | `locals.effective_name_prefix` 命名層（env=lab → var.name_prefix；否則 var.name_prefix-env）＋設計註解 |
| 3 | `hwyuan-infra/terraform/lab/main.tf` | 修改 | 13 處 `var.name_prefix` 命名引用改 `local.effective_name_prefix`（含 dedicated_nodes module 傳參） |
| 4 | `hwyuan-infra/terraform/lab/security.tf` | 修改 | 2 處 EventBridge rule_name 改 `local.effective_name_prefix` |
| 5 | `hwyuan-infra/terraform/lab/outputs.tf` | 修改 | 新增 `env`、`effective_name_prefix` output |
| 6 | `hwyuan-infra/terraform/lab/envs/staging.tfvars` | **新檔** | staging 環境變數檔（`env = "staging"`）＋用法／state 隔離／差異表範圍註解 |
| 7 | `docs/WORKPKG-MI.md` | **新檔** | 本檔 |

未改：`versions.tf`（backend 區塊維持註解，未 apply）、`TFSTATE.md`、任何 module、集群資源。

## 二、證據（2026-12-16 18:00–18:11 CST，`hwyuan-infra/terraform/lab/`）

### 2.1 validate 與格式（驗收項）

```
terraform fmt -check -recursive .   → 通過（exit 0，無輸出）
terraform validate                  → Success! The configuration is valid.
grep "var.name_prefix" *.tf         → 仅余 variables.tf 定義、env.tf locals 本體與註解（無殘留誤用）
```

### 2.2 locals 層實測（terraform console，離線）

```
echo 'local.effective_name_prefix' | terraform console                          → "hwyuan"（預設 env=lab）
echo 'local.effective_name_prefix' | terraform console -var-file=envs/staging.tfvars → "hwyuan-staging"
```

### 2.3 staging plan（AWS_PROFILE=hwyuan，唯讀、未 apply）

```
terraform plan -no-color -var-file=envs/staging.tfvars -out=…/mi-staging-plan.tfplan
→ exit 0
→ Plan: 28 to add, 0 to change, 0 to destroy.
→ Outputs：env="staging"；s3_etcd_snapshot_bucket="hwyuan-staging-etcd-snapshot"；
  s3_logs_bucket="hwyuan-staging-lab-logs"；s3_loki_bucket="hwyuan-staging-loki"
→ terraform show 之名稱全集（15 個，皆 staging 前綴）：
  hwyuan-staging-{abuse-alerts, dedicated-gpu, dedicated-graviton, dedicated-x86,
  etcd-snapshot, lab-db, lab-logs, loki, platform-alerts, portal-backend,
  portal-client, portal-db, portal-frontend, tenants}（＋prefix 本身）
```

### 2.4 向後相容＋validation 實測

```
terraform plan -no-color（預設 env=lab）→ exit 0；Plan: 28 to add；名称 hwyuan-*（與改動前一致）
terraform plan -no-color -var env=bogus → Error: Invalid value for variable
  （variables.tf:32 validation rule 生效：「env 必須為 lab、staging 或 prod」）
```

plan 暫檔存於本 profile scratch（`mi-staging-plan.tfplan`、`mi-lab-plan.tfplan`），可重產生，非交付物。

## 三、未解決事項

1. **apply 級＋state 隔離（IG-3，正式帳號）**：S3 backend bucket `hwyuan-tfstate-175827184138` 尚未建立（`TFSTATE.md`）；staging state 需独立 key（建議 `hwyuan/staging/terraform.tfstate`）或 workspace 隔離；`versions.tf` backend 區塊仍为註解（本包刻意未動）。Lab 不 apply 的既定限制下，本包以 plan 級驗證為結案證據。【未 apply——刻意】
2. **staging-env.md §3 變數差異表其余列未落地**：節點數／机型／域名 DNS／監控裁剪屬 Lab 集群層（節點为 CLI 建立，`docs/IAC-STATE.md`），不在 `lab/` 根模組範圍；`env=staging` 計費標籤层（`platform.hwyuan.uk/env`）未加——現有 module 無 tags 传参介面，改動属模块接口变更，超出本包范围，移交正式帳號套件。【不確定——需模組接口設計】
3. **`STATUS-MATRIX.md` 2.12 列更新不在本包范围**（范围＝hwyuan-infra＋本檔）；建议主流程依結論 4 更新偏差描述。【待主流程】
4. staging 是否加 NetworkPolicy、域名策略：承 CK／IG 未决事项，仍待决策。【不確定】
5. `prod` 值已纳入 validation 但無 prod tfvars（本包仅做 staging；prod 资源規模與 Lab 現況冲突，不擅建）。【未做——刻意】

## 四、限制遵守声明

- 未刪除／搬移任何檔案（新增 3 檔：env.tf、envs/staging.tfvars、本檔；修改 4 檔：variables.tf、main.tf、security.tf、outputs.tf，皆為內容更新）。
- 未寫入任何金鑰、密碼或权杖（`db_master_password` 维持 sensitive＋null 現況，未觸及）。
- 同一步骤失败未超过 3 次：validate／fmt／console／plan 全部一次通過（0 次失敗）；variables.tf 首稿的 description 跳脱语法（`${"{…}"}` 写错）在跑 validate 前自查修正，未造成任何工具步骤失败。
- 全程繁體中文報告；未 apply、未改集群、未改 versions.tf backend。