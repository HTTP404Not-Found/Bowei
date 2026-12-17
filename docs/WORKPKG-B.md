# WORKPKG-B 實測報告：DNS／TLS／網域

> 工作包 B（`docs/WORK-BREAKDOWN-REMAIN.md` B 節：0.14 Cloudflare 委派、0.14a ACM、1.7 萬用 DNS）
> 執行日期：2026-12-16（Asia/Taipei）
> 交付物：`hwyuan-infra/terraform/dns/`（新目錄，未動既有模組）＋本報告。只寫程式碼未 apply（Route 53／ACM 小測試除外，見下）。

## 一、AWS 可行性實測（Lab 帳號）

使用 `~/.aws/credentials` 的 **`hwyuan` profile**（assumed-role `voclabs/...@live.asia.edu.tw`，account `175827184138`）。注意：`default` profile 無效（InvalidClientTokenId）、`lab` profile token 已過期；`hwyuan` 與 `academy` 均有效。

### 1. Route 53 `create-hosted-zone` → ✅ 成功

```
zone: btest-efb417c3.hwyuan-lab.example.com（測試用隨機子網域）
Id: /hostedzone/Z0639021IC6A4YPU5MS1
ChangeInfo: /change/C05386283A1QIHATH9RUB（PENDING → 已於同日刪除）
```

**結論：Lab 帳號可以建 public hosted zone**（WORK-BREAKDOWN-REMAIN.md B 節標示的「不確定」变數解除）。 SCP 未阻擋 `route53:CreateHostedZone`。測試 zone 已 `delete-hosted-zone` 清理，`list-hosted-zones` 確認無殘留。

### 2. ACM `request-certificate`（DNS 驗證、us-east-1） → ✅ 成功

```
domain: btest-<random>.hwyuan-lab.example.com
CertificateArn: arn:aws:acm:us-east-1:175827184138:certificate/4ada44e9-448b-4bab-9a57-ee067d5ffde6
```

**結論：Lab 帳號可以申請 ACM 憑證**（0.14a 無权限阻塞）。測試憑證已 `delete-certificate` 清理。

### 3. 踩坑記錄

- ACM `--idempotency-token` 只接受 `\w+`（英數字），含 `-` 會報 ValidationException。Terraform 內建 idempotency 處理，不影響模組。
- ACM 憑證必須建於 **us-east-1**（模組已固定）。

## 二、Cloudflare（0.14）— 阻塞中

- 本機**無 Cloudflare API token**（搜尋 `.env`、環境變數、repo 均無）。provider 程式碼已就緒，token 取得後以 `TF_VAR_cloudflare_api_token` 傳入即可解鎖，**token 不入庫**。
- 委派設計：模組支援兩種模式 —
  1. Cloudflare 為 authoritative（現況）：`manage_route53_zone=false`，ACM 驗證記錄與萬用記錄寫進 Cloudflare；
  2. 改委派 Route 53：`manage_route53_zone=true`，output `route53_name_servers` 交给 Registrar 換 NS，或在 Cloudflare zone 內建 `dns` 子網域 NS 記錄指向 Route 53。

## 三、交付模組 `terraform/dns/`

| 檔案 | 內容 |
|---|---|
| `versions.tf` | aws ~> 5.0、cloudflare ~> 4.0 provider；us-east-1；S3 backend 註解預留 |
| `variables.tf` | domain、acm_domain_names、wildcard_records、cf token（sensitive）、aws_profile 等 |
| `main.tf` | Route 53 zone、Cloudflare 委派 NS、ACM＋DNS 驗證記錄（Route 53 或 Cloudflare 二選一自動寫入）、萬用記錄 |
| `outputs.tf` | zone id、name servers、憑證 ARN、驗證 CNAME、萬用 FQDN |
| `README.md` | 使用方式、委派架構選擇、限制說明 |
| `terraform.tfvars.example` | 範例（無金鑰） |

驗證結果：

```
$ terraform init -backend=false   # OK（provider 下載成功）
$ terraform validate              # Success! The configuration is valid.
```

設計要点：Cloudflare token 留空時所有 CF 資源自動略過（`nonsensitive()` 轉 bool 避免敏感值流入 `for_each` key），純 Route 53＋ACM 路徑可先行 apply。

## 四、結論與後續

- **B 節三項解除兩項阻塞**：Route 53 zone（1.7 基礎）與 ACM（0.14a）在 Lab 均可行，實測通過。
- **仍阻塞**：Cloudflare API token（0.14 的委派記錄與 Cloudflare 側萬用記錄需 token 後才能 plan/apply）。
- **未 apply**：依任務限制只 validate；正式 apply 前需先定 domain_name（example.com 佔位）。
- 1.7「測試應用」依賴 0.14 完成後，於 cluster 部署對應 ingress（屬工作包 C/E 範疇）。
