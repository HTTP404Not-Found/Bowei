# 金鑰／密鑰管理現況與規範（SECRETS MANAGEMENT）

> 日期：2026-12-16｜帳號：175827184138｜區域：us-west-2｜Profile：hwyuan（AWS Academy Learner Lab）
> 關聯文件：`lab/AWS_RESOURCES.md`、`lab/RDS-STATE.md`、`lab/CLUSTER-STATUS.md`、`docs/abuse-baseline.md`、`docs/decisions.md`、`docs/SECURITY-BASELINE.md`、`docs/IAC-STATE.md`、`docs/GITIGNORE-NOTE.md`、`docs/ONCALL-CHEATSHEET.md`
> 鐵律：**本文件與任何提交物不含任何金鑰／密鑰／token／密碼值**（與 SECURITY-BASELINE.md 同一原則）。文件只記錄「有哪些密鑰、放在哪、如何輪換」。

## 1. 密鑰清單與存放位置

| # | 密鑰／憑證 | 識別方式 | 存放位置 | 現況備註 |
|---|---|---|---|---|
| 1 | AWS 帳號存取憑證（CLI） | Profile `hwyuan` | 本機 `~/.aws/credentials`（Learner Lab 配發） | 屬 Lab session 性质，隨 Lab 期限失效；不入库、不入文件 |
| 2 | RDS master 密碼（`portal`@`hwyuan-portal-db`） | Secrets Manager secret，ID 形如 `rds!db-...` | AWS Secrets Manager（建立時 `--manage-master-user-password`，由 AWS 管理） | 任何文件、程式碼、IaC 皆不含明文；應用組態僅透過 `DATABASE_URL` 環境變數於部署時注入 |
| 3 | RDS 連線資訊（endpoint／port／VPC 位置） | `hwyuan-portal-db.ceq66laflodq.us-west-2.rds.amazonaws.com:5432` | 非密鑰，可記錄；記錄於 `lab/RDS-STATE.md`、`docs/IAC-STATE.md` | endpoint 本身非秘密，但搭配密碼即為完整連線憑據；RDS 僅 VPC 內可達（Publicly Accessible=false） |
| 4 | Cognito app client（`hwyuan-portal-client`） | ClientId `43imsqu445q9202lagpnidgnu1` | AWS Cognito（user pool `hwyuan-tenants`／`us-west-2_XAPWZNwj1`） | **無 client secret**（SRP-only：`ALLOW_USER_SRP_AUTH`＋`ALLOW_REFRESH_TOKEN_AUTH`），故不存在「client secret 密鑰」；ClientId 本身為公開識別碼，非秘密 |
| 5 | ECR 推送／拉取憑證 | 短期 token（`aws ecr get-login-password`，有效期間約 12 小時） | 不落盤；每次由 CLI 向 ECR 換取後直接管線給 `docker login` | repo：`hwyuan-portal-backend`、`hwyuan-portal-frontend` |
| 6 | Kubernetes kubeconfig（RKE2 cluster） | `lab/kubeconfig.yaml` | 本機檔案，權限 `600`（`-rw-------`） | 內含 client 憑證／token，等同 cluster admin 密鑰；見 §3 保護規則 |
| 7 | 後端應用密鑰（DB 連線、Cognito 參數等） | 環境變數 | 部署環境注入（`hwyuan-portal/backend/app/config.py`：全部讀 env 或 Secrets Manager，無任何硬編碼） | 本機開發預設 `sqlite:///./dev.db`，僅限 dev/test；正式必須走 RDS＋Secrets Manager |
| 8 | Terraform state 與 vars | `*.tfstate`、`*.tfvars` | 各 repo `.gitignore` 排除（見 `docs/GITIGNORE-NOTE.md`）；Learner Lab 內未使用 remote backend | state 可能含敏感中繼資料，禁止提交、禁止任意分享 |

## 2. 設計原則（已定案者）

1. **優先委託受管服務**：RDS 密碼交給 Secrets Manager（AWS 管理生命週期）；ECR 用短期 token；Cognito 設計成無 client secret。凡「可以不要密鑰」的就不要密鑰。
2. **應用只認環境變數**：`config.py` 明确声明所有 secrets 來自環境變數或 Secrets Manager，程式碼零硬編碼；`.env.example` 類範例檔可入庫，實際 `.env` 一律不入庫。
3. **文件與程式碼分離秘密**：文件只寫資源識別碼（ARN、endpoint、identifier），不寫任何 secret 值；此原則已於 SECURITY-BASELINE.md、ONCALL-CHEATSHEET.md、RDS-STATE.md 實踐。
4. **入庫防護**：6 個 repo 均已補 `.gitignore`，規則含 `.env`、`.env.*`（保留 `.env.example`）、`kubeconfig*`、`*.pem`、`*.key`、`*.tfstate`、`*.tfvars`；gitops repo 另加 secrets.yaml 規則（見 GITIGNORE-NOTE.md）。

