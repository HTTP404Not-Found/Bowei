# WORKPKG-AP — infra 收尾 B（dns 三 zone 對齊、0.20a Image Builder、0.18／0.17／0.19a 設計、0.11／0.12 對照）

日期：2026-12-16｜狀態：完成（只改程式碼＋文件，全部 `terraform validate` 通過；**未執行任何 apply／plan／AWS 寫入**）

## 結論

1. **dns 模組已對齊工作包 BB 實際建立的狀態**：從單一根網域 zone 改為「Cloudflare 父網域＋`delegated_subdomains`（apps／tcp／node）各自 Route 53 public zone＋CF NS 委派＋多張 ACM 憑證驗證分流」；BB 已建資源的 `terraform import` 收編指令寫入 `terraform/dns/README.md`（只寫指令、不執行）。
2. **0.20a 新模組 `terraform/modules/image-builder/`**：EC2 Image Builder 管線（Ubuntu 24.04 parent image＋RKE2／airgap images／ecr-credential-provider 三 component＋漏洞掃描 pipeline＋AMI id 寫入 SSM 參數供 Launch Template 以參數選 AMI）。
3. **0.18／0.17／0.19a 設計段**：`modules/cognito/README.md`（Google 聯合登入＋營運者池，只寫設計不寫程式）、`modules/rds/README.md`＋新增 4 個參數化變數（Multi-AZ 相關）、`modules/sns/README.md`（訂閱確認／送達驗證流程）。
4. **0.11／0.12 對照清單**：見本文下方；`modules/network/` 既有資源逐條對應 DoD。
5. **驗收**：13 個目录（dns、lab、lab-cluster、modules×10）`terraform init -backend=false && terraform validate && terraform fmt -check` 全過。

## 證據（validate／fmt 實測）

| 目录 | validate | fmt -check |
|---|---|---|
| terraform/dns | Success! The configuration is valid. | OK |
| terraform/lab | Success | OK |
| terraform/lab-cluster | Success | OK |
| modules/network | Success | OK |
| modules/rds | Success | OK |
| modules/sns | Success | OK |
| modules/cognito | Success | OK |
| modules/image-builder（新） | Success | OK |
| modules/ecr／eventbridge／guardduty／dedicated-node／s3 | Success | OK |

撰寫過程修正兩處 schema 錯誤（`instance_metadata_options` 不支援 `http_endpoint`；pipeline `schedule` 無 `schedule_description` 屬性），均以 provider schema 實測為準修正後重跑通過。

---

## 步驟 1：dns 模組三子網域委派對齊（0.14／0.14a）

來源真相：`docs/WORKPKG-BB.md`（2026-12-16 由 BB 用 AWS CLI＋Cloudflare API 建立）。

| 資源 | BB 實際值 | terraform/dns 對應 |
|---|---|---|
| Route 53 zone `apps.hwyuan.uk` | `Z02622313PJERHS2R12NW` | `aws_route53_zone.delegated["apps"]` |
| Route 53 zone `tcp.hwyuan.uk` | `Z023188618NBGYXDCXUFP` | `aws_route53_zone.delegated["tcp"]` |
| Route 53 zone `node.hwyuan.uk` | `Z02644682AXFO1VE8B3Y1` | `aws_route53_zone.delegated["node"]` |
| Cloudflare 父 zone `hwyuan.uk` | `9e29dba065c1687ac5da88dca57c0ff2`（12 筆 NS 委派記錄，TTL 300） | `cloudflare_record.ns_delegation`（for_each 每子網域 4 筆） |
| ACM apps（ISSUED） | `arn:aws:acm:us-east-1:175827184138:certificate/db08fb51-1719-4fd7-a786-e4e0e57ba3df` | `aws_acm_certificate.this["apps.hwyuan.uk"]`（`validation_subdomain="apps"`→驗證 CNAME 寫入 Route 53 apps zone） |
| ACM console（ISSUED） | `arn:aws:acm:us-east-1:175827184138:certificate/6645a6f3-af69-479e-9c27-0afb0f0d2825` | `aws_acm_certificate.this["console.hwyuan.uk"]`（`validation_subdomain=null`→驗證 CNAME 寫入 Cloudflare 父 zone） |

