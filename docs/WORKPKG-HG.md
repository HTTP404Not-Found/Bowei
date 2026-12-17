# WORKPKG-HG：terraform dns 模組修正（WORKPKG-GD findings 處置）

日期：2026-12-16（Asia/Taipei）
範圍：`hwyuan-infra/terraform/dns/`（main.tf、import.sh、README.md）＋本文件。
依據：`docs/WORKPKG-GD.md`（BL-066／BL-067 實測 findings）。
約束：**未執行 `terraform apply`**、未對 AWS／Cloudflare 做任何寫入、未刪除或搬移任何檔案、state 未動。

---

## 一、結論（7 項處置對照）

| # | GD findings | 處置 | 狀態 |
|---|---|---|---|
| 1 | `cloudflare_record.ns_delegation` for_each 用 computed 屬性 `aws_route53_zone.delegated[*].name_servers` 當 key → 部分 state 下 `Invalid for_each argument`／`Invalid index` | key 改靜態 `"${subdomain}\|${idx}"`（idx 0–3，僅由 `var.delegated_subdomains` 決定）；NS 值仍引用資源屬性，只作為屬性值、不當 key | ✅ main.tf line 43–67 |
| 2 | `locals.acm_validation` 走訪 `aws_acm_certificate.this[*].domain_validation_options`（computed）當 key → 憑證未入 state 時 `Invalid for_each argument` | 拆為 `acm_validation_raw`：key＝`${憑證主網域}\|${驗證網域}`，驗證網域清單＝`concat([domain_name], subject_alternative_names)`（皆設定值）；name／type／value 才以 `one(... if domain_name == vd)` 引用 dvo，值 unknown 不影響 key 靜態性 | ✅ main.tf line 88–106 |
| 3 | console `validation_record_fqdns` 雙後綴（`_....console.hwyuan.uk..hwyuan.uk`） | dvo 的 `resource_record_name` 本身已是含尾點完整 FQDN，remove `.${var.parent_domain}` 拼接，直接用 `v.name` | ✅ main.tf line 150–157；plan 實證見下 |
| 4 | apps 兩個 validation option（`apps.hwyuan.uk`／`*.apps.hwyuan.uk`）共用同一 CNAME → 2 個同名 `aws_route53_record`（`allow_overwrite=true` 下互相覆寫） | `acm_validation` 以 `(name,type)` 去重保留第一筆；name 未知（憑證未入 state）時全部保留，key 仍靜態 | ✅ main.tf line 108–119；plan 由 2 筆降為 1 筆 |
| 5 | import.sh `-var-file` 參數序 | **前工作包（GQ）已修**：所有指令均為 `terraform import -var-file=${VAR_FILE} '<ADDR>' <ID>`，並附註解；本包複驗 dry-run 通過 | ✅（複驗） |
| 6 | `aws_acm_certificate_validation` 不支援 import（provider 5.100.0，BL-067） | 自 import.sh 收編清單**排除**該 2 條指令（原為「保留＋標註預期失敗」）；README import 區改為說明文字；execute 失敗 NOTE 與 dry-run 已知限制同步更新。apply 時該資源會重新建立（plan 顯示 2 個 create），屬預期 | ✅ import.sh、README.md |
| 7 | validate／plan | `terraform validate` 通過、`terraform fmt -check` 通過；`terraform plan` 成功且差異收斂（18→17 add） | ✅ 見證據 |

另：修正 main.tf 註解中 2 處簡體字（「覆写」→「覆寫」、「属性值」→「屬性值」）、README 1 處（「差异」→「差異」），符合繁體中文台灣用字規則。

---

## 二、證據

### 2.1 terraform validate／fmt（修改後）

```
$ terraform validate -no-color
Success! The configuration is valid.
$ terraform fmt -check -recursive .
fmt OK
```

### 2.2 terraform plan（未 apply；`-var-file=terraform.tfvars.example`，plan 存 `/tmp/hg-plan.tfplan`）

修改前（WORKPKG-GD，`scratch/gd-plan-after.log`）：

```
Plan: 18 to add, 5 to change, 0 to destroy.
```

修改後（本包）：

```
Plan: 17 to add, 5 to change, 0 to destroy.
```

add 明細（17＝2 validation＋1 route53 acm_validation＋2 cloudflare acm_validation＋12 NS 委派）：

```
  2   # aws_acm_certificate_validation.this        （不支援 import，apply 時重建，屬預期）
  1   # aws_route53_record.acm_validation          （原 2 筆同名 → 去重後 1 筆）
  2   # cloudflare_record.acm_validation
 12   # cloudflare_record.ns_delegation
```

#### 雙後綴修正實證（plan line 61–64）

