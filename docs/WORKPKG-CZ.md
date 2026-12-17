# 工作包 CZ：全 repo 金鑰外洩掃描＋.gitignore 檢查（WORKPKG-CZ）

> 日期：2026-12-16｜掃描範圍：`/home/ubuntu/hwyuan/`（6 repos＋docs＋lab＋plan＋scripts）
> 鐵律：本檔**不含任何金鑰／token／密碼值**；所有命中一律以 `[REDACTED]` 或形狀描述表示（與 `docs/SECRETS-MANAGEMENT.md`、`docs/SECURITY-BASELINE.md` 同一原則）。

## 1. 結論（TL;DR）

1. **無 AKIA／ASIA 等 AWS 長期存取金鑰命中**：全 tree（排除 `.venv`、`node_modules`、`.terraform`、`.pytest_cache`、`__pycache__`、binary）以 15 組 regex 掃描 904 個檔案，`AKIA[0-9A-Z]{16}` 等模式**零命中**。亦無 JWT（`eyJ...`）、GitHub token（`ghp_` 等）、OpenAI style（`sk-`）、Slack token（`xox*`）、含密碼的 DB 連線字串命中。
2. **唯一兩處「真」敏感值**，均在 `lab/`，且皆為已知、已文件化之 Lab 風險：
   - `lab/kubeconfig.yaml`：含 client 憑證／金鑰（chmod `600` 已確認），符合 SECRETS-MANAGEMENT.md §1#6 登記位置。
   - `lab/control-userdata.sh:22` 與 `lab/worker-userdata.sh:19`：同一組 RKE2 cluster token（21 字元，server/agent 共用；以 sha256 比對確認兩檔值相同，值本身未顯示）。`docs/RKE2-FINAL-DECISION.md:35` 已明文登記「Lab 現況 token 寫在 userdata（已知風險，僅 Lab 可接受）」。
3. **61 筆 regex 命中中，54 筆判定為假陽性**（上游 CRD 文件字串、佔位符、變數引用、測試執行期產生金鑰、command substitution 等），逐項判定見 §3。真命中為 7 筆（3 個檔案位置；同一行可同時命中兩個模式）。
4. **`.gitignore` 覆蓋**：6 個 repo 根層 `.gitignore` 均已含 `kubeconfig*`；`*.tfstate`／`*.tfvars` 見 §4 矩陣。**主要缺口：`lab/` 與 repo 根層 `/home/ubuntu/hwyuan/` 完全沒有 `.gitignore`**，而 `lab/kubeconfig.yaml` 與含真 token 的 userdata 腳本恰在 `lab/`——若日後在根層或 `lab/` 執行 `git init`＋`git add .`，两者都會被提交。
5. 目前**所有目錄皆無 `.git/`**（9 個目錄檢查皆無），即尚無任何版本歷史；上述缺口屬「預防性」而非「已外洩」。全 tree 亦無任何 `*.tfstate`、`*.tfvars`、`*.pem`、`*.key`、`.env` 檔案存在（實查為零）。

## 2. 掃描方法

- 工具：Python `os.walk`＋`re`（bytes regex），排除目錄：`.venv`、`node_modules`、`.terraform`、`.git`、`.pytest_cache`、`__pycache__`、`dist`、`build`、`.next`；跳過 binary 附檔名與 >5MB 檔案。
- 掃描檔案數：**904**；命中（去重 path×line×pattern 後）：**61**。
- 模式清單（15 組）：

| # | 模式 | 命中數 |
|---|---|---|
| 1 | `AKIA/ASIA/AROA/AIDA/ANPA/ANVA`＋16 碼（AWS access key id） | 0 |
| 2 | `aws_secret_access_key`（字樣） | 7 |
| 3 | `aws_session_token`（字樣） | 4 |
| 4 | `-----BEGIN ... PRIVATE KEY-----` | 2 |
| 5 | `password/passwd/pwd` 指派 | 6 |
| 6 | `client_secret/secret_key/api_key/access_token` 指派 | 4 |
| 7 | `token:` 指派（值 ≥16 碼） | 5 |
| 8 | JWT（`eyJ...` 三段式） | 0 |
| 9 | GitHub token（`ghp_` 等） | 0 |
| 10 | OpenAI style（`sk-`） | 0 |
| 11 | Slack token（`xox*`） | 0 |
| 12 | 含密碼 DB 連線字串（postgres/mysql/mongo/redis） | 0 |
| 13 | `private_key` 指派 | 3 |
| 14 | kubeconfig 敏感欄位列（`token:`／`client-key-data:`／`client-certificate-data:`／`certificate-authority-data:`） | 30 |
| 15 | `Bearer <token>` | 0 |

- 判定方法：逐筆看上下文（值一律遮罩），必要時以 sha256 比對值是否相同、以字元類別（長度／首字元／是否 `$VAR` 樣式）判形狀，**不輸出任何值**。

## 3. 命中明細與判定

### 3.1 真敏感（2 類秘密值、3 個檔案、7 筆命中；皆為已知風險）