改動檔案：`dns/main.tf`（178 行）、`dns/variables.tf`（90 行）、`dns/outputs.tf`（44 行）、`dns/terraform.tfvars.example`（38 行，不含任何金鑰；token 用 `TF_VAR_cloudflare_api_token` 環境變數傳入）、`dns/README.md`（86 行）。

設計要點：
- `local.cf_enabled = nonsensitive(token != "") || cf_zone_id != ""`——敏感值只轉 bool，不流入 for_each key。
- `cf_zone_id`／`cloudflare_api_token` 留空時所有 Cloudflare 資源略過（模組可在無 token 環境 validate）。
- 萬用記錄（1.7）分流：`zone_subdomain` 有值→Route 53 委派 zone（如 `*.apps` ALIAS→NLB）；null→Cloudflare 父網域。
- `apps_wildcard_alias` 待 1.5 NLB 產出後回填（`terraform.tfvars.example` 已留註解示例）。

### import 收編指令（只寫不執行；完整清單在 `dns/README.md`）

```bash
# Route 53 三 zone（BB 已建）
terraform import 'aws_route53_zone.delegated["apps"]' Z02622313PJERHS2R12NW
terraform import 'aws_route53_zone.delegated["tcp"]'  Z023188618NBGYXDCXUFP
terraform import 'aws_route53_zone.delegated["node"]' Z02644682AXFO1VE8B3Y1

# Cloudflare NS 委派（12 筆，resource id＝CF record id，需先查）
# terraform import 'cloudflare_record.ns_delegation["apps|0"]' <cf-record-id>  # ×12

# ACM 憑證（两张 ISSUED）
terraform import 'aws_acm_certificate.this["apps.hwyuan.uk"]' \
  arn:aws:acm:us-east-1:175827184138:certificate/db08fb51-1719-4fd7-a786-e4e0e57ba3df
terraform import 'aws_acm_certificate.this["console.hwyuan.uk"]' \
  arn:aws:acm:us-east-1:175827184138:certificate/6645a6f3-af69-479e-9c27-0afb0f0d2825
# ACM 驗證記錄（route53/cloudflare）與 acm_certificate_validation 收編方式同 README
```

注意：收編前需先 `terraform plan -generate-config-out` 或手動核对屬性漂移（BB 建的 zone 无 tags、NS 记录顺序可能与 name_servers 输出顺序不同→import 后 plan 应显示 no changes 或仅顺序性差异，需实测确认）。【不確定】import 后首次 plan 是否完全干净。

---

## 步驟 2：0.20a EC2 Image Builder AMI 管線（新模組）

`terraform/modules/image-builder/`：`versions.tf`（aws ~> 5.0）、`variables.tf`、`main.tf`、`README.md`。

| DoD（tasks.md 行 74） | 實作 |
|---|---|
| Ubuntu 24.04 Linux AMI | `data.aws_ssm_parameter.parent_image`（Canonical 官方 SSM 路徑，可參數化） |
| 內含鎖定版 RKE2 | component `install-rke2`：`${rke2_download_base_url}/${rke2_version}/rke2.linux-amd64.tar.gz`→`/usr/local/bin/rke2`；版本由 `var.rke2_version` 锁定 |
| airgap 映像 tarball | component `airgap-images`：`rke2-images-amd64.tar.zst`→`/opt/rke2-airgap/` |
| ecr-credential-provider 放 RKE2 預設目錄 | component `ecr-provider`：→`var.ecr_provider_bin_dir`（預設 `/var/lib/rancher/credentialprovider/bin`）；來源 URL 必填变数，【不確定】awslabs 無公版獨立二進位（官方 EKS AMI 從內部 S3 取），正式環境前需確認来源＋sha256 |
| 每次建置跑漏洞掃描 | `image_scanning_configuration { image_scanning_enabled = var.enable_image_scanning }`（預設 true）；【不確定】Learner Lab 是否允许 scanning linked role |
| 產生版本號 | component/recipe `version` 固定、pipeline 每次建置自动递增 image build version；AMI 名称含 `{{ imagebuilder:buildDate }}` |
| Launch Template 以參數選 AMI | `aws_imagebuilder_distribution_configuration` 把最新 AMI id 写入 SSM 参数 `var.ssm_parameter_name`（預設 `/hwyuan/rke2-ami/latest-ami-id`）；消费端＝`lab-cluster/main.tf` 的 `var.ami_id`（接法见模块 README） |

