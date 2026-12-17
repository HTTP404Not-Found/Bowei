# WORKPKG-UA1 — hwyuan-infra terraform（A）：0.11／0.12／0.13／0.14／0.14a／0.15／0.16／0.18／0.20a

- 日期：2026-12-17（Asia/Taipei）
- 範圍：只動 `hwyuan-infra/**`；STATUS-MATRIX.md（v12）未改（依規則）
- 環境：Learner Lab account `175827184138`、`AWS_PROFILE=hwyuan`（凭证有效，未需 awslab-sync）、terraform v1.17.3、cloudflare provider v4.52.11、aws provider v5.100.0
- 規則遵守：不刪不搬檔、不改矩陣、不寫金鑰（Cloudflare token 僅經環境變數、只在記憶體中）

## 總覽（v12「部分」→ 現況）

| 列 | v12 殘項 | 本次結果 |
|---|---|---|
| 0.11 VPC | 未 apply、與 BB 實測值代碼層對照 | plan probe 通過（46 add／0 err）；修 1 個 plan 阶段错误（flow log ARN） |
| 0.12 VPC endpoints | 費用待估 | **費用估算完成**（README 新增章節，固定 ≈ $295.65/月） |
| 0.13 SG／NACL | 未套用 | 對照表已在（README）；plan probe 通過；套用屬正式環境、Lab 用 default VPC |
| 0.14 Cloudflare 委派 | CF provider＋token 阻塞 | **已完成收編**：import.sh 修正後 14/14 筆 CF record 入 state；plan 收斂為 2 add／20 change（純元数据）／0 destroy |
| 0.14a ACM | 依賴 0.14 | **已完成收編**：2 張 ISSUED 憑證＋3 zone＋apps 驗證 CNAME 入 state；forced replacement 已消除 |
| 0.15 ECR | 8 rules＋template 未完成 | **plan 證據**：7 pull-through rules＋6 creation templates 可評估（50 add）；第 8 條 azurecr 由 var 控制（Lab 無 Azure upstream） |
| 0.16 S3 | 三桶未收編 | **待處理（SCP 硬阻）**：parent bucket import 遭 explicit deny；程式碼對齊完成、backend 啟用；9 筆子資源收編後已回滾（見下） |
| 0.18 Cognito | Google 聯合登入＋營運者池 | 營運者池 **plan 證據**（+2 資源，MFA／admin-only／secret／oauth 已代碼化）；Google 聯合登入模組無 identity provider 資源、未做（維持矩陣記載） |
| 0.20a Image Builder | validate＋fmt、未 apply | **plan probe 通過**（7 add／0 err）；修 1 個 plan 阶段错误（data_type 大小写） |

## 一、DNS／ACM（0.14、0.14a）

1. **`dns/import.sh` 修正**：Cloudflare provider import ID 格式为「zoneID/recordID」，原脚本只传 record ID → 14/14 失败；改为 `${CF_ZONE_ID}/${rid}` 后 **14/14 收编成功**（state serial 5→20）。
2. **`dns/main.tf` 修正（真 drift 根因）**：`cloudflare_record.acm_validation.name` 原本带完整 FQDN（含尾点），与已收编 state 的相对名称不符 → plan 出现 forced replacement。改为 `trimsuffix(trimsuffix(name, "."), ".${var.parent_domain}")`；Route53 侧 `aws_route53_record` 仍用 FQDN（API 需求），不动。
3. **收編 Route53 驗證 CNAME**：`aws_route53_record.acm_validation["apps.hwyuan.uk|apps.hwyuan.uk"]` import 成功（apps 憑證 `_975f8eac…` CNAME）。
4. **最終 plan**（`/var-file=terraform.tfvars.example`＋token 经环境变数）：**2 add／20 change／0 destroy、0 replacement**。2 add 为 `aws_acm_certificate_validation`（×2，资源本身不支持 import，WORKPKG-HG／BL-067 已知排除项）；20 change 全为元数据回填（tags、comments、CF record content 由 API 回填 null→值），无云端变更。
5. **未做 write apply**：避免对生产 DNS metadata 与 ACM 验证流程产生非必要写入；已用 `apply -refresh-only` 把 state 刷新到位。

## 二、S3（0.16）——標「待處理」

