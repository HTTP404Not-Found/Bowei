# WORKPKG-AI：0.15 ECR pull-through／0.16 S3 buckets／0.13 SG-NACL 對照表

日期：2026-12-16
範圍：`hwyuan-infra/terraform/`（modules/ecr、modules/s3、modules/network、lab/）＋本檔
**限制遵守：未執行任何 apply／plan／AWS 寫入操作；只改程式碼，全部以 `terraform validate` 驗證。**

## 三項工作包內容

### 0.15 ECR pull-through cache（modules/ecr＋lab/）

**問題**：原 `modules/ecr/main.tf` 只有單一可選 upstream（`pull_through_upstream_registry`，
prefix 為 `"${var.name}-mirror"`，語法例 `docker.io` 不正確），無 8 條 rules、無 creation template。

**修改**：
- `modules/ecr/main.tf` 重寫：
  - 新變數 `pull_through_rules`（list(object)：prefix、upstream_registry_url、credential_arn(選填)、
    upstream_repository_prefix(選填)），含 prefix 格式 validation（小寫、2–30 字元）；
    預設空清單＝不建立（可選關閉）。
  - `aws_ecr_pull_through_cache_rule.this` 改用 `for_each`（以 prefix 為鍵）。
  - 新變數 `enable_creation_template`＋`creation_template_prefixes`，資源
    `aws_ecr_repository_creation_template.this`（`for_each`）：`applied_for = ["PULL_THROUGH_CACHE"]`、
    lifecycle（untagged 7 天过期）、encryption（AES256/KMS）、image_tag_mutability。
    **不设 resource_tags**（provider 5.100 文件：tags 或 KMS 需 custom_role_arn，Lab 不能建 role）。
  - `name` 變數改為可 null（null＝只建 rules/template，不建 repository）；repository 與
    lifecycle policy 資源加 `count`；outputs 用 `try()`，新增 `pull_through_rule_prefixes`、
    `creation_template_prefixes`。
- `lab/main.tf` 新实例 `module.ecr_pull_through`（`count = var.enable_ecr_pull_through ? 1 : 0`，
  預設 false＝可選關閉），8 條上游：
  | # | prefix | upstream_registry_url | 備註 |
  |---|---|---|---|
  | 1 | dockerhub | registry-1.docker.io | AWS 文件明定非 docker.io |
  | 2 | ghcr | ghcr.io | |
  | 3 | quay | quay.io | 免凭証 |
  | 4 | ecr-public | public.ecr.aws | 免凭証 |
  | 5 | k8s | registry.k8s.io | 免凭証 |
  | 6 | gitlab | registry.gitlab.com | 仅 GitLab SaaS |
  | 7 | chainguard | cgr.dev | 来源 Chainguard 官方指南 |
  | 8 | azurecr | `<host>.azurecr.io` | `var.azure_cr_registry_host` 設定后自动加入 |
- `lab/variables.tf` 新變數：`enable_ecr_pull_through`(false)、`azure_cr_registry_host`(null)、
  `enable_ecr_creation_template`(false)、`ecr_creation_template_prefixes`(["mirror-public"])。
- `lab/outputs.tf` 新輸出：`ecr_pull_through_rule_prefixes`、`ecr_creation_template_prefixes`。

**凭証處理**：只收 `credential_arn`（Secrets Manager secret ARN，名称须符合
`ecr-pullthroughcache/` 前缀 pattern）；程式碼永不写入 secret 内容。

### 0.16 S3 buckets（modules/s3＋lab/）

**問題**：原 `modules/s3` 只有通用 bucket；缺 etcd 快照、Loki、IRSA OIDC discovery 三桶；
OIDC discovery 需「只公開 `/.well-known/openid-configuration` 與 `keys.json`」。

**修改**：
- `modules/s3/main.tf`：
  - 新變數 `purpose`（tags 標註用途）、`enable_public_oidc_discovery`（預設 false）、
    `oidc_well_known_prefix`（預設 `.well-known`）、`region`（供 issuer URL 輸出）。
  - 新資源 `aws_s3_bucket_policy.oidc_discovery`（count）：仅两物件 `s3:GetObject` 公开（Principal `*`）。
  - `aws_s3_bucket_public_access_block`：`block_public_policy`／`restrict_public_buckets` 依
    OIDC 開關放寬；其余全鎖不变。
  - bucket tags 加 `Purpose`。
  - 新輸出 `oidc_issuer_url`（OIDC 启用時才有值）。
- `lab/main.tf` 新实例（全部 Terraform-only，apply 時才会建立）：
  - `module.s3_etcd_snapshot`（count 依 `var.enable_etcd_snapshot_bucket`，預設 true；保留 30 天）
  - `module.s3_loki`（count 依 `var.enable_loki_bucket`，預設 true；保留 90 天）
  - `module.s3_irsa_oidc`（count 依 `var.enable_irsa_oidc_bucket`，預設 **false**——Lab 的
    `iam:CreateRole` 被拒，IRSA 在 Lab 不可行；正式環境設 true）；
    `enable_lifecycle_rule = false`（discovery 文件不可过期）、`enable_public_oidc_discovery = true`。
  - 既有 `module.s3_artifacts`（hwyuan-lab-artifacts-<account>）不变：仍由
    `var.artifacts_bucket_name` 控制、AES256、無 lifecycle（對齊 Lab 現況、避免 import drift）。
