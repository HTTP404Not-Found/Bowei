# WORKPKG-EJ — 0.14／0.14a Terraform import 收編腳本（只寫不執行）

日期：2026-12-16｜狀態：完成（新增 `hwyuan-infra/terraform/dns/import.sh`＋本文件；**未執行任何 terraform import／plan／AWS 寫入**）

## 結論

1. **交付 `terraform/dns/import.sh`（可執行 bash 腳本）**：照 WORKPKG-AP 的 import 指令清單，為 3 個 Route 53 zone＋2 張 ACM 憑證（含 `aws_acm_certificate_validation` 驗證狀態資源，共 7 條指令）產生收編指令。
2. **Zone ID／ACM ARN 不手抄**：腳本直接解析 `docs/WORKPKG-BB.md` 的表格（zone 表取 `Z…` ID、ACM 表取 `arn:aws:acm:…`），並驗證解析數量（zone 必須 3、憑證必須 2），避免與 BB 實際值漂移；解析結果與 AP／README 已記載的值逐條比對一致。
3. **預設 DRY-RUN**：不加參數只印出指令，不調用 terraform；實際執行需明示 `--execute`，且腳本會前檢 `terraform` 指令存在、`.terraform/` 已 init、tfvars 以 `terraform.tfvars.example` 傳入。
4. **不含任何金鑰**：Cloudflare token 僅經 `TF_VAR_cloudflare_api_token` 環境變數（腳本註解提示自 Secrets Manager `hwyuan/cloudflare-dns-token` 讀取），repo 內無敏感值。
5. **範圍外（刻意不納入腳本）**：Cloudflare 12 筆 NS 委派記錄與 ACM 驗證 CNAME 記錄——前者 record id 需執行期查 Cloudflare API、後者 key 含驗證記錄名，均非 BB 文件表格可直接解析；維持 README 手動指引。

## 證據

| 驗收項 | 結果 |
|---|---|
| `bash -n import.sh` | 通過（exit 0） |
| `./import.sh`（dry-run 實測） | 通過：印出 7 條指令，zone ×3＋憑證 ×2＋驗證狀態 ×2 |
| 解析值比對 | `Z02622313PJERHS2R12NW`／`Z023188618NBGYXDCXUFP`／`Z02644682AXFO1VE8B3Y1` 與兩張 ARN（`db08fb51-…`、`6645a6f3-…`）與 WORKPKG-BB.md、WORKPKG-AP.md、`dns/README.md` 三處記載一致 |
| 資源位址對齊 | `aws_route53_zone.delegated["apps|tcp|node"]`、`aws_acm_certificate.this["apps.hwyuan.uk|console.hwyuan.uk"]`、`aws_acm_certificate_validation.this[…]` 與 `dns/main.tf` for_each key 一致 |
| 未執行保證 | dry-run 模式全程未呼叫 terraform、未 touching AWS；`--execute` 路徑僅寫入腳本、未觸發 |

Dry-run 輸出摘要（完整 7 條）：

```
[DRY-RUN] terraform import 'aws_route53_zone.delegated["apps"]' Z02622313PJERHS2R12NW
[DRY-RUN] terraform import 'aws_route53_zone.delegated["tcp"]' Z023188618NBGYXDCXUFP
[DRY-RUN] terraform import 'aws_route53_zone.delegated["node"]' Z02644682AXFO1VE8B3Y1
[DRY-RUN] terraform import 'aws_acm_certificate.this["apps.hwyuan.uk"]' arn:aws:acm:us-east-1:175827184138:certificate/db08fb51-…
[DRY-RUN] terraform import 'aws_acm_certificate_validation.this["apps.hwyuan.uk"]' arn:aws:acm:us-east-1:…db08fb51-…
[DRY-RUN] terraform import 'aws_acm_certificate.this["console.hwyuan.uk"]' arn:aws:acm:us-east-1:175827184138:certificate/6645a6f3-…
[DRY-RUN] terraform import 'aws_acm_certificate_validation.this["console.hwyuan.uk"]' arn:aws:acm:us-east-1:…6645a6f3-…
```

## 使用方式（給後續執行者）

```bash
cd hwyuan-infra/terraform/dns
terraform init                      # 若尚未 init
export TF_VAR_cloudflare_api_token=…  # 自 Secrets Manager 讀取，勿寫入檔案
./import.sh                         # 先 dry-run 確認指令
./import.sh --execute               # 實際收編（7 條 import）
terraform plan -var-file=terraform.tfvars.example   # 確認 diff
```

## 未解決事項

1. **import 後首次 plan 是否完全乾淨**（承 AP 未解決事項 #1）【不確定】：BB 建的 zone 無 tags（模組會加 `Subdomain` tag→plan 會顯示 tag 新增）；NS 記錄順序可能與 `name_servers` 輸出順序不同。需實際 import＋plan 確認，本包不執行。
2. **`aws_acm_certificate_validation` 收編的可行性**【不確定】：該資源 import id＝憑證 ARN（README 已載），但 `validation_record_fqdns` 為 computed，import 後 plan 可能顯示差異；以實測為準。
3. **Cloudflare NS 委派 12 筆＋ACM 驗證 CNAME 未納入腳本**：record id 需執行期查 CF API（token 經環境變數），指令範例維持在 `dns/README.md`「import 收編」一節。
4. **execute 模式以 `eval` 展開指令字串**：資源位址含引號（`["apps"]`），指令來源為腳本自行組出（非外部輸入），無注入面；若未來改從外部檔案讀指令需重新評估。
5. **Learner Lab 期限**（承 BB 未解決事項 #5）：收編進 state 的資源仍在 Lab 帳號內，labs 重置會一併消失。
6. **憑證區域**（承 BB 未解決事項 #2）：兩張憑證在 us-east-1；若最終 ALB 不在 us-east-1，收編後仍需在 ALB 區域另建憑證，import 不解決此問題。
