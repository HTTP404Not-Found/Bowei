# REBUILD — 在另一張 AWS 帳號從零重建

> 本 repo 由 `/home/ubuntu/hwyuan` 工作區打包（WORKPKG-BX1，2026-12-17）。原工作區在 AWS Academy Learner Lab（帳號 175827184138、us-west-2）開發與驗收。
> **本 repo 不含任何秘密**：金鑰／token／密碼／kubeconfig／tfstate／含 token 的 userdata 腳本已全部排除（清單見 §5）。
> 本檔＝換到新帳號的重建步驟；工具安裝細節見 `docs/INSTALL.md`，秘密管理原則見 `docs/SECRETS-MANAGEMENT.md`。
> 📘 **全流程 runbook（含人手步驟：tfvars 15 項、DNS 委派、ACM、Cognito）見 `docs/NEW-ACCOUNT-REBUILD-RUNBOOK.md`**（QC5，2026-12-19）。

> 🆕 2026-12-19：新增 `hwyuan-infra/terraform/account-extras/`（WAF／CloudTrail／Backup／Budgets）與 `scripts/new-account/`（`retarget.sh` 替換舊帳號 ID／Cognito 池／zone，附 `config.env.example`）。`hwyuan-gitops/` 目錄已與線上 repo 同步。

## 1. repo 結構（可重建素材）

| 路徑 | 內容 |
|---|---|
| `hwyuan-infra/` | Terraform：`modules/`（network、rke2-node、rds、cognito、ecr、s3、sns、eventbridge、guardduty、dedicated-node、image-builder…）＋根模組（`lab`、`lab-cluster`、`lab-cluster3`、`lab-control-asg`、`dns`、`rke2-ccm`、`ca-iam`） |
| `hwyuan-gitops/` | Argo CD：`bootstrap/`（root-app、applicationset-platform、appproject-tenants）、`platform/`（14 個平台元件）、`policies/`（Kyverno／VAP） |
| `hwyuan-charts/` | Helm charts：tenant、stack、generic-app |
| `hwyuan-operators/` | 9 個 Go 元件（node-attestor、node-broker、image-importer、dispatch-engine、billing-worker、abuse-worker…）＋`tests/` |
| `hwyuan-portal/` | backend（FastAPI＋alembic）、frontend（Next.js）、`deploy/`（K8s manifests）、`lambda/`（presignup-domain-allowlist） |
| `hwyuan-site/` | 靜態網站 `site/`＋`terraform/`（S3＋CloudFront＋OAC）＋diagrams／screenshots |
| `docs/` | 決策、法遵、營運、runbooks（10 份）、INSTALL、評估、phase2／3 |
| `lab/` | 部署記錄與腳本（bootstrap、teardown、token 發布、測試）；含憑證的檔案已排除 |
| `plan/` | hwyuan-cloud-plan 規格 |
| `scripts/` | build-frontend.sh、ebs-daily-snapshot.sh、link-check.py |
| `STATUS-MATRIX.md` | 166 項任務總覽 |

## 2. 前置需求

- 新 AWS 帳號＋AWS CLI v2（配置自己的 profile）
- terraform ≥ 1.5、kubectl v1.37.x、helm ≥ 3.16、Go 1.24、Node 20+、Python ≥ 3.12、Docker、kyverno CLI（v1.20.0；legacy 目錄另需 v1.19.2，見 `docs/INSTALL.md` §5）
- 选用：Cloudflare 帳號（`dns` 模組）、自有網域
- 安裝指令明細：`docs/INSTALL.md` §1

## 3. 重建順序

### 3.1 基礎設施（Terraform）

1. 根模組：`hwyuan-infra/terraform/` 下 `lab`（共享資源）、`lab-cluster`／`lab-cluster3`／`lab-control-asg`（叢集）、`dns`（Cloudflare）、`rke2-ccm`、`ca-iam`；可 reuse 的积木在 `modules/`。
2. **變數檔：本 repo 不含 `*.tfvars`**（專案政策見 `docs/SECRETS-MANAGEMENT.md` §1.8；且原檔全是舊帳號值）。照各模組 `variables.tf` 自建；原工作區三份可當結構參考：
   - `lab-control-asg`：region、name_prefix、ami_id、instance_profile、security_group_ids、subnet_id、availability_zone、rke2_version、tls_san、internal_nlb_dns、ssm_init_flag
   - `ca-iam`：region、account_id、`create_iam`（**正式環境改 true**＋自架 IRSA；Lab 因 IAM 限制為 false）、ca_cluster_name
   - `lab/envs/staging.tfvars`：env=staging（資源命名前綴 hwyuan-staging；state 用 backend-config 獨立 key 隔離）
