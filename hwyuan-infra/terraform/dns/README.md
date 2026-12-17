# terraform/dns — DNS／TLS／網域模組（工作包 B，AP 對齊三 zone 版本）

對應 `plan/docs/tasks.md` 與 `docs/WORK-BREAKDOWN-REMAIN.md` B 節：

| 項目 | 內容 | 資源 |
|---|---|---|
| 0.14 | 三子網域委派到 Route 53（apps／tcp／node.hwyuan.uk） | `aws_route53_zone.delegated`、`cloudflare_record.ns_delegation` |
| 0.14a | ACM 憑證（DNS 驗證；apps 驗證→Route 53、console 驗證→Cloudflare） | `aws_acm_certificate.this`、`aws_route53_record.acm_validation`、`cloudflare_record.acm_validation`、`aws_acm_certificate_validation.this` |
| 1.7 | 萬用 DNS 與測試應用 | `aws_route53_record.apps_wildcard_alias`、`aws_route53_record.wildcard`／`cloudflare_record.wildcard` |

## 架構（對齊實際已建狀態，docs/WORKPKG-BB.md）

- 父網域 `hwyuan.uk` 由 **Cloudflare** 擔任 authoritative DNS（zone id `9e29dba065c1687ac5da88dca57c0ff2`）。
- `apps`／`tcp`／`node` 三個子網域各自委派到**獨立的 Route 53 public zone**，Cloudflare 父 zone 內以 12 筆 NS 記錄（每子網域 4 筆、TTL 300）完成委派；DNSSEC 為「父簽名、子不簽」的合法委派狀態。
- 這批資源 2026-12-16 由工作包 BB 用 AWS CLI＋Cloudflare API 建立（本模組當時尚未對齊，故 BB 未走 Terraform）。

## 現況與限制

- **未 apply**：本模組只通過 `terraform validate`（`-backend=false`）。
- **Cloudflare API token 已取得**（2026-12-16，存 Secrets Manager `hwyuan/cloudflare-dns-token`，值不入 repo）：以 `TF_VAR_cloudflare_api_token` 環境變數傳入，**不可寫入程式碼或入库檔案**。
- 委派子網域清單、zone id、NS、憑證 ARN 全部記錄於 `docs/WORKPKG-BB.md`。

## import 收編（只寫指令、不執行）

BB 已建的資源收編進本模組 state 的方式（在 `terraform/dns/` 目錄、已完成 `terraform init` 後執行）：

```bash
# Route 53 zones（BB 以 CLI 建立）
terraform import 'aws_route53_zone.delegated["apps"]' Z02622313PJERHS2R12NW
terraform import 'aws_route53_zone.delegated["tcp"]' Z023188618NBGYXDCXUFP
terraform import 'aws_route53_zone.delegated["node"]' Z02644682AXFO1VE8B3Y1

# ACM 憑證（us-east-1，均已 ISSUED）
terraform import 'aws_acm_certificate.this["apps.hwyuan.uk"]' \
  arn:aws:acm:us-east-1:175827184138:certificate/db08fb51-1719-4fd7-a786-e4e0e57ba3df
terraform import 'aws_acm_certificate.this["console.hwyuan.uk"]' \
  arn:aws:acm:us-east-1:175827184138:certificate/6645a6f3-af69-479e-9c27-0afb0f0d2825

# ACM 驗證狀態資源：aws_acm_certificate_validation 不支援 import
# （provider 5.100.0，WORKPKG-GD #3／BL-067），已排除於收編清單；
# apply 時該資源會重新建立（plan 顯示 2 個 create），屬預期行為。
# 收編後請以 terraform plan 確認差異收斂。

# Cloudflare NS 委派記錄（共 12 筆）：record id 需先查詢，再逐筆 import。
# token 經環境變數傳入，勿寫入檔案：
#   curl -s -H "Authorization: Bearer ${CF_TOKEN}" \
#     "https://api.cloudflare.com/client/v4/zones/9e29dba065c1687ac5da88dca57c0ff2/dns_records?type=NS" \
#     | jq -r '.result[] | "\(.name) \(.id)"'
#   terraform import 'cloudflare_record.ns_delegation["apps|0"]' <record-id>
#   （key 格式為 "<子網域>|<NS 索引 0-3>"，共 apps/tcp/node × 4）

# ACM 驗證 CNAME 記錄（如需收編）：位址依 local.acm_validation 的 key，
# 格式 "<憑證主網域>|<驗證記錄名>"，例如：
#   terraform import \
#     'aws_route53_record.acm_validation["apps.hwyuan.uk|_xxxx.apps.hwyuan.uk"]' \
#     Z02622313PJERHS2R12NW__xxxx.apps.hwyuan.uk_CNAME
```

注意：

- import 後先跑 `terraform plan` 確認 diff 為空或僅屬可接受差異，再決定後續操作。
- `aws_route53_record.acm_validation` 的 import id 格式為 `<zone-id>_<record-name>_<record-type>`（【不確定】大小寫與底線細節以 `terraform import` 錯誤訊息／provider 文件為準）。
- 三個委派 zone 目前是空的（無記錄），等 1.5 公網 NLB／1.7 萬用 ALIAS 回填（BB 未解決事項 #4）；console／admin 的 CNAME→ALB 記錄待 ALB 建立後補（BB 未解決事項 #1）。
- ACM 憑證建於 us-east-1；若最終 ALB 不在 us-east-1，需在 ALB 區域另建憑證【不確定：依 0.2 Region 決策】（BB 未解決事項 #2）。

## 使用方式

```bash
cd terraform/dns
terraform init -backend=false
terraform validate

# 預覽（不 apply）：
terraform plan -var-file=terraform.tfvars.example
```

Lab 環境加 `-var='aws_profile=hwyuan'`；Cloudflare token 用 `TF_VAR_cloudflare_api_token` 傳入。

## 檔案

- `versions.tf`：provider 設定（aws ~> 5.0、cloudflare ~> 4.0）
- `variables.tf`：輸入變數（parent_domain、delegated_subdomains、acm_certificates、wildcard_records、apps_wildcard_alias）
- `main.tf`：資源定義
- `outputs.tf`：zone ID／NS、憑證 ARN、驗證 CNAME、萬用 FQDN
- `terraform.tfvars.example`：範例（不含任何金鑰；已填入實際網域與 zone id）