## 3. 本機敏感檔案保護規則

- `~/.aws/credentials`：OS 權限收緊（建议 `600`），不复制、不截圖、不貼入任何文件或聊天記錄。
- `lab/kubeconfig.yaml`：保持 `600`；僅本機操作使用；若需給他人／他機，改用重新產發的憑證而非直接轉發檔案。
- 任何 `.env`、憑證檔：只放工作目錄，不提交；若誤提交，立即輪換該憑證（不是只刪 commit）。
- 指令習慣：需要顯示 secret 的指令（如 `get-secret-value`）只在交互終端執行，輸出**不**存入 repo 內任何檔案。

## 4. 輪換（rotation）程序

| 密鑰 | 輪換方式 | 週期建議 |
|---|---|---|
| RDS master 密碼 | Secrets Manager 支援 rotation：`aws secretsmanager rotate-secret --secret-id <rds!db-...>`（可設自動輪換 Lambda）；手動方式為 `aws rds modify-db-instance --master-user-password ...` 後同步更新 secret | 90 天或離職／外包事件時立即 |
| ECR token | 天然短期（約 12 小時），每次 `aws ecr get-login-password` 即新憑證，无需額外輪換 | 自動 |
| Cognito | 設計上無 client secret 可輪換；user password 政策（複雜度、過期）由 pool 設定管理 | 跟隨政策 |
| kubeconfig | Learner Lab 內憑證隨 Lab 期限失效；正式環境以 cluster 憑證重發（RKE2 certificate 管理）取代轉發 | 随集群憑證週期 |
| AWS Lab 憑證 | Learner Lab session 到期自動失效；正式帳號採 IAM Identity Center／短期憑證，不使用長期 access key | 依正式帳號規範 |
| 後端 env secrets | 部署管線更新環境變數後滾動重啟 pods；正式環境建議改由 IRSA＋Secrets Manager 直接取用（Learner Lab 無法建 IAM role，此項留待正式帳號，見 decisions.md／IAC-STATE.md） | 与 RDS 輪換同步 |

## 5. 注意事項（紅線）

1. **禁止**把任何 secret 值寫入：本 repo 任何檔案、commit message、issue、文件、截圖。
2. **禁止**在 Learner Lab 外分享 kubeconfig 或 AWS 憑證；Lab 帳號本身即為共享練習環境，資源隨時可能回收。
3. RDS 密碼取出指令（`aws secretsmanager get-secret-value --secret-id rds!db-...`）僅限具 authorized 之人交互執行；IAC-STATE.md 已註記此 secret 位置為 IaC 重構時必須保留的事項。
4. Terraform state 若含 secret（如 resources 屬性），不得提交；正式環境應使用加密 remote backend（S3＋KMS）＋ state locking。
5. 正式上線前的缺口（記錄於 abuse-baseline.md／decisions.md）：Learner Lab 不能建 IAM role，故 IRSA、GitHub OIDC 皆無法驗證；正式帳號上線時，所有 cluster 內密鑰注入應改走 IRSA，而非 env 明文。
6. 发生疑似外洩（檔案被誤提交、kubeconfig 外流、Lab 憑證被他人使用）時：先輪換、後追查；順序不可顛倒。

## 6. 快速查閱（不含任何秘密值）

```bash
export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2 AWS_PAGER=""

# 列出本專案的 Secrets Manager secrets（只列名稱，不列值）
aws secretsmanager list-secrets --query 'SecretList[].Name'

# 查看 RDS secret 中繼資料（engine、username；不含明文時才安全）
aws secretsmanager describe-secret --secret-id <rds!db-...>

# ECR 登入（token 短期，自動過期）
aws ecr get-login-password --region us-west-2 | docker login --username AWS --password-stdin 175827184138.dkr.ecr.us-west-2.amazonaws.com

# K8s 操作固定入口
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
```

> 本檔刻意不含：任何密碼、token、client secret、private key 值。所有指向秘密的位置僅以識別碼（secret ID 形如、ARN、檔案路徑）表示。