3. **rke2_token 永不寫檔**：環境變數 `TF_VAR_rke2_token` 注入，或發布到 SSM Parameter Store（`/hwyuan/rke2-token`）——`lab/rke2-token-publish.sh`（control 節點發布）、`lab/rke2-token-ssm.sh`（節點端拉取）。
4. state：`versions.tf` 已啟用 S3 backend（原 bucket `hwyuan-tfstate-175827184138`）→ 新帳號建自己的 bucket＋`terraform init -backend-config="key=..."`。
5. 流程：`terraform fmt && validate && plan` 先行。Lab 特有限制（IAM CreateRole、CloudFront apply 遭拒等）見 `docs/PENDING-DECISIONS-AND-LAB-LIMITS.md`；正式帳號多數解除。
6. DNS／TLS：`terraform/dns`（Cloudflare 三 zone）；憑證重簽（cert-manager 或 lego；原 `lab/tls/` 的 ACME account key＋憑證不入庫）。

### 3.2 叢集（RKE2）

- userdata 用模板 `hwyuan-infra/terraform/modules/rke2-node/templates/{control,worker}-userdata.sh.tftpl`（token 走 SSM，模板無明碼）。原工作區 `lab/control-userdata.sh`／`lab/worker-userdata.sh` 含 token，**不在 repo**。
- Windows 節點：`docs/windows/userdata/windows-rke2-agent.ps1`（token 經 SSM Send-Command 交付）。
- 建叢後：control 節點產 kubeconfig → 本機 `chmod 600` → **勿提交**。參照 `lab/CLUSTER-PLATFORM-INSTALL.md`、`lab/CLUSTER-STATUS.md`、`docs/KUBECONFIG-AND-ACCESS.md`。

### 3.3 GitOps（Argo CD）

1. 安裝 Argo CD（原 Lab 用 v2.13.3，僅裝 applications／applicationsets／appprojects CRD；見 `lab/CLUSTER-PLATFORM-INSTALL.md`、`lab/ARGOCD-BOOTSTRAP.md`）。
2. **替換 `bootstrap/` placeholder**：`root-app.yaml` 的 repoURL（`REPLACE_OWNER`）、`applicationset-platform.yaml` 的 ECR 路徑（`REPLACE_ACCOUNT`／`REPLACE_REGION`）→ 換成自己的 git repo／ECR 位址。
3. apply root-app → `platform/`（external-secrets、kyverno、kube-prometheus-stack、velero、traefik、ebs-csi、loki 等 14 項）＋`policies/`（Kyverno／VAP；CLI 測試法見 `hwyuan-gitops/KYVERNO-CLI-TESTS.md`）。
4. external-secrets：ClusterSecretStore 走節點角色（IMDS）、無靜態金鑰（Lab 偏差）；正式環境配 auth／IRSA。ECR 憑證由 ECRAuthorizationToken generator 輪替（12h）。
5. ⚠️ `platform/*/manifests.yaml` 是 helm template 渲染產物（參考用）：kube-prometheus-stack 的 Grafana admin Secret **admin-password 已去識別**（`docs/WORKPKG-RY.md`）；重建時讓 chart 隨機產生密碼或自行注入 Secret。

### 3.4 Helm charts

`hwyuan-charts/charts/`（tenant、stack、generic-app）：lint／template 測試已完成；build 後推 ECR OCI（各 chart STATUS.md；`docs/runbooks/ecr-pull-rebuild.md`）。

### 3.5 Portal

- **backend**（FastAPI＋alembic）：設定零硬編碼、全走環境變數（明細見 `hwyuan-portal/backend/app/config.py`）：`DATABASE_URL`（RDS；本機 dev 可 `sqlite:///./dev.db`，dev.db 不入庫）、`COGNITO_REGION`、`COGNITO_USER_POOL_ID`、`COGNITO_AUDIENCE`、`OPERATOR_GROUP`、`SUBDOMAIN_BASE_DOMAIN`、`CUSTOM_DOMAIN_CNAME_TARGET`、`PRICE_CPU_CORE_HOUR_CENTS`、`PRICE_MEMORY_GB_HOUR_CENTS`、`HOURS_PER_MONTH`、`RATE_LIMIT_PER_IP_PER_MINUTE`、`RATE_LIMIT_PER_TENANT_PER_MINUTE`、`RATE_LIMIT_TRUSTED_PROXY_COUNT`、`CATALOG_CACHE_TTL_S`、`SSE_HEARTBEAT_SECONDS`、`SUBDOMAIN_RELEASE_DAYS`。RDS master 密碼交給 Secrets Manager（建立時 `--manage-master-user-password`），應用只認 `DATABASE_URL`。
- **frontend**（Next.js）：`cp .env.example .env.local`，填 `NEXT_PUBLIC_API_BASE`、`BACKEND_URL`、`NEXT_PUBLIC_COGNITO_DOMAIN`、`NEXT_PUBLIC_COGNITO_CLIENT_ID`、`NEXT_PUBLIC_COGNITO_SCOPES`（皆 build-time ARG，見 Dockerfile）。
- **Cognito**：自建租戶池＋public app client（無 secret；SRP＋Authorization Code PKCE）；營運者池（ops-admin 群組、MFA）供 admin 站登入。管理員 token 取得方式見 `docs/ADMIN-TOKEN.md`。
- 部署：`hwyuan-portal/deploy/backend.yaml`、`frontend.yaml`（＋`lab-override/`）；lambda：`presignup-domain-allowlist`。