| 位置 | 內容（遮罩） | 判定 | 依據 |
|---|---|---|---|
| `lab/kubeconfig.yaml`（L4 `certificate-authority-data`、L17 `client-certificate-data`、L18 `client-key-data`，值皆 `[REDACTED]`，base64 長分別約 760／1572／304） | 完整 kubeconfig（CA＋client 憑證＋client 金鑰） | **真**：等同 cluster admin 憑證 | 檔案權限 `-rw-------`（600）已實查符合；SECRETS-MANAGEMENT.md §1#6、§3 已登記保護規則。**但 `lab/` 無 `.gitignore` 覆蓋（見 §4 缺口）** |
| `lab/control-userdata.sh:22`、`lab/worker-userdata.sh:19`：`token: [REDACTED]`（21 字元，兩檔同值，sha256 前 12 碼比對相同） | RKE2 cluster token（server/agent 共用） | **真**：可註冊節點joining cluster | RKE2-FINAL-DECISION.md:35 已登記為 Lab 已知風險；Learner Lab 期限到期即失效。**但 `lab/` 無 `.gitignore` 覆蓋** |

### 3.2 假陽性（54 筆，分組列出）

| 分組 | 位置 | 判定理由 |
|---|---|---|
| 上游 CRD 文件字串（`private_key_block` ×2、`aws_secret_key_word` ×4、`aws_session_token` ×4、`kubeconfig_token_line` ×20，共 30 筆） | `hwyuan-gitops/platform/external-secrets/manifests.yaml`（L2883/2884、8321/8322、18957/18958、23422/23423、9765、24866，及 20 處 `token:` 欄位） | 全部為 external-secrets chart 的 CRD schema `description` 文字：含金鑰結構**佔位符**（`<private-key>`、`<public-key-id>`、`<[REDACTED]>`）與欄位說明（"Secret Access Key, which is used to authenticate..."），無任何實際值 |
| env 變數名引用 | `hwyuan-gitops/platform/ebs-csi/manifests.yaml:853` | `- name: AWS_SECRET_ACCESS_KEY` 為 env 變數名，值来自 `secretKeyRef`（`aws-secret`/`access_key`），無明文 |
| 假 credentials（測試用） | `hwyuan-site/README.md:149` | `AWS_ACCESS_KEY_ID=*** `AWS_SECRET_ACCESS_KEY=*** L147 註解明寫「假 credentials＋endpoint-url」，配合 local moto server 使用；非 AKIA 格式 |
| 文件敘述扫描結果 | `docs/phase3/launch-checklist.md:74` | 描述工作包 AH 掃描模式名稱（AKIA／PRIVATE KEY 字樣），非值 |
| command substitution | `lab/BACKEND-REDEPLOY.md:53`、`hwyuan-portal/lab/BACKEND-REDEPLOY.md:53`、`docs/WORKPKG-AB.md:64` | `--docker-password=$(aws ecr get-login-password ...)`：密碼由 CLI 執行期取得，檔內無明文 |
| 文件註解 | `docs/windows/2.16-ecr-pull.md:140` | `auth = base64(user=AWS, [REDACTED authorization token>)` 為說明文字，且註明「控制器运行时产生，不落文件」 |
| 程式碼欄位定義 | `hwyuan-portal/backend/app/routers/registry_credentials.py:34` | pydantic `password: str = Field(min_length=1, max_length=1024)`：欄位定義，無值 |
| Terraform 變數引用 | `hwyuan-infra/terraform/modules/rds/main.tf:130` | `var.master_password != null ? null : var.master_password`：變數引用，無明文（RDS 密碼走 Secrets Manager，見 SECRETS-MANAGEMENT.md §1#2） |
| 佔位符 | `lab/ALB-AUTH-TEST.md:54`、`docs/WORKPKG-BY.md:60` | `ClientSecret=<於此交互填入>`／`<執行時填入>`；WORKPKG-BY.md:62 明文「ClientSecret 於建立時传入、不寫入任何文件」 |
| 截斷 claims 輸出 | `lab/COGNITO-TEST.md:69` | `AccessToken: sig verified, claims: {...}`：僅印 claims 結構，sub 已截斷為 `28e123b0-...`；L74 明文「token 值本身依全域規則未寫入本文件」 |
| 前端 token 處理程式碼 | `hwyuan-portal/frontend/app/login/page.tsx:47`、`lib/auth.ts:65,97`、`components/AdminShell.tsx:20` | `localStorage`／URL fragment 之 token 存取程式碼（`const token = ...`、`#id_token=` 註解），無硬編碼值 |
| 測試執行期產生金鑰 | `hwyuan-portal/backend/tests/test_cognito_jwt.py:66,153,207` | `rsa.generate_private_key(...)` 運行期產生測試 RSA key（檔頭註明「測試用金鑰：執行期產生，不寫入檔案」），非真实憑證 |
| Terraform 模板變數 | `hwyuan-infra/terraform/lab-cluster{,3}/templates/{control,worker}-userdata.sh.tftpl`（4 檔，`token: $RKE2_TOKEN` 樣式，11 字元 shell 變數） | 值為 `$RKE2_TOKEN` shell 變數引用，由 `templatefile()` 注入 `var.rke2_token`（`main.tf` 標記 `sensitive = true`），檔內無明文 |
| 文件佔位符 | `docs/RKE2-FINAL-DECISION.md:41` | `token: <注入>`：示意圖佔位符 |

