# WORKPKG-GD — BL-066／067：`terraform/dns` 實際收編與首次 `terraform plan` 實測

日期：2026-12-16｜狀態：**已實測（未 apply、未修改任何 AWS／Cloudflare 資源）**
範圍：只新增本文件；在 `hwyuan-infra/terraform/dns/` 執行 `terraform init`／`terraform import`／`terraform plan`（產生 `terraform.tfstate`，已被 `.gitignore` 排除）。
帳號：175827184138（AWS_PROFILE `hwyuan`）；Terraform v1.17.3；aws provider 5.100.0、cloudflare provider 4.52.11。

## 結論

1. **`import.sh --execute` 實測失敗（腳本缺陷）**：第一條 import 即回 `Error: Wrong number of arguments`（exit 1）。原因是腳本把 `-var-file=terraform.tfvars.example` 放在 `ADDR ID` **之後**；Terraform CLI 的選項必須在位置參數之前，導致位置參數多了一個而被拒。7 條指令一條都沒執行，state 未產生。
2. **直接用模組設定跑 `terraform import` 也無法逐步收編**：手動把 `-var-file` 移到前面後，3 個 zone 的 import 全部回 `Invalid index`（`aws_route53_zone.delegated` 只有 1 個 key，但 `cloudflare_record.ns_delegation` 的 `for_each` 走訪 3 個 key）；2 張憑證的 import 回 `Invalid for_each argument`／`Invalid index`（`local.acm_validation` 依賴 `domain_validation_options`，在憑證尚未入 state 前是 unknown）。**根因是 `main.tf` 的 `for_each` key 取自資源 computed 屬性**，部分 state 下無法通過設定驗證，因此無法像 EJ 所述逐條收編。
3. **以臨時最小設定繞道，成功把 5 個資源收進同一份 state**（未改 repo 任何 `.tf`）：3 個 Route 53 zone＋2 張 ACM 憑證成功 import（`Import successful!`）。臨時設定置於 scratch（`gd-importcfg/`），只定義相同資源位址／型別，import 後把產生的 state 複製到 `dns/terraform.tfstate`（未刪除、未搬移原檔）。
4. **BL-067 實測結論：`aws_acm_certificate_validation` 無法 import**。2 個驗證狀態資源均回 `Error: resource aws_acm_certificate_validation doesn't support import`（provider 5.100.0 明確不支援）。依 BACKLOG 註記「必要時排除該資源」，此資源應排除於收編清單；目前 state 沒有它，所以 plan 顯示 2 個 `will be created`。
5. **`terraform plan` 實測成功（exit 0）**：`Plan: 18 to add, 5 to change, 0 to destroy.`
   - **5 個 in-place 變更（皆為可解釋的中繼資料漂移）**：
     - 2 張 ACM 憑證：`tags` 由 BB 建的 `Project=hwyuan, WorkPackage=BB` → 模組要 `Project=hwyuan, WorkPackage=B, ManagedBy=terraform`。
     - 3 個 Route 53 zone：`comment` 新增 `Managed by Terraform`；`tags` 由無 tags → 模組的 `Project=hwyuan, WorkPackage=B, ManagedBy=terraform, Subdomain=<label>`（另顯示 `force_destroy=false` 預設值）。
   - **18 個新增**：
     - `aws_acm_certificate_validation.this` ×2（因上述無法 import）。
     - `aws_route53_record.acm_validation` ×2（BB 已建的 apps 驗證 CNAME 未收編；**且模組對 `apps` 與 `*.apps` 兩個 validation option 產生 2 個同名記錄**，見未解決事項）。
     - `cloudflare_record.acm_validation` ×2（console／admin 兩筆驗證 CNAME，BB 已建於 Cloudflare，未收編）。
     - `cloudflare_record.ns_delegation` ×12（3 子網域×4 筆 NS，BB 已建於 Cloudflare，未收編；NS 值與 BB 表格一致，順序不同）。
   - **0 destroy**。差異全數可歸因於「tag／comment 漂移」＋「未收編記錄被當成要新建」；沒有不明的資源替換。
6. **另暴露 2 個模組邏輯瑕疵（plan 輸出直接可見）**：
   - console 憑證的 `validation_record_fqdns` 變成雙後綴：`_4adcf…console.hwyuan.uk..hwyuan.uk`、`_975f…admin.hwyuan.uk..hwyuan.uk`（`main.tf` 用 `"${v.name}.${var.parent_domain}"` 拼接，但 `v.name` 已是含尾點的 FQDN）。
   - apps 憑證的兩個 validation option（`apps.hwyuan.uk`、`*.apps.hwyuan.uk`）共用同一驗證 CNAME，模組以 `${domain}|${dvo.domain_name}` 產生 2 個 `aws_route53_record.acm_validation`，兩者 name／records 完全相同（`allow_overwrite=true`，會互相覆寫）。