### 3.6 靜態網站

`hwyuan-site/terraform/`（S3＋CloudFront＋OAC）＋`site/` 內容。原 Lab 的 CloudFront apply 遭拒（Lab 限制），正式帳號應可行。

### 3.7 Operators

`hwyuan-operators/`：`go build`（有 Makefile）；**編譯產物不在 repo**（node-attestor 二進位、crane 等已排除，重 build 即得）。租戶專屬節點 IAM 角色需 permissions boundary（Lab 無法驗證，見 `hwyuan-operators/node-broker/CREDENTIAL-INVENTORY-1.27b.md`）。

## 4. 要自己準備的秘密（repo 內皆無）

| 秘密 | 新帳號做法 |
|---|---|
| AWS 憑證 | 新帳號 IAM user／SSO → `~/.aws/credentials`（600） |
| RDS master 密碼 | Secrets Manager 管理（建立時 `--manage-master-user-password`），應用只認 `DATABASE_URL` |
| Cognito | 新建池／client；public client 無 secret |
| RKE2 cluster token | 首節點 `/var/lib/rancher/rke2/server/node-token` → 發布 SSM（`lab/rke2-token-publish.sh`） |
| kubeconfig | 建叢後產生、600、勿提交 |
| ECR 推送／拉取 | `aws ecr get-login-password` 短期 token（12h），不落盤 |
| Grafana admin 密碼 | chart 隨機產生或 Secret 注入（repo 內 manifests 已去識別） |
| Cloudflare API token | `dns` 模組用（若啟用） |
| TLS 憑證／私鑰 | 重簽（lego／cert-manager） |

> 📋 以上帳號相關變數的**集中速查表**（含 region／ECR／Cognito／DNS zone／AMI 等 15 項）見 **§7 新帳號必改變數速查**（QC3 補，2026-12-18）。

## 5. 排除清單（相對原工作區，不入庫）

- **建置產物／依賴**：`.terraform/`（providers，原樹 ~10G）、`node_modules/`、`.next/`、`.venv/`、`__pycache__/`、`*.pyc`、`dist/`、`build/`
- **秘密**：`kubeconfig*`、`lab/admin-token.txt`、`lab/tenant-token.txt`、`lab/operators-temp-password.txt`、`lab/sy-temp-password.txt`、`lab/token_meta.json`、`lab/cognito-test/bi1_token.json`＋`token_meta.json`、`lab/.sg_id`、`lab/tls/`（ACME account key＋apps.hwyuan.uk 憑證）、`lab/control-userdata.sh`＋`lab/worker-userdata.sh`（含 RKE2 token）、`*.tfstate*`、`*.tfvars`（專案政策；變數結構見 §3.1.2）、`.env`（保留 `.env.example`）、ki-git-local manifests 的 Grafana admin-password（改占位符）
- **運行期資料**：`hwyuan-portal/backend/dev.db`、`hwyuan-operators/billing-worker/data/billing-live.sqlite`、`logs/`、`*.log`、`.kube/`
- **大型二進位檔**：`lab/kata-ja-build/{inspector,importer}/crane`、`hwyuan-operators/node-attestor/cmd/node-attestor/node-attestor`（編譯產物）
- **巢狀 .git**：`lab/ki-git-local/ki-work/.git`、`lab/rc4-git/work/.git`（工作副本以純檔案保留）

## 6. 參考文件

