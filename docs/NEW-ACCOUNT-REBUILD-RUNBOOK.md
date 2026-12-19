# NEW-ACCOUNT-REBUILD-RUNBOOK — 新 AWS 帳號重建全流程（含人手步驟）

> 依據：`.upload-bowei/REBUILD.md`（§3 重建順序、§7 必改變數 15 項）、`docs/INSTALL.md`、
> `lab/CLUSTER-PLATFORM-INSTALL.md`、`lab/DNS-CLOUDFLARE.md`、`docs/WORKPKG-QH2-rebuild-estimate.md`。
> 鐵律：本文件與所有產出**不含任何金鑰／token／密碼明文**；不確定處標【不確定】或「待確認」。
> 適用對象：換到新（正式）AWS 帳號、從零重建整套 hwyuan 平台的工程人員。

## §0 總覽

| 情境 | 估時 | 說明 |
|---|---|---|
| 樂觀 | **7–8 小時**（1 個工作天） | 流程熟、ACM/DNS 即簽、無 Lab 型阻塞 |
| 一般 | **16–22 小時**（2–3 個工作天） | 瓶頸：DNS 委派＋ACM 等待、tfvars 重建、鏡像 build |

節點層操作極快（QB1 實測：新節點 run-instances 到 Ready ~2 分鐘）；**瓶頸不在 EC2，而在人手／憑證／委派步驟**（QH2 估時）。

```
§1 前置 → §2 tfvars（15 項）→ §3 terraform apply → §4 EC2/RKE2 → kubeconfig
        → §5 Cloudflare DNS 委派 → §6 ACM 憑證（等 ISSUED）
        → §7 Cognito → §8 平台安裝（ArgoCD/gitops）→ §9 鏡像 build/push
        → §10 驗證 checklist
（§5–§6 等待期可平行做 §7–§9）
```

## §1 前置需求

- 新 AWS 帳號＋IAM 操作者（避免只用 root）；`aws sts get-caller-identity` 記錄 account_id。
- 工具（明細見 `docs/INSTALL.md` §1）：AWS CLI v2、terraform ≥ 1.5、kubectl v1.37.x、helm ≥ 3.16、Go 1.24、Node 20+、Python ≥ 3.12、Docker、kyverno CLI（v1.20.0；legacy 目錄另需 v1.19.2）。
- 自建 AWS CLI profile（`~/.aws/credentials`，chmod 600）；`export AWS_PROFILE=<你的profile>`。
- Cloudflare：父網域（例 `hwyuan.uk`）的 zone 控制權＋API token（Zone.DNS 權限）；token 存本機 600 檔或 Secrets Manager，**不入 repo、不印出**。
- 自有網域（若沿用 hwyuan.uk 則只需委派，不需搬 zone）。
- region 決策：compute 選一個 region（例 us-west-2）；**ACM 憑證固定 us-east-1**（DNS 驗證的 public 憑證要求，见 `terraform/dns`）。
- 正式帳號注意：Learner Lab 的降級（`ca-iam create_iam=false`、CloudFront AccessDenied、無 bare metal、STS 憑證撤銷）在正式帳號多數解除，但**未按正式帳號實跑過**【不確定】，遇 Apply 拒權先查 IAM policy。

## §2 tfvars 重建：15 項必改變數

repo **不含 `*.tfvars`**（專案政策，`docs/SECRETS-MANAGEMENT.md` §1.8）。照下表逐項自建；
原值均屬舊 Lab 帳號（175827184138、us-west-2），僅供結構參考，**不得沿用**。
結構參考：各模組 `variables.tf`＋`dns/terraform.tfvars.example`＋`lab/envs/staging.tfvars`。