- `lab/variables.tf` 新變數：`enable_etcd_snapshot_bucket`(true)、`etcd_snapshot_retention_days`(30)、
  `enable_loki_bucket`(true)、`loki_retention_days`(90)、`enable_irsa_oidc_bucket`(false)。
- `lab/outputs.tf` 新輸出：`s3_etcd_snapshot_bucket`、`s3_loki_bucket`、`s3_irsa_oidc_bucket`、
  `irsa_oidc_issuer_url`。

### 0.13 SG/NACL 規則與〈介面定義 8〉對照表（modules/network）

**問題**：原 `node` SG 只有「VPC 全通＋ICMP 4/4」；ICMP 參數错误（type 3 code 4 應為
from_port=3/to_port=4）；`dedicated_node` SG 无 9345/6443 egress、无租戶入站埠；NACL 无 deny 規則；
無逐條對照表。

**修改**：
- `modules/network/main.tf`：
  - `aws_security_group.node`：逐條加入〈介面定義 8〉規則——6443–9345（RKE2＋API）、
    2379–2381（etcd）、UDP 4789（VXLAN）、UDP 51820（WireGuard，標 pending validation）、
    5473（Typha）、10250（kubelet）、8443（Traefik-admin）、30080–30090＋30443（entrypoints）、
    30000–32767 TCP＋UDP（NodePort 池）；保留 VPC 全通規則（相容性）；
    **ICMP 修正為 from_port=3/to_port=4**，来源 VPC＋0.0.0.0/0（PMTUD）。
  - `aws_security_group.dedicated_node`：加 egress 6443–9345（控制節點）、UDP 4789/51820（Calico）；
    新變數 `dedicated_tenant_ingress_ports`（list(object{port,protocol})，預設空＝不開）以
    dynamic ingress 加入租戶宣告埠（来源限 VPC）。
  - `aws_network_acl.dedicated`：加 ingress deny TCP 22（rule 10）；新變數 `rds_subnet_cidrs`
    以 dynamic deny（ingress rule 20+、egress rule 10+，**rule_no 必须小于 allow 100 否则不生效**）。
- `modules/network/README.md`（新檔）：〈介面定義 8〉13 列規則＋3 條備註逐條對照表、
  資源清單、6 條已知差異與待辦。

## 驗證證據（2026-12-16）

```
terraform fmt -recursive + fmt -check -recursive .   → exit 0（全目錄）
terraform init -backend=false -input=false          → lab/ modules/{ecr,s3,network} 全 exit 0
terraform validate:
  lab/            → Success! The configuration is valid.
  modules/ecr/    → Success! The configuration is valid.
  modules/s3/     → Success! The configuration is valid.
  modules/network/→ Success! The configuration is valid.
  lab/（全部開關設 true：enable_ecr_pull_through、enable_ecr_creation_template、
        azure_cr_registry_host、三 bucket 开关）→ Success! The configuration is valid.
  dns/、lab-cluster/（未改，仅 fmt）→ Success! The configuration is valid.
```

未跑 `terraform plan`／`apply`；未带任何真凭証；未改 STATUS-MATRIX.md。

## 檔案清單

| 檔案 | 動作 |
|---|---|
| `terraform/modules/ecr/main.tf` | 重寫（8 條 PTC rules＋creation template＋name 可 null） |
| `terraform/modules/s3/main.tf` | 擴充（purpose／OIDC discovery policy／region／issuer URL output） |
| `terraform/modules/network/main.tf` | 擴充（node SG 逐條規則＋ICMP 修正＋dedicated SG egress/租戶埠＋NACL deny） |
| `terraform/modules/network/README.md` | 新檔（〈介面定義 8〉13 列＋3 備註對照表） |
| `terraform/lab/main.tf` | 新实例 ecr_pull_through、s3_etcd_snapshot、s3_loki、s3_irsa_oidc＋locals |
| `terraform/lab/variables.tf` | 新變數 9 個（0.15×4、0.16×5） |
| `terraform/lab/outputs.tf` | 新輸出 6 個 |
| `docs/WORKPKG-AI.md` | 新檔（本檔） |

## 未解決事項

1. **`lab-cluster/main.tf` 的 `aws_lb.rke2_internal` 未掛 `security_groups`**（NLB SG 需建立時掛上，
   介面定義 8 備註③）；該檔不在本工作包範圍，需另包處理。
2. **Lab 現況 SG `sg-0a0ded879f15b2787`** 為 CLI 建立、未 IaC 化；Learner Lab 用 default VPC，
   network 模組不被 lab/ 引用，無法在本包收編。
3. **ECR PTC 在 Lab 可建性未實測**（`ecr:CreatePullThroughCacheRule` 权限）；需 Secrets Manager
   credential 的上游（Docker Hub/GHCR/GitLab）在 Lab 是否可建 secret 未驗證。程式碼層面預設关闭，
   不影響 validate。
4. **Azure CR 第 8 條** 需实际 registry host 才能完整；以 `var.azure_cr_registry_host` 保留。
5. `terraform fmt -recursive` 曾顺带格式化 `lab-cluster/main.tf`（纯空白/对齐，无语意变更）；
   该目录非 git repo，无法 diff 还源，validate 仍通过。
6. IRSA OIDC bucket 預設 false（Lab 限制）；正式環境启用时需同步建 OIDC provider 与角色
   （iam:CreateRole 在 Lab 被拒）。