### 3.3 零命中確認

- AWS 長期金鑰（AKIA 等）、JWT、GitHub/OpenAI/Slack token、含密碼 DB 連線字串、`Bearer` token：**全 tree 零命中**。
- 檔案系统層面：全 tree 無 `*.tfstate`、`*.tfstate.*`、`*.tfvars`、`*.pem`、`*.key`、`.env`、`.env.*`、`id_rsa*`、`*.p12/pfx` 檔案（實查零筆）；唯一敏感命名檔案為 `lab/kubeconfig.yaml`。

## 4. `.gitignore` 覆蓋檢查

各 repo 根層 `.gitignore` 實查（行號為關鍵規則）：

| repo | `kubeconfig*` | `*.tfstate` | `*.tfvars` | `.env` | `*.pem`/`*.key` | 備註 |
|---|---|---|---|---|---|---|
| `hwyuan-charts` | ✅（L9） | ❌ | ❌ | ✅ | ✅ | 無 terraform，tfstate/tfvars 缺口風險低 |
| `hwyuan-gitops` | ✅（L5） | ✅（L12-13） | ❌ | ✅ | ✅ | tfvars 未列（gitops 無 vars 檔，低风险） |
| `hwyuan-infra` | ✅（L13） | ✅（L3-4） | ✅（L5-6，保留 `!*.tfvars.example`） | ✅ | ✅ | **覆蓋完整** |
| `hwyuan-operators` | ✅（L11） | ✅（L26-27） | ❌ | ✅ | ✅ | tfvars 未列（無 vars 檔，低风险） |
| `hwyuan-portal`（根） | ✅（L16） | ❌ | ❌ | ✅ | ✅ | 子層 `backend/.gitignore`、`frontend/.gitignore` 僅含 venv/node_modules 等；git 會併同根層規則生效，kubeconfig/.env/pem 已由根層覆蓋；無 terraform |
| `hwyuan-site` | ✅（L17） | ✅（L6-7） | ✅（L8-9） | ✅ | ✅ | **覆蓋完整** |
| **`lab/`** | **❌ 無 `.gitignore`** | — | — | — | — | **缺口**：`kubeconfig.yaml`（真憑證）＋userdata 脚本（真 token）在此，無任何 ignore  protection |
| **根層 `/home/ubuntu/hwyuan/`** | **❌ 無 `.gitignore`** | — | — | — | — | **缺口**：若根層 `git init`，`lab/` 全部內容（含 kubeconfig）可被提交 |

补充事實：9 個目錄（6 repos＋lab＋plan＋scripts＋docs 所在根）**目前皆無 `.git/`**，故上述缺口屬預防性發現，尚未發生實際提交外洩。

## 5. 建議（不在本工作包執行，僅記錄）

1. 補 `lab/.gitignore`（至少：`kubeconfig*`、`*.yaml` 中敏感檔、`*userdata*.sh` 或改为 token 由環境注入）與根層 `/home/ubuntu/hwyuan/.gitignore`；在補上之前，**勿對 `lab/` 或根層執行 `git init`＋`git add .`**。
2. `lab/control-userdata.sh`／`worker-userdata.sh` 的硬編碼 token：仿照 `hwyuan-infra` 模板做法（`$RKE2_TOKEN`＋`sensitive` 變數注入），或至少加註「本檔含 cluster token，禁止入庫」並確保 ignore 覆蓋。依 SECRETS-MANAGEMENT.md §5#6：若發生誤提交，先輪換（重發 kubelet token／重建憑證）後追查。
3. `hwyuan-charts`、`hwyuan-gitops`、`hwyuan-operators`、`hwyuan-portal` 補 `*.tfvars`（與 `!*.tfvars.example`）規則，使 6 repo 齊一致（低風險，僅一致性）。
4. 重跑方式：本掃描為一次性快照；重跑時沿用 §2 之排除清單與遮罩原則（掃描輸出本身不得含 secret 值）。

## 6. 統計總表

| 項目 | 數值 |
|---|---|
| 掃描檔案數 | 904 |
| regex 命中（去重 path×line×pattern 後） | 61 |
| 真敏感命中 | 7 筆（3 個檔案位置：`lab/kubeconfig.yaml`、2 支 userdata 腳本；部分行同時命中 2 個模式） |
| 假陽性 | 54 筆（§3.2 分組） |
| 零命中模式 | 7 組（AWS access key id、JWT、GitHub、OpenAI、Slack、含密碼 DB URL、Bearer） |
| 存在之敏感命名檔案 | 1（`lab/kubeconfig.yaml`，chmod 600） |
| `.gitignore` 缺口 | 2（`lab/`、根層） |

> 本檔刻意不含：任何 token、密碼、憑證、private key 值。所有指向秘密的位置僅以路徑＋行號＋形状描述表示。