| # | 變數／位置 | 在哪裡改 | 示例／注意 |
|---|---|---|---|
| 1 | AWS account_id | `ca-iam` 等模組 tfvars `account_id` | `aws sts get-caller-identity` 取值；`create_iam` 正式環境改 `true` |
| 2 | region | 各模組 tfvars `region`、`AWS_DEFAULT_REGION`、portal backend `COGNITO_REGION`、`bootstrap/applicationset-platform.yaml` 的 `REPLACE_REGION` | ACM 例外：固定 us-east-1 |
| 3 | AWS CLI profile | `~/.aws/credentials` 自建 | chmod 600；tfvars 的 `aws_profile` 同步 |
| 4 | TF state bucket | `terraform init -backend-config="bucket=***"` | 新帳號自建 S3 bucket（versioning＋加密），key 與舊帳號隔离 |
| 5 | ECR registry 路徑 | `bootstrap/applicationset-platform.yaml` 的 `REPLACE_ACCOUNT`／`REPLACE_REGION` | `<account-id>.dkr.ecr.<region>.amazonaws.com` |
| 6 | GitOps repoURL | `bootstrap/root-app.yaml` 的 `REPLACE_OWNER` | 指向自己的 git repo |
| 7 | Cognito 池／client | 新建池與 client（§7）；backend `COGNITO_USER_POOL_ID`、`COGNITO_AUDIENCE`；frontend `NEXT_PUBLIC_COGNITO_DOMAIN`／`_CLIENT_ID`／`_SCOPES` | 租戶池 public client 無 secret；營運者池有 secret（Secrets Manager） |
| 8 | RDS／DATABASE_URL | `lab` 模組 RDS；backend 只認 `DATABASE_URL` | master 密碼用 `--manage-master-user-password`，不手填 |
| 9 | 網域／Cloudflare zone | `dns` 模組 `parent_domain`、`cf_zone_id`；backend `SUBDOMAIN_BASE_DOMAIN`、`CUSTOM_DOMAIN_CNAME_TARGET` | token 用 `TF_VAR_cloudflare_api_token` 注入，勿寫檔 |
| 10 | Route53 zone／external-dns | external-dns values 的 zone＋`domainFilters` | 委派後 Route53 zone ID 是新帳號的（舊 `Z02622313PJERHS2R12NW` 作廢） |
| 11 | AMI ID | `lab-control-asg` tfvars `ami_id` | **AMI ID 因 region 而異**，新 region 需重查（`aws ssm get-parameters ... /aws/service/canonical/ubuntu/...` 或 EC2 console） |
| 12 | RKE2 cluster token | `TF_VAR_rke2_token` 環境變數或 SSM `/hwyuan/rke2-token` | **永不寫檔**（§4）；`lab/rke2-token-publish.sh`／`rke2-token-ssm.sh` |
| 13 | Grafana admin 密碼 | chart 隨機產生或自行注入 Secret | repo manifests 已去識別（`REDACTED-BX1`），勿回填舊值 |
| 14 | TLS／ACME 憑證 | cert-manager／lego 對新網域重簽 | 原 `lab/tls/` 不入庫；§6 |
| 15 | 文件內歷史 ID | 各處 `sg-*`／`subnet-*`／`ami-*`／公網 IP | 舊帳號歷史記錄（非秘密），重建時換自己的值 |

**怎麼檢查**：每改一批就跑 `terraform fmt && terraform validate && terraform plan`（各 root module 分別跑）；
plan 出現非預期的 `~ update in-place` 或舊帳號 ID 殘留＝漏項。漏項會導致反覆 plan/apply（QH2 風險 #5）。

## §3 terraform apply 順序

root modules 在 `hwyuan-infra/terraform/`（`modules/` 是可 reuse 積木）：