1. **程式碼對齊 Lab 實測**（`lab/main.tf`）：三 instance（`s3_etcd_snapshot`／`s3_loki`／`s3_irsa_oidc`）加 `sse_algorithm = "AES256"`（对齐 WORKPKG-JH 2026-12-16 CLI 建桶实测，消除模块默认 `aws:kms` 的 encryption drift）；`s3_irsa_oidc` 另设 `enable_public_oidc_discovery = false`（实测桶无公开 policy、PAB 四项全锁）。`lab/variables.tf`：`enable_irsa_oidc_bucket` default 改 `true`（桶实际存在）。
2. **`lab/versions.tf` 正式启用 S3 backend**：bucket `hwyuan-tfstate-175827184138`、key `hwyuan/lab/terraform.tfstate`、region 写死 `us-west-2`、`use_lockfile = true`、`encrypt = true`（Terraform ≥1.10；实际 v1.17.3）。init 实测成功（取锁／放锁正常）。
3. **收編嘗試與阻因**：14 笔 import 中 9 笔子资源（versioning／SSE／PAB ×3 桶）成功；但 **parent `aws_s3_bucket.this` import 失败**：
   - `s3:GetBucketObjectLockConfiguration … AccessDenied … explicit deny in a service control policy: arn:aws:organizations::669415982870:policy/o-j299z53bua/service_control_policy/p-awg7ez17`
   - provider v5.100 的 `aws_s3_bucket` import Read 必呼叫该 API → Lab SCP 硬阻（与 0.19 `iam:CreateRole` 被拒同类的 Lab 限制）。
4. **回滾**：9 笔子资源 import 已 `terraform state rm`（state 现为空）。理由：只有子资源、没有 parent 的 state 会让后续 plan 不一致（parent 显示为 create、子资源引用 unknown ID），比空 state 更糟。
5. **附带发现（供重试时用）**：lifecycle 资源带 `count`，import 位址应为 `module.s3_*[0].aws_s3_bucket_lifecycle_configuration.this[0]`（原脚本漏 `[0]` → "Configuration for import target does not exist"）。etcd／loki 的 lifecycle 实测存在（Expiration 30／90 天）。
6. **重试程序（SCP 解除后）**：先 import 三颗 parent bucket（`module.s3_etcd_snapshot[0].aws_s3_bucket.this` ← `hwyuan-etcd-snapshot`，loki／irsa 同式），再收编子资源与 lifecycle（用 `[0]` 位址）。

## 三、network（0.11／0.12／0.13）

1. **修正 `modules/network/main.tf`**：`aws_flow_log.this.log_destination` 原直接传 bucket 名称 → plan 报 "invalid ARN"（`log_destination_type = "s3"` 时 provider 要求完整 ARN）。改为 `arn:aws:s3:::${var.flow_log_bucket}`（var 契约仍为 bucket 名称）。
2. **plan probe**：`-var name_prefix=ua1probe -var flow_log_bucket=hwyuan-lab-flowlogs-probe` → **Plan: 46 to add, 0 to change, 0 to destroy（rc=0）**，含 9 interface endpoints＋1 S3 gateway endpoint＋NAT×3＋Flow Logs＋dedicated NACL＋SG 逐条规则。probe 用假 prefix／bucket 名，仅评估、未创建任何资源。
3. **0.12 费用估算（README 新增章节）**：界面 endpoint $0.01/小时/endpoint/AZ × 27 endpoint-AZ × 730h = **$197.10/月**；S3 gateway 免费；NAT×3 = **$98.55/月**；固定合计 **≈ $295.65/月**＋变动（数据处理 $0.01/GB、NAT $0.045/GB）；节流选项 `enable_vpc_endpoints = false`（省 ≈ $197/月）。
4. 0.13 对照表（〈介面定义 8〉13 列＋3 备注）已在 README；套用属正式环境动作，Lab 用 default VPC、不引用本模块（与 `lab/main.tf` 标头一致）。

## 四、ECR（0.15）

- **plan 证据**（lab 根、空 state）：默认 37 add；`enable_ecr_pull_through=true` → 44 add（+7 条固定上游规则：dockerhub／ghcr／quay／ecr-public／k8s／gitlab／chainguard）；再加 `enable_ecr_creation_template=true` → **50 add（7 rules＋6 templates：platform／charts／platform-helpers／rke2-system／mirror-public／tenants）**，rc=0。
- 第 8 条 azurecr 由 `var.azure_cr_registry_host` 控制（预设空＝不建）；Lab 无 Azure upstream，属预期。
- Lab 实存 2 个 ECR repo（MUTABLE、AES256、scanOnPush）与 WORKPKG-A 对齐纪录一致；apply 会与实存资源冲突，属「Learner Lab 不 apply」范围。

## 五、Cognito（0.18）