- `docs/INSTALL.md`（新環境從零到可跑）、`docs/ONBOARDING.md`、`docs/OPERATIONS-GUIDE.md`
- `docs/runbooks/`（10 份：control-node-replacement、etcd-restore、rke2-upgrade、staging-env、ecr-pull-rebuild、abuse-handling…）
- `docs/SECRETS-MANAGEMENT.md`、`docs/SECURITY-BASELINE.md`、`docs/KUBECONFIG-AND-ACCESS.md`
- `lab/CLUSTER-PLATFORM-INSTALL.md`、`lab/DEPLOY_STATE.md`、`lab/APPLY_STATE.md`、`lab/AWS_RESOURCES.md`
- `STATUS-MATRIX.md`（166 任務總覽）、`docs/INDEX.md`（文件總索引）

> 注意：`docs/`、`lab/` 內出现的帳號 ID、公網 IP、`sg-`／`subnet-`／`ami-` ID 等為原 Lab 帳號的歷史記錄（**非秘密**，原工作區文件已判定可記錄）；新帳號重建時換成自己的值即可。

## 7. 新帳號必改變數速查（QC3 補，2026-12-18）

> 在第二個 AWS 帳號重建時，逐項替換下表變數。原值均屬舊 Lab 帳號（175827184138、us-west-2），僅供結構參考；**不得**把舊帳號值直接沿用。

| # | 變數／位置 | 舊 Lab 值（參考） | 新帳號做法 |
|---|---|---|---|
| 1 | AWS account_id | `175827184138` | `aws sts get-caller-identity` 確認自己的帳號；填入 `ca-iam` 等模組 tfvars 的 `account_id` |
| 2 | region | `us-west-2` | 各模組 tfvars 的 `region`、`AWS_DEFAULT_REGION`、portal backend 的 `COGNITO_REGION`、`bootstrap/applicationset-platform.yaml` 的 `REPLACE_REGION` |
| 3 | AWS CLI profile | `hwyuan` | 自建 profile（`~/.aws/credentials`，chmod 600） |
| 4 | TF state bucket | `hwyuan-tfstate-175827184138` | 新帳號自建 S3 bucket＋`terraform init -backend-config="bucket=***"`（§3.1.4） |
| 5 | ECR registry 路徑 | `<account-id>.dkr.ecr.us-west-2.amazonaws.com` | `bootstrap/applicationset-platform.yaml` 的 `REPLACE_ACCOUNT`／`REPLACE_REGION`（§3.3.2） |
| 6 | GitOps repoURL | `REPLACE_OWNER` placeholder | `bootstrap/root-app.yaml` 指向自己的 git repo（§3.3.2） |
| 7 | Cognito 池／client | Lab 自建池＋public client | 新建池與 client；backend env：`COGNITO_USER_POOL_ID`、`COGNITO_AUDIENCE`；frontend：`NEXT_PUBLIC_COGNITO_DOMAIN`、`NEXT_PUBLIC_COGNITO_CLIENT_ID`、`NEXT_PUBLIC_COGNITO_SCOPES`（§3.5） |
| 8 | RDS／DATABASE_URL | Lab RDS | 新 RDS（master 密碼走 Secrets Manager `--manage-master-user-password`）；backend 只認 `DATABASE_URL`（§3.5） |
| 9 | 網域／Cloudflare zone | `apps.hwyuan.uk`＋Cloudflare 三 zone | `dns` 模組（Cloudflare API token）；backend env：`SUBDOMAIN_BASE_DOMAIN`、`CUSTOM_DOMAIN_CNAME_TARGET`（§3.1.6、§3.5） |
| 10 | Route53 zone／external-dns | `*.apps.hwyuan.uk` alias 到 NLB（zone `Z02622313PJERHS2R12NW`） | 若启用 external-dns（provider aws／Route53）：改 values 的 zone 與 `domainFilters`；ACM 憑證與 NLB SNI 需对新帳號重簽（見 `lab/site/ingress.yaml`、`lab/DNS-CLOUDFLARE.md`） |
| 11 | AMI ID | us-west-2 的 Ubuntu AMI | `lab-control-asg` tfvars 的 `ami_id`——**AMI ID 因 region 而異**，新 region 需重新查詢（§3.1.2） |
| 12 | RKE2 cluster token | SSM `/hwyuan/rke2-token` | `TF_VAR_rke2_token` 環境變數注入，或新帳號發布到 SSM（`lab/rke2-token-publish.sh`）（§3.1.3） |
| 13 | Grafana admin 密碼 | 已去識別（`REDACTED-BX1`） | chart 隨機產生或自行注入 Secret（§3.3.5） |
| 14 | TLS／ACME 憑證 | `lab/tls/`（不入庫） | 对新網域重簽（lego／cert-manager）（§3.1.6） |
| 15 | 文件內歷史 ID | `sg-*`／`subnet-*`／`ami-*`／公網 IP | 舊帳號歷史記錄（非秘密）；重建時換成自己的值（見 §6 末尾注） |