1. **state 前置**：建 S3 state bucket → 各模組 `terraform init -backend-config=...`（`lab/TFSTATE.md`）。
2. **共享資源**（`lab`，含 envs/staging.tfvars）：network、ECR、RDS、S3、SNS、EventBridge、GuardDuty——先建，後續模組依賴其 outputs（subnet、SG、bucket）。RDS 建立約 10–20 分（QH2 估時）。
3. **`ca-iam`**：IAM/IRSA（正式帳號 `create_iam=true`）。
4. **`dns`**：Cloudflare＋Route53 委派＋ACM（需 Cloudflare token；ACM 見 §6）。
5. **`rke2-ccm`**：AWS Cloud Controller Manager 所需 IAM。
6. **叢集**：`lab-control-asg`（control-plane）→ `lab-cluster`／`lab-cluster-kvm`／`lab-cluster3`（worker）；token 經 SSM（§4）。
7. 每步之間 `terraform plan` 覆核；apply 順序不可亂（依賴 outputs）。

## §4 EC2 開機 → RKE2 安裝 → nodes Ready

1. EC2 由 `lab-control-asg`／`lab-cluster*` 模組 launch；userdata 模板 `modules/rke2-node/templates/{control,worker}-userdata.sh.tftpl`（token 走 SSM，模板無明碼）。
2. **SSM token 流程**：
   - control 節點起來後，以 root 執行 `lab/rke2-token-publish.sh` → 把 `/var/lib/rancher/rke2/server/node-token` 發布到 SSM SecureString `/hwyuan/rke2-token`（冪等，--overwrite）。
   - worker 節點執行 `lab/rke2-token-ssm.sh` → 拉 token 寫 `/etc/hwyuan/rke2-token`（0600）供 userdata consume。
   - ⚠️ **token 過期／節點 join 失敗時需重跑 publish**（QB1 實測發現；QH2 風險 #4）。兩腳本永不印 token 內容。
3. 每台安裝約 5–15 分；實測新節點 ~2 分 Ready（GG AGE ~5 分）。
4. **節點根碟 60GB gp3**，避免 DiskPressure（QB1 教訓）。
5. kubeconfig：control 節點 `/etc/rancher/rke2/rke2.yaml` → 拉到本機 `lab/kubeconfig.yaml`，server 位址改 control 公網 IP，`chmod 600`，**勿提交**（`docs/KUBECONFIG-AND-ACCESS.md`）。
6. SG：6443 只對你的本機 IP 放行；本機 IP 變動要更新 SG。
7. 驗收：`kubectl get nodes -o wide` → **6/6 Ready**、DiskPressure 全 False。

## §5 Cloudflare DNS 委派（人手步驟）

架構（`lab/DNS-CLOUDFLARE.md`）：`hwyuan.uk` 由 Cloudflare 權威解析；三個子網域委派給 Route 53：

| 子網域 | 用途 |
|---|---|
| apps.hwyuan.uk | 租戶應用（ALIAS → NLB） |
| tcp.hwyuan.uk | TCP 入口 |
| node.hwyuan.uk | 節點層 |

逐步（新帳號）：

1. **建 Route53 zone**：`terraform/dns` apply 會建 3 個 public zone（`delegated_subdomains = ["apps","tcp","node"]`）；或 CLI 建後 `import.sh` 收編。
2. **取每個 zone 的 4 組 NS**：`aws route53 list-hosted-zones` → `aws route53 get-hosted-zone --id <Z...>` 看 `DelegationSet.NameServers`。Route53 public zone 恆有 4 組 NS（`ns-*.awsdns-*.{org,com,net,co.uk}`）。
3. **Cloudflare 加 NS 記錄**（console 或 API）：每子網域一組 NS 記錄，記錄名＝子網域 label（apps／tcp／node），內容＝該 zone 的 4 組 NS，TTL 300。共 12 筆。
4. **驗證**：`dig NS apps.hwyuan.uk @1.1.1.1 +short`（三子網域各跑一次）→ 應回 Route53 NS；再直接打其中一個 `ns-*.awsdns-*` 查 NS 也應正確回答。既有記錄（code、MX/SPF/DKIM）零改動、解析正常。
5. DNSSEC 注意：父 zone 若已開 DNSSEC，子 zone 未簽名（無 DS）是合法的，委派解析應為 NOERROR。