Learner Lab 限制：不能建 IAM role→`var.instance_profile_name` 必填、指向既有 role（模块 README 已注明）。**未 apply。**

---

## 步驟 3：0.18 Cognito 設計段（`modules/cognito/README.md`，只寫設計不寫程式）

- **Google 聯合登入（租戶池，tasks.md 標 `[待確認]`）**：`aws_cognito_identity_provider`（provider_type=Google、attribute_mapping email/name/username=sub）；OAuth client 建於 Google Cloud Console，redirect URI＝Cognito hosted UI `/oauth2/idpresponse`；client secret 属敏感值→`TF_VAR_` 或 Secrets Manager 带入，不入代码库；【不確定】是否限定 Google Workspace（`hd` claim）。
- **console.hwyuan.uk callback**：ALB→portal `/oauth2/callback`（实际路径以 portal 工作包为准）。
- **營運者池**：独立第二 pool（`hwyuan-operators`）；不开放自行注册＝`admin_create_user_config { allow_admin_create_user_only = true }`；强制 MFA＝`mfa_configuration = "ON"`＋`software_token_mfa_configuration`（TOTP，不设 SMS）；App client＝`generate_secret = true`＋`allowed_oauth_flows = ["code"]`＋explicit flows 加 `ALLOW_USER_PASSWORD_AUTH`；callback＝`https://admin.hwyuan.uk/oauth2/idpresponse`（与〈介面定義 8〉#9 traefik-admin 8443 一致）。
- 未實作待办（README 已列）：identity provider 实作、运营者池参数化（现 hardcode `generate_secret = false` 供租户）、`aws_cognito_user_pool_domain`（自定义域名需 0.14a ACM，已建）。

## 步驟 4：0.17 RDS／0.19a SNS／0.11／0.12 對照

### 0.17 RDS（`modules/rds/README.md`＋main.tf 新增 4 變數）

新增参数化：`backup_window`、`maintenance_window`、`deletion_protection`（預設 false）、`final_snapshot_identifier`（null→`skip_final_snapshot = true`，与 Lab 现况一致）。既有 `multi_az`（預設 false＝Lab；正式環境 true）、`manage_master_user_password`（預設 true＝Secrets Manager）、`storage_type`（gp2/gp3 validation）。README 含 Multi-AZ 设计段：failover 行为（DNS endpoint 不变、60–120 秒中断）、正式环境建议参数组合、费用约双倍。消费端 `lab/main.tf:157` `multi_az = false` 不受影响（新变数均有安全预设）。

### 0.19a SNS（`modules/sns/README.md`）

- 两主题：以 `name` 变数实例化两次（`platform-alerts`、`abuse-alerts`）。
- Email 订阅确认：建立后 `PendingConfirmation`，Terraform 无法自动确认（AWS 限制）；验证指令 `aws sns list-subscriptions-by-topic`（确认前后各跑一次）。
- 送达验证：`aws sns publish` 测试信→人工确认＋CloudWatch `AWS/SNS` 指标（`NumberOfNotificationsFailed` 应为 0）；abuse-alerts 另跑假事件格式确认下游解析。【不確定】SNS delivery status logging 需额外开通，本包不纳入。

### 0.11 VPC（DoD：tasks.md 行 48；对 `modules/network/main.tf`）

