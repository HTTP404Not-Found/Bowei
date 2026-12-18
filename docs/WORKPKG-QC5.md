# WORKPKG-QC5 — 新帳號重建全流程 runbook（2026-12-19）

## 任務

寫一份「新 AWS 帳號重建全流程」runbook（含人手步驟），並上傳 GitHub。
使用者指定人手章節：tfvars 重建（15 項必改）、Cloudflare DNS 委派、Cognito 設定、ACM 等待。

## 產出

| 檔案 | 狀態 |
|---|---|
| `docs/NEW-ACCOUNT-REBUILD-RUNBOOK.md` | 新增（179 行，繁中） |
| `REBUILD.md` | 頂部加指向 runbook 的一行 |
| `docs/WORKPKG-QC5.md` | 本檔 |

## Runbook 內容（§0–§11）

- §0 總覽：估時 7–8h 樂觀／16–22h 一般（引 QH2）＋階段順序圖；標明瓶颈在人手／憑證／委派非 EC2。
- §1 前置：新帳號、IAM、region（ACM 固定 us-east-1）、工具、Cloudflare 權限、Lab 降級差異提醒。
- §2 **tfvars 15 項必改**：表格（變數｜說明｜在哪裡改｜示例／注意），逐項取自 REBUILD §7；附「terraform plan 覆核＝漏項檢查器」方法。
- §3 terraform apply 順序：state bucket → lab（共享）→ ca-iam → dns → rke2-ccm → 叢集（control→worker）。
- §4 EC2→RKE2：userdata 模板、SSM token 發布／拉取兩腳本、token 過期重跑、60GB gp3、kubeconfig、6/6 Ready 驗收。
- §5 **Cloudflare DNS 委派**：3 子 zone（apps／tcp／node）逐步——建 Route53 zone → 取 4 組 NS → Cloudflare 加 12 筆 NS（TTL 300）→ dig 驗證 → DNSSEC 注意。
- §6 **ACM**：申請（apps＋wildcard、console＋admin）→ DNS 驗證 CNAME（委派 zone 寫 Route53、父網域寫 Cloudflare proxied=false）→ 等 ISSUED（**數分–數小時【不確定】**）→ 失敗點自查。
- §7 **Cognito**：租戶池（public client、SRP+PKCE、domain、lambda trigger）＋營運者池（MFA ON、secret client、ALB callback URL）；backend／frontend env 對照；OIDC discovery 驗證。
- §8 平台安裝：CLUSTER-PLATFORM-INSTALL 一輪（含 metrics-server bug、Kyverno server-side、ArgoCD namespace overlay）→ bootstrap placeholder 替換 → gitops。
- §9 鏡像 build／push → gitops digest 回填。
- §10 驗證 checklist（10 項）。
- §11 常見坑 12 條（Lab 降級、AMI per region、tfvars 漏項、token 過期、ACM 區域、Cloudflare proxy、DNSSEC 等）。

## 素材來源

`.upload-bowei/REBUILD.md` §3/§4/§7、`docs/INSTALL.md`、`docs/WORKPKG-QH2-rebuild-estimate.md`、
`lab/CLUSTER-PLATFORM-INSTALL.md`、`lab/DNS-CLOUDFLARE.md`、`lab/rke2-token-{publish,ssm}.sh`、
`lab/COGNITO-{TEST,OPERATOR}.md`、`hwyuan-infra/terraform/dns/terraform.tfvars.example`。

## 鐵律遵守

- 不含任何金鑰／token／密碼明文（RKE2 token、Grafana 密碼、Cloudflare token 均只寫路徑與流程）。
- 不確定處標【不確定】：ACM 簽發時間、正式帳號路徑實跑、憑證與 LB 同區細節。
- 未驗證步驟標「待確認」；無捏造。