## 證據

### 1. dry-run（前置確認）

```
bash import.sh
→ 模式：DRY-RUN（只印指令，不執行）
→ 印出 7 條：zone ×3、aws_acm_certificate ×2、aws_acm_certificate_validation ×2
```

### 2. `bash import.sh --execute`（實際執行，失敗）

```
+ cd .../terraform/dns && terraform import 'aws_route53_zone.delegated["apps"]' Z02622313PJERHS2R12NW -var-file=terraform.tfvars.example
╷
│ Error: Wrong number of arguments
│
│ The import command expects two arguments: ADDR and ID.
╵
```
`rc=1`；之後 `ls terraform.tfstate*` → 無 state 檔。

### 3. 手動修正參數順序逐條 import（失敗，證明設定層問題）

```
terraform import -input=false -no-color -var-file=terraform.tfvars.example 'aws_route53_zone.delegated["apps"]' Z02622313PJERHS2R12NW
→ Error: Invalid index
   on main.tf line 48, in resource "cloudflare_record" "ns_delegation":
   aws_route53_zone.delegated is object with 1 attribute "apps"
   The given key does not identify an element in this collection value.
→ Error: Invalid for_each argument (main.tf line 98/109, local.acm_validation will be known only after apply)

terraform import ... 'aws_acm_certificate.this["apps.hwyuan.uk"]' arn:aws:acm:us-east-1:175827184138:certificate/db08fb51-1719-4fd7-a786-e4e0e57ba3df
→ Error: Invalid for_each argument (main.tf line 45, aws_route53_zone.delegated will be known only after apply)
→ Error: Invalid index (main.tf line 85, aws_acm_certificate.this is object with 1 attribute "apps.hwyuan.uk"; c.domain_name is "console.hwyuan.uk")
```
其餘 tcp／node／console 指令結果相同；7 條 rc 皆為 1，state 仍為空。

### 4. 臨時最小設定 import（成功 5 個、失敗 2 個）

臨時設定（scratch，不在 repo）：僅宣告 `aws_route53_zone.delegated`（`for_each=toset(["apps","tcp","node"])`）、`aws_acm_certificate.this`（2 張）、`aws_acm_certificate_validation.this`（2 張），provider 指向 `profile=hwyuan`、`region=us-east-1`。

```
aws_route53_zone.delegated["apps"]        → Import successful! (Z02622313PJERHS2R12NW)
aws_route53_zone.delegated["tcp"]         → Import successful! (Z023188618NBGYXDCXUFP)
aws_route53_zone.delegated["node"]        → Import successful! (Z02644682AXFO1VE8B3Y1)
aws_acm_certificate.this["apps.hwyuan.uk"]    → Import successful! (db08fb51-1719-4fd7-a786-e4e0e57ba3df)
aws_acm_certificate.this["console.hwyuan.uk"] → Import successful! (6645a6f3-af69-479e-9c27-0afb0f0d2825)
aws_acm_certificate_validation.this["apps.hwyuan.uk"]    → Error: resource aws_acm_certificate_validation doesn't support import
aws_acm_certificate_validation.this["console.hwyuan.uk"] → Error: resource aws_acm_certificate_validation doesn't support import
```

`dns/terraform.tfstate` 內容（`terraform state list`，5 筆）：

```
aws_acm_certificate.this["apps.hwyuan.uk"]
aws_acm_certificate.this["console.hwyuan.uk"]
aws_route53_zone.delegated["apps"]
aws_route53_zone.delegated["node"]
aws_route53_zone.delegated["tcp"]
```

### 5. `terraform plan`（模組原設定，成功）

指令：`terraform plan -input=false -no-color -var-file=terraform.tfvars.example`（`TF_VAR_cloudflare_api_token` 由 Secrets Manager `hwyuan/cloudflare-dns-token` 於執行期注入，未寫入任何檔案）。

```
Plan: 18 to add, 5 to change, 0 to destroy.
```