| DoD 条目 | 对应 | 状态 |
|---|---|---|
| 3 AZ 公有子网（只放 NLB、ALB、NAT）／私有子网 | `aws_subnet.public`／`aws_subnet.private`（各 3 AZ） | ✅ |
| 专属节点私有子网（独立 NACL） | `aws_subnet.dedicated`＋`aws_network_acl.dedicated`（deny 22、deny RDS CIDR） | ✅ |
| NAT ×3 | `aws_nat_gateway.this`×AZ＋`aws_eip.nat`×AZ | ✅ |
| 任何 EC2 不配公开 IP（LT 关闭 AssociatePublicIpAddress） | 所有子网 `map_public_ip_on_launch = false`；`modules/dedicated-node` LT 显式 `associate_public_ip_address = false`（main.tf:55-56） | ✅（dedicated-node） |
| VPC Flow Logs 到 S3 | `aws_flow_log.this`（ALL traffic→`var.flow_log_bucket`） | ✅ |
| destroy 后完整重建 | 全资源 TF 管理、无手工依赖；Learner Lab 重置本身会清空资源（与 BB 未解决事项 #5 同） | ✅（设计层面） |

⚠️ 缺口：`lab-cluster/` 的 control／worker Launch Template **未显式**设 `network_interfaces { associate_public_ip_address = false }`（现依赖私有子网＋internal NLB 不配公开 IP）。本工作包范围不含 `lab-cluster/`，列入未解决事项。

### 0.12 VPC endpoints（DoD：tasks.md 行 50）

| DoD 条目 | 对应（`aws_vpc_endpoint.interface`，main.tf:285） | 状态 |
|---|---|---|
| S3 gateway | `aws_vpc_endpoint.s3`（Gateway，main.tf:233） | ✅ |
| ECR api／dkr | `ecr.api`、`ecr.dkr` | ✅ |
| STS | `sts` | ✅ |
| SSM | `ssm`（另有 `ssmmessages`） | ✅ |
| Secrets Manager | `secretsmanager` | ✅ |
| EC2 | `ec2` | ✅ |
| GuardDuty | `guardduty` | ✅ |
| ［费用待估］ | 9 个 interface endpoint×AZ  hourly 费用未估；【不確定】正式环境需按 0.19 成本表补估 | ⚠️ 待估 |

---

## 未解決事項

1. **dns import 后首次 plan 是否完全干净**【不確定】：BB 建的资源无 tags、CF NS 记录顺序可能与模块 name_servers 输出顺序不同；需实际 import＋plan 验证（本包不执行）。
2. **`lab-cluster/` Launch Template 未显式关闭 AssociatePublicIpAddress**：范围外，建议后续工作包补 `network_interfaces` 区块（0.11 DoD 字面要求）。
3. **ecr-credential-provider 官方来源**【不確定】：awslabs 无公版独立二进制；需确认社群 fork 或自建，并加 sha256 验证。
4. **Image Builder scanning／instance profile**：Learner Lab 是否允许 scanning linked role 与可用 IAM role【不確定】；不可用时 `enable_image_scanning = false` 并记录差异。
5. **0.12 interface endpoint 费用待估**（DoD 自身标注）。
6. **0.18 Google 联合登入 `[待確認]`**：需使用者拍板（含是否限定 Workspace `hd`）。
7. **ALB 区域未决（0.2 Region 决策）**：影响 0.14a 凭证区域匹配与 image-builder `distribution_region`（现预設 us-west-2）。
8. **0.20 DoD 的 hop limit 1** vs 现有代码 `http_put_response_hop_limit = 2`（lab-cluster control/worker/dedicated-node 三处＋同档註解写 hop limit 1）：不一致，修改前需使用者确认；本包 image-builder 的 hop limit 是 builder instance 自身设定（預設 2），与节点 LT 不同物件。
9. **modules/*/.terraform 内 provider 版本混用**（6.75.0 vs lab/guardduty 的 5.100.0）：新 image-builder 模块 pin `~> 5.0` 与 dns 一致；其余模块未动。
10. **Cloudflare token**：存 Secrets Manager `hwyuan/cloudflare-dns-token`（us-west-2）；dns 模块只经环境变数传入，repo 内无金钥（符合全域规则）。