## §6 ACM 憑證（申請→驗證→等 ISSUED）

1. **申請**（us-east-1，DNS 驗證）：至少兩張——
   - apps：`apps.hwyuan.uk` ＋ SAN `*.apps.hwyuan.uk`（掛 NLB/ALB 用）；
   - console：`console.hwyuan.uk` ＋ SAN `admin.hwyuan.uk`。
   `terraform/dns` 的 `acm_certificates` 可一併管理。⚠️ 憑證區域須與掛載它的 LB 同區；NLB 若不在 us-east-1，需在該區另建【待確認】。
2. **DNS 驗證 CNAME**：每張憑證給一組 `_xxxxxxxx.<驗證子網域> CNAME → _yyyy.acm-validations.aws.`：
   - 委派子網域（apps）的驗證 CNAME 寫入**對應 Route53 zone**；
   - 父網域直接持有的（console／admin）寫入 **Cloudflare**（proxied=false）。
3. **等 ISSUED**：`aws acm wait certificate-issued --region us-east-1 --certificate arn=...` 或 console 看狀態。**簽發時間未知【不確定】：數分鐘至數小時**（QH2：瓶頸之一）。
4. **失敗點**：CNAME 寫錯 zone／ propagated 未生效（委派 NS 還沒 worldwide 生效時最常見）→ `dig CNAME _xxx.apps.hwyuan.uk` 自查；憑證卡在 `DNS_VALIDATION`／`PENDING_VALIDATION` 超過數小時＝檢查記錄內容是否與 ACM 給的完全一致。
5. 後續：`*.apps` 萬用 ALIAS → NLB 回填（`apps_wildcard_alias`）；TLS 重簽（lego／cert-manager）另見 §2 #14。

## §7 Cognito 設定（console 或 CLI）

兩個池（參照 `lab/COGNITO-TEST.md` 租戶池、`lab/COGNITO-OPERATOR.md` 營運者池）：

**租戶池（portal 用）**：
1. 建 User Pool（例 `hwyuan-tenants`）：UsernameAttributes=`email`、AutoVerified=`email`、AllowAdminCreateUserOnly=false、MFA OFF、PasswordPolicy 8 字元＋四類字元。
2. 建 **public app client**（例 `hwyuan-portal-client`）：無 secret；ExplicitAuthFlows=`ALLOW_USER_SRP_AUTH`＋`ALLOW_USER_PASSWORD_AUTH`＋`ALLOW_REFRESH_TOKEN_AUTH`（以線上實際設定為準，見 `docs/LIVE-AWS-SNAPSHOT-2026-12-19.md`）；scopes `openid/email/profile`。
3. 建 **domain**（hosted UI，例 `hwyuan-tenants.auth.<region>.amazoncognito.com`）；callback URL 依 frontend 路由填（PKCE 流程）。
4. frontend 環境變數：`NEXT_PUBLIC_COGNITO_DOMAIN`、`NEXT_PUBLIC_COGNITO_CLIENT_ID`、`NEXT_PUBLIC_COGNITO_SCOPES`（皆 build-time ARG）。
5. lambda：`hwyuan-portal/lambda/presignup-domain-allowlist` 掛 pre-signup trigger（租戶網域白名單）。

**營運者池（admin 站用）**：
1. 建池（例 `hwyuan-operators`）：MFA **ON**（TOTP）、`AllowAdminCreateUserOnly=true`、UsernameAttributes=`email`、建議 DeletionProtection ACTIVE。
2. app client（例 `hwyuan-admin-client`）：**GenerateSecret=true**（secret 存 Secrets Manager，不入 repo）；AllowedOAuthFlows=`code`（授權碼，供 ALB authenticate-cognito）；CallbackURLs=`https://admin.hwyuan.uk/oauth2/idpresponse`、LogoutURLs=`https://admin.hwyuan.uk/`。
3. 群組 `ops-admin`；測試用戶 `admin-create-user`＋加入群組；MFA 在用戶首次登入時才被強制綁定（admin API 無法預綁）。
4. backend env：`COGNITO_REGION`、`COGNITO_USER_POOL_ID`、`COGNITO_AUDIENCE`；管理員 token 取得方式見 `docs/ADMIN-TOKEN.md`。
5. 驗證：OIDC discovery／JWKS endpoint 回 200（`.well-known/openid-configuration`、`jwks.json`）。