| 類型 | 資源 | 差異摘要 |
|---|---|---|
| change | `aws_acm_certificate.this["apps.hwyuan.uk"]` | tags：`WorkPackage BB→B`、新增 `ManagedBy=terraform` |
| change | `aws_acm_certificate.this["console.hwyuan.uk"]` | 同上 |
| change | `aws_route53_zone.delegated["apps"／"tcp"／"node"]` | 新增 `comment="Managed by Terraform"`＋4 個 tags（原無 tags） |
| add | `aws_acm_certificate_validation.this` ×2 | 因 provider 不支援 import |
| add | `aws_route53_record.acm_validation` ×2 | name 皆為 `_b9f6f039c7de1985599dd8cbee9621f6.apps.hwyuan.uk`、content 皆為 `_8286fba3aa74000da95f72c997f9f533.wzccmgtwzk.acm-validations.aws.`、zone `Z02622313PJERHS2R12NW`（重複） |
| add | `cloudflare_record.acm_validation` ×2 | `_4adcf…console`→`_720c…`、`_975f…admin`→`_d35f…`（TTL 60） |
| add | `cloudflare_record.ns_delegation` ×12 | 3 子網域各 4 筆 NS，TTL 300；值與 BB 一致 |

console 驗證 FQDN 雙後綴（plan 原文）：

```
+ validation_record_fqdns = [
    + "_4adcf37bdce4c2ab20902209b7f62844.console.hwyuan.uk..hwyuan.uk",
    + "_975f8eac055a75ffbc33d9bd01e0b4ed.admin.hwyuan.uk..hwyuan.uk",
  ]
```

### 6. 檔案異動

- 新增：`/home/ubuntu/hwyuan/docs/WORKPKG-GD.md`（本文件）。
- 產生：`hwyuan-infra/terraform/dns/terraform.tfstate`（5 個資源，gitignored）。
- 未修改：`import.sh`、`main.tf`、`variables.tf`、`terraform.tfvars.example` 等 repo 檔案（依範圍限制）。
- 臨時檔（scratch，非 repo）：`~/.hermes/profiles/mian/cache/scratch/gd-importcfg/`、`gd-*.log`。

## 未解決事項

1. **`import.sh` 需修正參數順序**：`-var-file=...` 必須移到 `ADDR ID` 之前（否則 100% 失敗）。本包只寫本文件，未改腳本。
2. **模組 `for_each` 設計使 import 無法在模組目錄直接執行**：`cloudflare_record.ns_delegation` 的 for_each 取 `aws_route53_zone.delegated[*].name_servers`、驗證記錄的 for_each 取 `domain_validation_options`，皆為資源 computed 屬性；部分 state 下 Terraform 拒收。建議改為「key 靜態（如 `for s in var.delegated_subdomains` × 索引 0–3、憑證驗證以設定的 SAN/主網域當 key），值才引用資源屬性」，否則每次 import 都得繞道。
3. **`aws_acm_certificate_validation` 不支援 import**（BL-067 定案）：provider 5.100.0 無 import 支援，無法收編；需自模組排除此資源（或接受 plan 永遠顯示 2 個 create，不可 apply，因為 apply 會去 wait 驗證，狀態未實測）。
4. **16 筆已存在記錄未收編**（12 NS＋2 Cloudflare 驗證 CNAME＋apps Route 53 驗證 CNAME）：plan 會顯示新增；實際 apply 會與既有記錄重複（Cloudflare `allow_overwrite=false` 可能直接被 API 拒絕）。需依 BL-068 查 Cloudflare record id 逐筆 import，並處理 apps 重複 validation 資源。
5. **模組瑕疵待修**：
   - console `validation_record_fqdns` 雙後綴（`"${v.name}.${var.parent_domain}"` 應改為直接用 `v.name` 或去除尾點）。
   - apps 兩個 validation option 共用同一 CNAME，目前模組會建 2 個同名 `aws_route53_record`（應以 name/type 去重）。
6. **tags 政策需拍板**：BB 建的憑證 tag 是 `WorkPackage=BB`、zone 無 tag；模組要求 `WorkPackage=B`＋`ManagedBy=terraform`。plan 的 5 個 change 源於此，若要「乾淨 plan」需決定以模組值覆蓋（apply in-place tag 更新）或調整 `var.tags`／匯入前先補 tags。
7. **state 取得方式非 `import.sh` 原生路徑**：本次 5 個資源是以臨時最小設定的 state 複製進 `dns/terraform.tfstate`（因模組 for_each 問題）。若要可重現的正式流程，需先修第 1、2 點後，以乾淨 state 重跑 import；本次未刪除或重建 state。
8. **未 apply**：所有 18 add／5 change 均只出現在 plan，未對 AWS／Cloudflare 做任何寫入。