```
  # aws_acm_certificate_validation.this["console.hwyuan.uk"] will be created
      + validation_record_fqdns = [
          + "_4adcf37bdce4c2ab20902209b7f62844.console.hwyuan.uk.",
          + "_975f8eac055a75ffbc33d9bd01e0b4ed.admin.hwyuan.uk.",
        ]
```

（修改前為 `_4adcf...console.hwyuan.uk..hwyuan.uk` 雙後綴；現在是正確完整 FQDN。）

#### 同名 record 去重實證（plan line 67）

```
  # aws_route53_record.acm_validation["apps.hwyuan.uk|apps.hwyuan.uk"] will be created
      + name    = "_b9f6f039c7de1985599dd8cbee9621f6.apps.hwyuan.uk"
      + records = ["_8286fba3aa74000da95f72c997f9f533.wzccmgtwzk.acm-validations.aws."]
```

（只剩 1 筆；`*.apps.hwyuan.uk` 選項因共用同一 CNAME 被去重。）

#### 5 個 change 全部為 tags／comment 漂移（非本包範圍）

2 張憑證 `WorkPackage = "BB" -> "B"`＋3 個委派 zone 的 tags／comment（BB 未打 `WorkPackage=B`／`ManagedBy=terraform`），即 GD 未解決事項 #6 的 tags 政策問題，維持原狀、留待拍板。

### 2.3 import.sh 複驗

- `bash -n import.sh`：syntax OK。
- `bash import.sh`（dry-run，未執行任何寫入）：正常產出全部指令，`-var-file` 均在 ADDR ID 之前；收編清單已無 `aws_acm_certificate_validation` 指令；Cloudflare 段 12 NS＋2 ACM CNAME 指令 key 格式（`console.hwyuan.uk|admin.hwyuan.uk` 等）與 main.tf 新 static key 一致；已知限制段落更新為「已排除於收編清單（WORKPKG-HG）」。

### 2.4 修改檔案清單

| 檔案 | 變更 |
|---|---|
| `hwyuan-infra/terraform/dns/main.tf` | ns_delegation static key（含註解）；acm_validation_raw＋去重 local；validation_record_fqdns 去雙後綴（含註解）；2 處簡體字修正。178→203 行 |
| `hwyuan-infra/terraform/dns/import.sh` | 排除 2 條 `aws_acm_certificate_validation` import 指令（改為說明註解）；execute NOTE 與 dry-run 已知限制文字更新 |
| `hwyuan-infra/terraform/dns/README.md` | import 區 2 條 validation 指令改為「不支援 import、已排除」說明；1 處簡體字修正 |
| `docs/WORKPKG-HG.md` | 本文件（新增） |

未動：`outputs.tf`、`variables.tf`、`versions.tf`、`terraform.tfvars.example`、`terraform.tfstate`（state 原保留，5 資源未動）。

---

## 三、未解決事項

1. **未 apply（依約束）**：plan 的 17 add／5 change 僅存在於 plan 檔，未對 AWS／Cloudflare 寫入。17 筆 add 中 12 NS＋2 CF ACM CNAME 實為 BB 已建記錄的收編（需先跑 `import.sh --execute` 收編 record id，否則 apply 會與既有記錄重複；CF `allow_overwrite=false` 可能被 API 拒絕），2 筆 validation 為重建（憑證已 ISSUED，apply 會 wait 驗證，狀態未實測）。
2. **tags 政策待拍板（GD #6）**：5 個 in-place change 全屬 BB tags（`WorkPackage=BB`）vs 模組預設（`WorkPackage=B`、`ManagedBy=terraform`）漂移；需決定以哪邊為準（建議改模組 vars 或 import 後 adjust），本包未動。
3. **`aws_acm_certificate_validation` 永久 2 create**：provider 5.100.0 不支援 import，收編後每次 plan 仍顯示 2 個 create；若 future provider 支援 import 再補收編路徑。
4. **route53 `acm_validation` import id 格式【不確定】**（GD 遺留）：`<zone-id>_<record-name>_<record-type>` 的大小寫與底線細節仍未實測；該記錄目前不在收編清單（import.sh 只產 NS＋CF CNAME），如需收編 apps 的 Route 53 驗證 CNAME 須先確認 id 格式。
5. **委派 zone 仍空**（BB #4）：1.5 公網 NLB／1.7 萬用 ALIAS 回填不在本包範圍；console／admin CNAME→ALB 待 ALB 建立（BB #1）。
6. **ACM region 疑慮**（BB #2）：憑證建於 us-east-1；若最終 ALB 不在 us-east-1 需另建憑證，依 0.2 Region 決策。
7. **無版控提交機制**：`/home/ubuntu/hwyuan` 及其子目錄皆非 git repository（`git status` 回 `not a git repository`），本包變更直接落檔、無 commit 記錄；如需入庫請由母任務決定版控方式。