## §8 平台安裝 → ArgoCD → gitops

1. 依 `lab/CLUSTER-PLATFORM-INSTALL.md` 一輪：EBS CSI（apply 後手動補建 gp3 StorageClass）、metrics-server（注意 repo manifests.yaml 的 nodeSelector boolean bug，apply 時 sed 修）、Kyverno（先 `kubectl create ns kyverno`，用 `--server-side --force-conflicts`）、Argo CD（repo install.yaml 無 namespace 欄位，需自建 overlay 指定 `namespace: argocd`）。
2. ArgoCD UI：`kubectl port-forward -n argocd svc/argocd-server 8443:443`；初始密碼在 secret `argocd-initial-admin-secret`（不記錄內容）。
3. **替換 `bootstrap/` placeholder**：`root-app.yaml` 的 `REPLACE_OWNER`（repoURL）、`applicationset-platform.yaml`／`appproject-tenants.yaml` 的 `REPLACE_ACCOUNT`／`REPLACE_REGION`（ECR）→ apply root-app。
4. GitOps 拉起 platform（external-secrets、kyverno、kube-prometheus-stack、velero、traefik、ebs-csi、loki 等）＋policies（Kyverno／VAP）。
5. external-secrets：ClusterSecretStore 走節點角色（IMDS）、無靜態金鑰（Lab 偏差）；正式環境配 auth／IRSA。ECR 憑證由 ECRAuthorizationToken generator 輪替（12h）。
6. Grafana 冷啟動曾 kill loop，需刪 pod 重來（QB1 實測）。

## §9 鏡像 build／push → gitops digest

1. Operators：`hwyuan-operators/` 各元件 `go build`（有 Makefile）；編譯產物不在 repo。
2. Portal frontend：`scripts/build-frontend.sh`（Cognito 變數是 build-time ARG，§7 先填好）。
3. Charts：`hwyuan-charts/`（tenant、stack、generic-app）lint／template 後 build，推 ECR **OCI**（`docs/runbooks/ecr-pull-rebuild.md`）。
4. ECR login：`aws ecr get-login-password`（12h 短期 token，不落盤）。
5. push 完成後把**新 digest** 回填 gitops（image tag/digest 更新 → ArgoCD sync）。

## §10 驗證 checklist

- [ ] `kubectl get nodes`：6/6 Ready，DiskPressure False
- [ ] `dig NS` 三子網域（apps／tcp／node）@1.1.1.1 → Route53 NS；既有記錄正常
- [ ] ACM 兩張憑證 `ISSUED`（us-east-1）
- [ ] Cognito：OIDC discovery／JWKS 回 200；租戶池 SRP 登入流程可走通
- [ ] console.hwyuan.uk 回 200（CNAME→ALB/NLB 建好後；目前舊帳號尚未建，見 `lab/DNS-CLOUDFLARE.md` 缺口）
- [ ] 登入：租戶池註冊→登入；營運者池 admin 登入（含 TOTP）
- [ ] deploy app：租戶建立站台 → ArgoCD app 出現 → app pod Running
- [ ] status 頁／demo 流程（`smoke.sh`、`docs/DEMO-WALKTHROUGH.md`）
- [ ] GitOps：`kubectl get applications.argoproj.io -A` 全部 Healthy/Synced
- [ ] 靜態網站 S3＋CloudFront＋OAC 可達（正式帳號 CloudFront 應可行，Lab 曾被拒）

## §11 常見坑