- **plan 证据**：`enable_operator_pool=true` → 39 add（+2：`module.cognito_operators[0].aws_cognito_user_pool.this`＋`aws_cognito_user_pool_client.this`），rc=0。
- 营运者池参数已代码化（`lab/main.tf:184-190`）：`enable_mfa = true`（强制 MFA）、`admin_create_user_only = true`、`generate_secret = true`、`enable_oauth = true`（授权码流程）。
- **Google 联合登录**：`modules/cognito` 只有 user_pool＋client 两个资源、无 identity provider 资源 → 程式码层未做，维持矩阵记载「未做」；属正式环境＋IdP 凭据议题，不在 Lab 可验证范围。
- 租户池＋测试使用者 SRP／JWKS 验证为 WORKPKG 先前实测通过纪录（`lab/COGNITO-TEST.md`），本次未重跑。

## 六、Image Builder（0.20a）

1. **修正 `modules/image-builder/main.tf`**：`ssm_parameter_configuration.data_type` 原为 `"TEXT"` → Image Builder API／provider 只接受小写 `"text"` 或 `"aws:ec2:image"`，plan 阶段直接报错。改为 `"text"`。
2. **plan probe**：`-var rke2_version=v1.31.5+rke2r1 -var instance_profile_name=LabInstanceProfile -var subnet_id=subnet-02cd48578aac2156c -var 'security_group_ids=["sg-0a0ded879f15b2787"]' -var ecr_provider_version=v0.13.0 -var ecr_provider_download_url=https://example.invalid/…` → **Plan: 7 to add, 0 change, 0 destroy（rc=0）**。
3. Lab 实存 SSM parent image 参数可读到（`ami-07c8d811e6ed3823c`），data source 读取正常。
4. `ecr_provider_download_url` 无预设值（来源待决，WORKPKG-LE #3）→ probe 用 `example.invalid` 占位（仅嵌入组件脚本字串、plan 不会抓取）。正式环境 apply 前需定案真实来源。

## 验证汇总

| 项目 | 结果 |
|---|---|
| `terraform fmt -check -recursive`×18 目录 | **18/18 OK**（modules/network 修 1 次格式后复验 OK） |
| `terraform validate`×18 目录 | **18/18 rc=0** |
| dns `terraform plan` | 2 add／20 change／0 destroy、0 replacement |
| lab `terraform plan`（S3 backend、空 state）×4 | 37／44／50／39 add，全 rc=0 |
| modules/network plan probe | 46 add，rc=0 |
| modules/image-builder plan probe | 7 add，rc=0 |
| S3 backend（lab） | init／lockfile 实测正常 |

## 待處理（含證據）

1. **0.16 收編**：SCP `p-awg7ez17` explicit deny `s3:GetBucketObjectLockConfiguration` → parent bucket 无法 import（3 次尝试额度内、属硬阻）。重试程序见上文第二节第 6 点（含 lifecycle `[0]` 位址修正）。
2. **dns 20 笔元数据 change＋2 笔 add**：不 write apply（避免生产 DNS 非必要写入）；`aws_acm_certificate_validation` 不支持 import（BL-067）。
3. **0.18 Google 联合登录**：模块无 identity provider 资源，未做。
4. **0.20a `ecr_provider_download_url` 来源**：待 WORKPKG-LE #3 定案。

## 变更文件清单

| 文件 | 变更 |
|---|---|
| `terraform/dns/import.sh` | CF import ID 改 `${CF_ZONE_ID}/${rid}` |
| `terraform/dns/main.tf` | `acm_validation.name` FQDN→相对名称 |
| `terraform/dns/terraform.tfstate` | serial 5→20（收编 14 笔 CF record＋1 笔 Route53 验证 CNAME；备份 `/tmp/dns-tfstate.backup-*.json`） |
| `terraform/lab/main.tf` | 三 S3 instance `sse_algorithm="AES256"`；irsa `enable_public_oidc_discovery=false` |
| `terraform/lab/variables.tf` | `enable_irsa_oidc_bucket` default → `true` |
| `terraform/lab/versions.tf` | 正式启用 S3 backend（us-west-2、lockfile、encrypt） |
| `terraform/modules/network/main.tf` | flow log `log_destination` 改 ARN＋fmt |
| `terraform/modules/network/README.md` | 新增 0.12 费用估算章节 |
| `terraform/modules/image-builder/main.tf` | `data_type` `"TEXT"`→`"text"` |

临时产物（非 repo）：`/tmp/ua1-lab-plans.sh`、`/tmp/ua1-*.txt`（plan 输出）、`/tmp/ua1-s3-import.sh`、`/tmp/cf-run.sh`、`/tmp/dns-plan3.sh`、`/tmp/dns-refresh.sh`。