1. **Lab 降級版差異**：Lab 驗證路径含多處降級（`ca-iam create_iam=false`、CloudFront AccessDenied、無 bare metal）；正式帳號多數解除但未按正式帳號實跑過【不確定】——Apply 被拒先查 IAM policy 與 permissions boundary。
2. **AMI ID per region**：直接沿用舊 region 的 AMI 會 launch 失敗，必須重查（§2 #11）。
3. **tfvars 漏項反覆 plan**：repo 無 tfvars，15 項逐項核對（§2）；用 `terraform plan` 當檢查器，出現舊帳號 ID 殘留＝漏項。
4. **RKE2 token 過期**：worker join 失敗先重跑 `rke2-token-publish.sh`（QH2 風險 #4）。
5. **metrics-server manifests bug**：nodeSelector boolean，apply 前 sed 修（CLUSTER-PLATFORM-INSTALL §2）。
6. **Kyverno CRD annotation 上限**：client-side apply 會爆 262144 bytes，必須 `--server-side --force-conflicts`。
7. **ArgoCD install.yaml 無 namespace**：直接 apply 會全落 default ns；先清 default 殘留再套 argocd overlay。
8. **Grafana liveness 對冷啟動偏緊**：kill loop 時刪 pod；根碟 60GB gp3 避免 DiskPressure。
9. **ACM 區域**：憑證區須與 LB 同區；DNS 驗證的 public 憑證在 us-east-1。
10. **Cloudflare proxied=false**：ACM 驗證 CNAME 與 ALB 指向記錄勿開 proxy，否则驗證失敗／ALB 記錄被 CDN 吃掉。
11. **DNSSEC**：父 zone 開 DNSSEC 時子 zone 委派不需 DS，合法；但別在父 zone 誤加子 zone 的 DS。
12. **kubeconfig／token 資安**：kubeconfig 600、勿提交；RKE2 token 永不寫檔；所有秘密見 `docs/SECRETS-MANAGEMENT.md`。

## §12 補充（2026-12-19）：新增的一鍵素材

- **`hwyuan-infra/terraform/account-extras/`**：WAF（`hwyuan-console-waf`）、CloudTrail、AWS Backup（主＋DR vault、每日計畫、保留 30 天）、Budgets。在 §3 之後 apply；ALB 建好後帶 `alb_arn` 關聯 WAF。已通過 `terraform validate`。
- **`scripts/new-account/retarget.sh`**：複製 `config.env.example` → `config.env` 填新帳號 ID／region／Cognito 池 ID，然後 `retarget.sh <repo目錄>`（dry-run）→ `--apply`。對 Bowei 與 `hwyuan-gitops` 兩個 repo 各跑一次（gitops repo 內也附一份）。
- **映像 digest 不會跟著帳號走**：`platform/portal/backend.yaml` 等處的 `@sha256:` 指向舊 ECR；新帳號 build/push 後要回填新 digest（§9）。腳本會列出殘留位置。
- **`scripts/aws-extras/deploy.py`**：建立 CloudFormation／Lambda／API Gateway／Step Functions／CloudTrail／Budgets 示範；Lab 用 `LabRole`，新帳號請設環境變數 `ROLE_ARN` 指向自建的 Lambda／Step Functions 執行角色。
- 憑證只放環境變數（`AWS_ACCESS_KEY_ID`／`AWS_SECRET_ACCESS_KEY`／`AWS_SESSION_TOKEN`），不寫入任何檔案。
- **線上實際設定對照基準**：`docs/LIVE-AWS-SNAPSHOT-2026-12-19.md`（EC2 規格、SG 規則、WAF 6 條、Backup、Cognito、RDS、Route53／ACM），與 Terraform 不一致處以該檔為準。
- **要「和舊 Lab 一模一樣」的 EC2 層**：用 `hwyuan-infra/terraform/lab-replica`（預設 VPC、單一 SG、6 台 EC2、internal NLB、userdata 取自線上實際值），取代 §3 步驟 6 的 ASG 版模組。
