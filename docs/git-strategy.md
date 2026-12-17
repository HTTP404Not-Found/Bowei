# Git 初始化策略（BL-075）

> 日期：2026-12-16（Asia/Taipei）｜狀態：**設計定案，尚未執行**
> 本文件只定義策略與後續 runbook；本包**未執行** `git init`、`git add`、`git commit`、`git push`，workspace 內 `.git/` 數量仍為 0。
> 依據：`docs/BACKLOG.md`（BL-075）、`docs/WORKPKG-CZ.md`、`docs/WORKPKG-DX.md`、`docs/GITIGNORE-NOTE.md`、`docs/CI.md`、`docs/CONTRIBUTING.md`、`docs/SECRETS-MANAGEMENT.md`
> 鐵律：本文件不含任何金鑰／token／密碼值；不刪除、不搬移任何檔案；所有會改變狀態的指令均保留給後續工作包執行。

---

## 0. 決策摘要

| 項目 | 決策 |
|---|---|
| 邊界 | **7 個獨立 repo**：6 個產品 repo（`hwyuan-charts`、`hwyuan-gitops`、`hwyuan-infra`、`hwyuan-operators`、`hwyuan-portal`、`hwyuan-site`）各自一個 `.git`；根目錄另立一個 workspace repo（建議名 `hwyuan-workspace`，只收 docs／plan／scripts／lab 等）。 |
| 根層處理 | **排除策略**：根 `.gitignore` 追加 `/hwyuan-charts/`～`/hwyuan-site/` 六行，讓 workspace repo 完全不看六個產品 repo 目錄。**不採 mono-repo、v1 不採 submodule**。 |
| 根 `.gitignore` 前置 | 上述六行**目前尚未存在**（本包只寫兩份新文件，不能改 `.gitignore`）；init 前必須先補，否則根 repo 會把 6 個 repo 共 709 檔全部納入（實測 1,106 檔 vs 排除後 397 檔）。 |
| 敏感排除 | 沿用 CZ／DX 已補的 `.gitignore`／`lab/.gitignore`；乾跑實測 13 個哨兵路徑全部 IGNORED（kubeconfig、兩支 userdata、token_meta、pw_fingerprint、.sg_id、.terraform、dev.db、.next、.env、tfstate、tfvars、secrets.yaml）。 |
| 體積 | 7 邊界合計可入庫 **1,106 檔／29.11 MB**；被 ignore 的 `.terraform`（合計約 9.8 GB）、`node_modules`（318 MB）、`.next`（74 MB）、`.venv`（127 MB＋74 MB）不進 Git，無須 LFS。 |
| 覆核 | 首次 `git add` 前先做 `git status --ignored --short --untracked-files=all` 分類、`git check-ignore -v` 哨兵、反向 `git ls-files` 檢查；基準計數見 §4.5。 |
| CI | 6 個 repo 既有 8 支 workflow 留在各自 repo 根即可直接接 GitHub Actions；workspace repo 建議新增 `docs-ci.yml`（ignore-guard＋secret-scan，**尚未建立**）。首次 push 前先設好 `production` environment 與 site 變數，否則 infra／site 第一次 push 就觸發 apply／deploy。 |
| 紅線 | 禁止 `git clean -fdx`／`-fdX`（會刪被 ignore 的 `lab/kubeconfig.yaml`）；禁止 `git add -f`；self-hosted runner 工作目錄不得指到 `/home/ubuntu/hwyuan`。 |

---

## 1. 現況盤點（量測時點：2026-12-16 16:05–16:07 CST）

- `git --version`：2.43.0；全域 `init.defaultBranch = main`；全域 git 身分已設定（不影響策略）。
- **`.git/` 數量：0**（`find /home/ubuntu/hwyuan -maxdepth 3 -type d -name .git` 無結果）；尚無任何版本歷史。
- 頂層有 6 個產品 repo、`docs/`、`plan/`、`scripts/`、`lab/`、`README.md`、`STATUS-MATRIX.md`、根 `.gitignore`。
- 6 個 repo 根都有 `.gitignore`；`hwyuan-portal` 另有 `backend/.gitignore`、`frontend/.gitignore`；`lab/` 有 `lab/.gitignore`；根層有 `.gitignore`。合計 7 個邊界檔案。
- 6 個 repo 共 8 支 workflow（全部在各自 repo 的 `.github/workflows/`）：

| Repo | workflow 檔 | workflow name | 觸發 | jobs |
|---|---|---|---|---|
| hwyuan-charts | `helm.yml` | `helm` | PR／push main（paths `charts/**`、workflow） | `lint-and-template`（matrix 3 charts） |
| hwyuan-gitops | `validate.yml` | `gitops-validate` | PR／push main | `yaml-lint`、`kustomize`、`kyverno` |
| hwyuan-infra | `terraform.yml` | `terraform` | PR／push main（paths `terraform/**`、workflow） | `check`、`plan`、`apply` |
| hwyuan-operators | `tests.yml` | `operators-tests` | PR／push main | `python`（matrix 12 元件）、`go` |
| hwyuan-operators | `isolation-test.yml` | `isolation-test-schedule` | schedule 16:30 UTC＋`workflow_dispatch` | `isolation-test` |
| hwyuan-operators | `exposure-scan.yml` | `exposure-scan-schedule` | schedule 17:00 UTC＋`workflow_dispatch` | `exposure-scan` |
| hwyuan-portal | `ci.yml` | `portal-ci` | PR／push main（paths `backend/**`、`frontend/**`、workflow） | `backend`、`frontend` |
| hwyuan-site | `deploy.yml` | `site` | PR／push main（paths `site/**`、`diagrams/**`、workflow） | `check`、`deploy` |

- 磁碟現況（主要被 ignore 的產物）：`hwyuan-infra/terraform` 9.2 GB（各層 `.terraform/` provider 二進位）、`hwyuan-site/terraform/.terraform` 643 MB、`hwyuan-portal/frontend/node_modules` 318 MB、`hwyuan-portal/backend/.venv` 127 MB、`hwyuan-portal/frontend/.next` 74 MB、`lab/cognito-test/.venv` 74 MB。
- 已知敏感檔案（CZ §3.1）：`lab/kubeconfig.yaml`（CA＋client 憑證/金鑰）、`lab/control-userdata.sh` 與 `lab/worker-userdata.sh`（硬編碼 RKE2 cluster token）。三者皆已被 `.gitignore` 覆蓋（乾跑確認，見 §4）。
- 根 `.gitignore`（WORKPKG-DX 新增）已含秘密形狀、lab 特定產物、`tests/logs/`、`*.tfstate`、`*.tfvars` 等，但**沒有**六個產品 repo 目錄、也沒有 `.terraform/`；這是本次策略要補的唯一缺口。

---

## 2. 邊界設計

### 2.1 方案比較

| 方案 | 做法 | 優點 | 缺點／成本 | 判定 |
|---|---|---|---|---|
| **A. 7 個獨立 repo（排除策略）** | 6 個產品 repo 各自 `git init`；根目錄另立 workspace repo，`.gitignore` 以 `/hwyuan-*/` 六行排除產品 repo | 與現有 8 支 workflow（都在各 repo 根）、Argo CD repoURL、映像 build context、Go module 根完全相容；CI／權限／release 各自獨立；workspace 可設 private 避免內部文件外流；不需改任何 workflow | 跨 repo 變更要拆 PR；workspace repo 不釘住產品 repo 的 SHA | **採用** |
| B. 根 mono-repo | 只在根目錄一個 `.git`，6 個 repo 變成一般目錄 | 單一 clone、跨 repo 一次 PR | 需把 8 支 workflow 全部搬進根 `.github/workflows/` 並改寫 `paths`／`working-directory`（如 `go-version-file`、`cache-dependency-path`、terraform 工作目錄）；GitHub 只讀 repo 根 workflow，子目錄 workflow 不會跑；infra 與 site 共用 `production` environment 造成審核耦合；11 GB 工作區與產品碼混在一起；lab／營運文件會跟著產品 repo 外流 | 不採用 |
| C. 根 repo＋6 submodule | 根 repo 用 `.gitmodules` 釘住六個 gitlink | 可重現的 SHA pin、單一 clone | 必須先有 6 個 remote（任務 0.7 尚未開始）；`.gitmodules`／gitlink 增加操作摩擦；root CI 仍不會執行 submodule 內的 workflow；contributor 需 `--recurse-submodules`；現在還沒有 tag／release 可釘，效益是空的 | v1 不採用；條件見 §2.4 |

### 2.2 定案邊界圖

```text
/home/ubuntu/hwyuan/                ← 根 workspace repo 的 .git（docs/plan/scripts/lab）
├── .gitignore                      ← 追加 6 條 /hwyuan-*/（待後續工作包；本包未改）
├── README.md、STATUS-MATRIX.md
├── docs/                           ← 入 workspace repo
├── plan/                           ← 入 workspace repo
├── scripts/                        ← 入 workspace repo
├── lab/                            ← 入 workspace repo（敏感檔由 lab/.gitignore 排除）
├── hwyuan-charts/.git              ← 產品 repo ①
├── hwyuan-gitops/.git              ← 產品 repo ②
├── hwyuan-infra/.git               ← 產品 repo ③
├── hwyuan-operators/.git           ← 產品 repo ④
├── hwyuan-portal/.git              ← 產品 repo ⑤
└── hwyuan-site/.git                ← 產品 repo ⑥
```

- 產品 repo 的 `.github/workflows/`、`STATUS.md`、`VERIFY.md` **全部留在原目錄**，不搬移。
- 根 workspace repo 的 `.git` 只看得到 7 條邊界中的第一條；六個 `/hwyuan-*/` 由 ignore 規則完全遮蔽。

### 2.3 各邊界收納範圍

| 邊界（repo 根） | 收納 | 排除／注意 |
|---|---|---|
| `/home/ubuntu/hwyuan/.git`（workspace） | `docs/**`、`plan/**`、`scripts/**`、`lab/**`（快照 74 檔）、`README.md`、`STATUS-MATRIX.md`、根 `.gitignore`、`lab/.gitignore` | 六個產品 repo 目錄；`lab/kubeconfig*`、`lab/*userdata*.sh`、`*.pem`、`*.key`、`.env*`、`*.tfstate*`、`*.tfvars`、`.venv/`、`node_modules/`、`.next/`、`__pycache__/`、`.pytest_cache/`、`tests/logs/`、`logs/` |
| `hwyuan-charts/.git` | `charts/**`、`.github/workflows/helm.yml`、`README.md`、`STATUS.md`、`VERIFY.md`、`.gitignore` | `*.tgz`、`charts/*.lock`、祕密形狀、快取 |
| `hwyuan-gitops/.git` | `bootstrap/**`、`platform/**`、`policies/**`、`tests/**`、`docs/**`（5 份 WORKPKG＋1 份 doc）、workflow、狀態文件 | `secrets.yaml`、祕密形狀、快取 |
| `hwyuan-infra/.git` | `terraform/**`（原始碼與 `.terraform.lock.hcl`）、`scripts/**`、workflow、狀態文件 | `.terraform/`（9.2 GB）、`*.tfstate*`、`*.tfvars`、`crash.log`、祕密形狀 |
| `hwyuan-operators/.git` | 12 個 Python 元件、Go 根（`go.mod`、`node-attestor/`、`compose-converter/`）、`tests/**`、`manifests/**`、`Makefile`、3 支 workflow | `.venv/`、`__pycache__/`、`.pytest_cache/`、`tests/logs/`、`bin/`、`vendor/`、`cover.out`、`*.test` |
| `hwyuan-portal/.git` | `backend/**`、`frontend/**`、`deploy/**`、`lab/**`（portal 自己的 lab 筆記）、workflow | `backend/dev.db`、`frontend/*.tsbuildinfo`（子層 `.gitignore` 已涵蓋）、`.venv/`、`node_modules/`、`.next/`、`dist/`、`build/` |
| `hwyuan-site/.git` | `site/**`、`diagrams/**`、`screenshots/**`（8 張 PNG，約 6.1 MB）、`terraform/**` 原始碼、`tools/**`、workflow | `.terraform/`（643 MB）、`tools/node_modules/`、祕密形狀 |

> 文件邊界註記：`docs/` 與 `hwyuan-gitops/docs/` 目前各有一套 WORKPKG 文件（gitops 內有 `WORKPKG-BL.md`、`BT`、`DL`、`F`、`Y` 與 `kata-runtimeclass.md`，不在根 `docs/`）。本策略不搬移檔案；這些檔案歸 gitops repo 所有，根 workspace 不重複收錄。

### 2.4 為何 v1 不用 submodule

1. submodule 需要先有 6 個 remote URL；`hwyuan-gitops` 目前仍是 `REPLACE_OWNER` 佔位（任務 0.7 未開始）。
2. `.gitmodules` 與 gitlink 會讓現有工作區操作變複雜（commit 後還要更新指標），且 GitHub 不會執行 submodule 內的 workflow，CI 仍各自為政。
3. 現在還沒有 release／tag，pin SHA 沒有實際消費端（Argo CD／部署尚未接上）。
4. **重新評估條件**：當 6 個 GitHub repo 都存在、且 owner 需要「一份可重現的版本快照」時再考慮；遷移做法是移除根 `.gitignore` 的 `/hwyuan-*/` 六行，再 `git submodule add <url> <path>`（或另開一個 manifest repo，不改現有邊界）。

### 2.5 敏感檔案排除清單

| 類別 | 檔案／pattern | 生效邊界 | 備註 |
|---|---|---|---|
| Kubernetes 憑證 | `kubeconfig*` | 全部 7 個 | `lab/kubeconfig.yaml` 含 CA＋client 憑證/金鑰，等於 cluster admin；權限 600 |
| RKE2 cluster token | `*userdata*.sh`（`lab/control-userdata.sh`、`lab/worker-userdata.sh`） | 根、lab | 兩檔內含同一組 cluster token（CZ §3.1，值不記錄）；`hwyuan-infra` 的 `*.tftpl` 模板不匹配此 pattern，可正常入庫（內為 `$RKE2_TOKEN` 變數） |
| Lab 測試產物 | `lab/token_meta.json`、`lab/pw_fingerprint.txt`、`lab/.sg_id` | 根、lab | 非金鑰本體但屬 lab 基礎設施/測試產物，保守排除 |
| 環境變數 | `.env`、`.env.*`（允許 `!.env.example`） | 全部 7 個 | `hwyuan-portal/frontend/.env.example` 實查只有佔位說明，無祕密 |
| 私鑰／憑證 | `*.pem`、`*.key`、`*.p12`、`*.pfx`、`id_rsa*` | 根、lab 完整；6 個產品 repo 僅 `*.pem`、`*.key` | 產品 repo 缺 `p12/pfx/id_rsa` 屬一致性缺口（低風險，建議日後補） |
| Terraform | `.terraform/`、`*.tfstate`、`*.tfstate.*`、`*.tfvars`（允許 `!*.tfvars.example`）、`crash.log` | 6 個產品 repo 皆有；根有 tfstate/tfvars，`.terraform/` 建議防禦性追加 | 目前 workspace 內無任何 tfstate／tfvars 實檔（CZ 實查） |
| GitOps 祕密 | `secrets.yaml` | `hwyuan-gitops` | 任何深度的 `secrets.yaml` 都 ignore |
| 執行期／建置產物 | `.venv/`、`node_modules/`、`.next/`、`dist/`、`build/`、`__pycache__/`、`*.pyc`、`.pytest_cache/`、`tests/logs/`、`logs/` | 全部 7 個 | `hwyuan-portal` 另有 `backend/dev.db`、`frontend/*.tsbuildinfo`；operators 另有 `bin/`、`vendor/`、`cover.out`、`*.test`；charts 另有 `*.tgz`、`charts/*.lock` |
| 邊界遮蔽 | `/hwyuan-charts/`、`/hwyuan-gitops/`、`/hwyuan-infra/`、`/hwyuan-operators/`、`/hwyuan-portal/`、`/hwyuan-site/` | **只有根 `.gitignore`，目前缺** | init 前必須追加；見附錄 A |
| 非祕密但限內部 | 根 `docs/`、`lab/` 含帳號 ID、端點、節點 IP、runbook | workspace repo | 建議 workspace repo 一律 private；6 個產品 repo 上線前也先 private |

- 追蹤白名單：`.env.example`、`*.tfvars.example`、`hwyuan-portal/frontend/.env.example`、`hwyuan-infra/terraform/**/templates/*.tftpl`（僅變數引用）。
- 已核對 `docs/windows/userdata/windows-rke2-agent.ps1`：內容註明 token 由 SSM 外部交付、檔內不含 token，可入庫。
- 以目前規則乾跑，7 個邊界的追蹤候選清單中**沒有**任何符合敏感命名的檔案（見 §4.4）。

---

## 3. 初始化 Runbook（設計，尚未執行）

> 以下指令供後續工作包在 owner 同意後執行；本包沒有執行任何一條。

### 3.1 前置條件（全部滿足才開始）

1. owner 確認 repo owner／名稱：6 個產品 repo 名稱沿用現有目錄；根 repo 建議 `hwyuan-workspace`（remote URL 用 `https://github.com/<OWNER>/<repo>.git` 佔位，**不要把 token 寫進 URL**）。
2. **先改根 `.gitignore`**：追加附錄 A 的六行（＋建議 `.terraform/`）。這是硬性前提；未補就 init 會把六個 repo 全部吞進根 repo。
3. 備份 `lab/kubeconfig.yaml` 到 repo 外（維持 600）；確認 `lab/control-userdata.sh`、`lab/worker-userdata.sh` 不在任何待 commit 清單。
4. 以 §3.2／§4 的乾跑指令確認：根追蹤候選約 397 檔、六個 repo 合計 709 檔；哨兵全部 ignored。
5. 若要直接 push：先完成 §5.3 的 GitHub repo 設定（`production` environment、site variables、runner），否則第一次 push 會觸發 infra `apply` 與 site `deploy`（見 §5.4）。
6. 所有 repo 先設 private；金鑰／runner／Lab 細節不在 repo 內公開。

### 3.2 建議執行順序

**Step 1：六個產品 repo 先各自 init（一次一個，做完再下一個）**

```bash
cd /home/ubuntu/hwyuan/hwyuan-charts
git init -b main
git status --short --untracked-files=all | wc -l     # 對照 §4.5 基準
git add .
git diff --cached --stat | tail -3
git commit -m "chore(charts): 初始化 repo（首次匯入）"
```

其餘五個依序把目錄與 scope 換成 `hwyuan-gitops`→`gitops`、`hwyuan-infra`→`infra`、`hwyuan-operators`→`operators`、`hwyuan-portal`→`portal`、`hwyuan-site`→`site`，commit message 用 `chore(<scope>): 初始化 repo（首次匯入）`。每個 repo commit 前都先跑 §4.2 的檢查。

**Step 2：根 workspace repo 最後 init**

```bash
cd /home/ubuntu/hwyuan
# 確認 .gitignore 已含附錄 A 六行
grep -nE '^/hwyuan-(charts|gitops|infra|operators|portal|site)/$' .gitignore   # 應為 6 行
git init -b main
git status --ignored --short | head -20               # 應看到 !! hwyuan-*/ 六行，不得有 ?? hwyuan-*/
git add .
git diff --cached --name-only | wc -l               # 對照 §4.5 基準（約 397）
git commit -m "chore(workspace): 初始化文件與 lab 紀錄 repo"
```

> 注意：若先 init 根 repo 再 init 產品 repo，根 repo 會把六個目錄視為未追蹤；一旦六個目錄有了 `.git`，根層 `git add .` 會出現 `warning: adding embedded git repository` 並產生沒有 `.gitmodules` 的 gitlink。本策略以「產品 repo 先、根 repo 後」＋邊界 ignore 避免此狀況。

**Step 3：remote 與首次 push（等任務 0.7／owner 解鎖）**

```bash
git remote add origin https://github.com/<OWNER>/hwyuan-<name>.git
git remote -v
git push -u origin main
```

認證走 `gh auth login`／credential helper／SSH key；remote URL 不放 token。

### 3.3 首次 commit 前的檢查門檻

- §4.2 的 `??` 清單與 §4.5 基準一致（容許同時段其他工作包新增的 docs 檔，逐檔判讀）。
- §4.3 哨兵全部 `git check-ignore -v` 命中。
- §4.4 反向檢查無輸出。
- 根 repo 的 `git status --ignored --short` 必須看到 `!! hwyuan-charts/`～`!! hwyuan-site/` 六行（不是 `??`）。
- 六個產品 repo 的 `.github/workflows/` 檔案都在追蹤清單內（`git ls-files .github/workflows`）。

### 3.4 中止與回滾

- 尚未 push 前若要中止：在 owner 同意後移除該層 `.git` 即回到未版控狀態（本包不執行；已 commit 的內容不受影響）。
- 已 push 後要改寫歷史需協調所有 clone；若曾提交祕密，先依 `docs/SECRETS-MANAGEMENT.md` §5#6 **先輪換、後追查**，再清歷史。

### 3.5 常見錯誤

| 錯誤 | 後果 | 預防 |
|---|---|---|
| 根 `.gitignore` 未加六行就 `git init`＋`git add .` | 根 repo 納入六個 repo（709 檔）或產生未宣告 gitlink | §3.1 前置 2；§4.2 檢查 `?? hwyuan-*/` |
| 在 `docs/`、`lab/` 等子目錄誤 `git init` | 多出非預期 `.git`，邊界混亂 | 只在 7 個指定根執行；init 後 `find . -maxdepth 3 -name .git -type d` 應為 7 |
| 用 `git clean -fdx`／`git clean -fdX` 清場 | **刪掉被 ignore 的 `lab/kubeconfig.yaml`、userdata、`.venv` 等** | 工作區全面禁用；kubeconfig 先備份到 repo 外 |
| `git add -f` 繞過 ignore | 敏感檔被強制入庫 | 禁止；CI guard 反向檢查 |
| self-hosted runner 工作目錄設成 `/home/ubuntu/hwyuan` | `actions/checkout` 預設 `clean: true` 會清理工作目錄，可能刪掉 ignored 的 kubeconfig | runner 工作目錄維持預設（`actions-runner/_work/...`），與 workspace 分離 |
| `git config user.name/email` 未設或設成共用身分 | commit 作者不可追 | 各環境先確認 git 身分（目前全域已設） |

---

## 4. `git status --ignored` 覆核流程

### 4.1 無 `.git` 的預演（本包已用的方法；不寫入 workspace）

以暫存 bare repo 指向工作區，**不在** `/home/ubuntu/hwyuan` 建任何 `.git`；只有 `core.excludesFile` 暫存檔用來模擬「待追加的六行」：

```bash
TMP=$(mktemp -d)
git init --bare -q "$TMP/git"
printf '/hwyuan-charts/\n/hwyuan-gitops/\n/hwyuan-infra/\n/hwyuan-operators/\n/hwyuan-portal/\n/hwyuan-site/\n' > "$TMP/exclude"
git --git-dir="$TMP/git" --work-tree=/home/ubuntu/hwyuan \
  -c core.excludesFile="$TMP/exclude" -c core.quotepath=false \
  status --ignored --short --untracked-files=all
```

- 結果（16:06 CST）：`??` **397** 行、`!!` **18,993** 行，合計 19,390 檔；執行時間約 0.1 秒。
- 不加 `core.excludesFile` 時：`??` **1,106** 行——等於 397＋六個 repo 的 709 檔，證明邊界 ignore 的必要性。
- 預演只讀取工作區；臨時檔在 profile 的 cache scratch 目錄，不在 repo 內。

### 4.2 init 後、`git add` 前（必做）

```bash
cd <repo 根>
git status --ignored --short --untracked-files=all > /tmp/gs-ignored.txt
grep -c '^??' /tmp/gs-ignored.txt
grep -c '^!!' /tmp/gs-ignored.txt
grep '^??' /tmp/gs-ignored.txt | grep -Ei 'kubeconfig|userdata|\.env|\.pem$|\.key$|\.tfstate|\.tfvars|token_meta|pw_fingerprint|\.sg_id|node_modules|\.venv|\.next|dev\.db' && echo "STOP: 敏感/產物檔未 ignore" || true
```

判讀規則：

1. 每條 `??` 都是「即將被 commit」的檔案；數量與清單要對照 §4.5 基準，多出的檔案逐一判讀。
2. `!!` 代表 ignore 生效；不需逐條讀完（根 repo 約 1.9 萬條），但要確認**關鍵目錄**在 `!!` 裡。
3. 根 repo 用不帶 `-uall` 的 `git status --ignored --short` 快速看（輸出只有 20 行）：應有 `!! hwyuan-charts/`…`!! hwyuan-site/` 六行、`!! lab/kubeconfig.yaml`、`!! lab/control-userdata.sh`、`!! lab/worker-userdata.sh`。若看到 `?? hwyuan-portal/` 或 `warning: adding embedded git repository` → **停止**，回 §3.1 補 `.gitignore`。
4. 任何 `??` 命中敏感 pattern → **停止，不要 commit、不要 `git add -f`**；修正 ignore（另開工作包）後重跑。
5. 此步驟只讀，不會改 index；真正 `git add` 前重跑一次即可。

### 4.3 哨兵路徑檢查（`git check-ignore -v`）

以下在根 repo 預演時的命中規則（`-v` 會印出檔名:行號:pattern）；後續 init 後同一指令應得到等價結果：

| 哨兵路徑 | 命中規則（預演時） |
|---|---|
| `lab/kubeconfig.yaml` | `lab/.gitignore:8:kubeconfig*` |
| `lab/control-userdata.sh`、`lab/worker-userdata.sh` | `lab/.gitignore:9:*userdata*.sh` |
| `lab/cognito-test/token_meta.json` | `lab/.gitignore:10:token_meta.json` |
| `lab/pw_fingerprint.txt` | `lab/.gitignore:11:pw_fingerprint.txt` |
| `lab/.sg_id` | `lab/.gitignore:12:.sg_id` |
| `.env` | 根 `.gitignore:15:.env` |
| `server.key`／`cert.pem` | 根 `.gitignore:11:*.key`／`:10:*.pem` |
| `prod.tfstate`／`prod.tfvars` | 根 `.gitignore:18:*.tfstate`／`:20:*.tfvars` |
| `hwyuan-portal/backend/dev.db`、`hwyuan-portal/frontend/.next/BUILD_ID` | 根邊界 `/hwyuan-portal/`（在 portal repo 內則為 `backend/.gitignore:5:dev.db`、`frontend/.gitignore:2:.next`） |
| `hwyuan-operators/tests/logs/run.log` | 根邊界 `/hwyuan-operators/`（在 operators repo 內為 `.gitignore:39:tests/logs/`） |
| `hwyuan-gitops/foo/secrets.yaml` | 根邊界 `/hwyuan-gitops/`（在 gitops repo 內為 `.gitignore:8:secrets.yaml`） |
| `hwyuan-infra/terraform/lab/.terraform/terraform` | 根邊界 `/hwyuan-infra/`（在 infra repo 內為 `.gitignore:2:.terraform/`） |

批次檢查指令（每個 repo 各自執行；根 repo 把哨兵換成上表）：

```bash
for p in kubeconfig.yaml .env server.key cert.pem prod.tfstate prod.tfvars tests/logs/run.log; do
  git check-ignore -q --no-index "$p" || { echo "MISSING: $p"; exit 1; }
done
```

- 一定要加 `--no-index`：`git check-ignore` 對已追蹤檔案預設不報 ignore；`--no-index` 才是在檢查「規則本身」。
- 產品 repo 額外哨兵：`hwyuan-gitops` → `secrets.yaml`；`hwyuan-portal` → `backend/dev.db`、`frontend/.next/BUILD_ID`、`frontend/tsconfig.tsbuildinfo`；`hwyuan-infra`、`hwyuan-site` → `terraform/lab/.terraform/terraform` 或 `terraform/.terraform/terraform`（依實際層級）；`hwyuan-operators` → `billing-worker/.pytest_cache/x`；`hwyuan-charts` → `charts/foo.tgz`（選用）。
- 本包乾跑結果：13 個代表路徑全部 IGNORED（另 `hwyuan-gitops/foo/secrets.yaml` 經根邊界亦 IGNORED）。

### 4.4 反向檢查（追蹤清單不得有敏感檔）

```bash
# 1) 敏感檔名（允許 .example）
git ls-files | grep -Ev '\.env\.example$|\.tfvars\.example$' \
  | grep -E '(^|/)(kubeconfig[^/]*|\.env(\..*)?|.*\.(pem|key|p12|pfx|tfstate|tfstate\..*|tfvars)|token_meta\.json|pw_fingerprint\.txt|\.sg_id|.*userdata.*\.sh|secrets\.yaml)$'

# 2) 根 workspace repo：不得追蹤產品 repo 路徑
git ls-files | grep -E '^hwyuan-(charts|gitops|infra|operators|portal|site)/'
```

兩條都應**無輸出**（`grep` 回傳 1）。若第 1 條有輸出，表示有檔案在 ignore 規則前就被追蹤（或用了 `git add -f`）；`git rm --cached <path>` 只移出索引、不刪工作檔，但需在 PR 處理並評估是否輪換憑證。

### 4.5 基準計數（量測快照，供比對）

| 邊界 | 追蹤候選檔數 | 大小 | ignored 檔數 |
|---|---:|---:|---:|
| workspace（根） | 397 | 4.08 MB | 18,993（含六個 repo） |
| hwyuan-charts | 73 | 0.25 MB | 0 |
| hwyuan-gitops | 164 | 15.57 MB | 0 |
| hwyuan-infra | 69 | 0.21 MB | 34 |
| hwyuan-operators | 195 | 0.85 MB | 281 |
| hwyuan-portal | 148 | 0.97 MB | 13,433 |
| hwyuan-site | 60 | 7.17 MB | 4 |
| **合計** | **1,106** | **29.11 MB** | — |

> 量測時點 16:05–16:07 CST。其他工作包可能同時新增 `docs/*.md`，root 數字會有小幅變動（本包開始量測時 root 為 394，完成前為 397）；六個產品 repo 的數字變動較小。計數差異 > 5% 或出現非 docs 檔時應逐檔檢視。

### 4.6 首次 commit 後與日常檢查

```bash
git show --stat --oneline HEAD | tail -5
git ls-files | wc -l
git check-ignore -v lab/kubeconfig.yaml   # 根 repo：仍應命中 lab/.gitignore
```

- commit 後抽驗：`git ls-files | grep -i kubeconfig` 應無輸出（文件檔名除外，如 `docs/KUBECONFIG-AND-ACCESS.md` 為 uppercase，不在 pattern 內）。
- 日常提交前：`git diff --cached --name-only` 看一次；或安裝 pre-commit hook（本機，不隨 clone 散佈）跑 §4.4 第 1 條。伺服器端由 §5.3 的 CI guard 把關。
- 定期（每月或規則變更後）重跑 §4.1 預演＋§4.3 哨兵，確保新規則沒有讓舊哨兵失效。

### 4.7 失敗處置

| 現象 | 判定 | 處置 |
|---|---|---|
| `git status --ignored` 出現 `??` 敏感路徑 | ignore 未生效／規則被改 | 停止 commit；補規則；重跑 §4.2 |
| `git check-ignore --no-index` 回非 0 | 該路徑沒有規則 | 同上；必要時在對應 `.gitignore` 新增 pattern |
| `git add .` 出現 `warning: adding embedded git repository` | 根 repo 邊界失效（六行未生效） | `git reset` 取消暫存；補六行；重跑 §4.2 |
| 已 commit 敏感檔 | 事故 | 先輪換（kubeconfig／token），再清歷史；通報 owner |
| `git status --ignored` 很慢或輸出過長 | 正常（root 約 1.9 萬條） | 先用不帶 `-uall` 的摘要視圖，再過濾 |

---

## 5. CI 接入

### 5.1 原則

1. 6 個產品 repo 各自保留原本的 `.github/workflows/*.yml`，不搬移、不合併；GitHub 只會在 repo 根讀 workflow，這正是選 7 獨立 repo 的主因。
2. 每支 workflow 的 `permissions` 已是最小化（多為 `contents: read`；infra 另加 `pull-requests: write`；site deploy 加 `id-token: write`），沿用。
3. workspace repo 的 CI 是**新增項**（`docs-ci.yml` + `scripts/git-ignore-guard.sh`），本包未建立；先以文件規格交付。
4. 既有 workflow 都不需要把 kubeconfig／長期金鑰放進 GitHub secrets；`hwyuan-infra` 的 AWS 認證方式與 remote backend 尚未定案（見 §5.4）。

### 5.2 6 個 repo 既有 workflow 與 GitHub 設定

| Repo | 必要 repo 設定 | 備註 |
|---|---|---|
| hwyuan-charts | Actions 啟用、預設分支 `main`、branch protection 要求 PR 與 `helm / lint-and-template` | 無 secrets；helm / helm-unittest / template 全在 hosted runner |
| hwyuan-gitops | 同上；required：`gitops-validate / yaml-lint`、`kustomize`、`kyverno` | 無 secrets；Kyverno CLI 由 workflow 下載 v1.19.2 |
| hwyuan-infra | `production` environment（required reviewers）；required（PR）：`terraform / check` | `apply` job 需 AWS 憑證與 remote backend，**尚未接**；plan 為 placeholder；push main 會觸發 `apply`（見 §5.4） |
| hwyuan-operators | required：`operators-tests / python (…)`、`operators-tests / go`；self-hosted runner（labels `[self-hosted, linux]`）供 `isolation-test` 排程 | `tests.yml` 的 python matrix 實際 12 個元件（`billing-worker`、`tcp-gateway`、`node-broker`、`compose-normalizer`、`image-inspector`、`image-importer`、`dispatch-engine`、`docker-run-parser`、`abuse-worker`、`app-reconciler`、`plan-controller`、`tenant-backup-api`）；`isolation-test`／`exposure-scan` 只有 schedule＋dispatch，不是 PR 必要檢查 |
| hwyuan-portal | required：`portal-ci / backend`、`portal-ci / frontend` | 無 secrets；backend Python 3.12、`pip install -e ".[dev]"`、`pytest`；frontend Node 20、`npm ci`、`npm run build` |
| hwyuan-site | `production` environment；repo Variables：`SITE_DEPLOY_ROLE_ARN`、`AWS_REGION`、`SITE_BUCKET`、`SITE_DISTRIBUTION_ID`；OIDC 信任政策；required（PR）：`site / check` | `deploy` job 只在 push main 且 `environment: production` 審核通過後跑；paths 未含 `terraform/**`、`screenshots/**`（見 §5.6） |

- GitHub 顯示的 check 名稱是「workflow name / job id」，matrix 會帶括號值（例：`operators-tests / python (billing-worker)`）；branch protection 依實際顯示勾選。
- 所有 repo 依 `CONTRIBUTING.md`：主分支 `main`、禁止 force push、PR 至少 1 位 reviewer、squash merge。**首次匯入**是 bootstrap 例外，可直接在 `main` 做 initial commit。
- `hwyuan-operators` 的 self-hosted runner 若要跑 `isolation-test`：runner 本機需有 `$HOME/hwyuan/lab/kubeconfig.yaml`（該檔不入庫）；runner 工作目錄維持預設，**不要**指到 `/home/ubuntu/hwyuan`（見 §3.5）。

### 5.3 workspace repo 的 CI（建議，尚未建立）

預定路徑：`.github/workflows/docs-ci.yml`＋`scripts/git-ignore-guard.sh`（皆未建立）。觸發：`pull_request`、`push: main`；`permissions: contents: read`。

| Job | 內容 | 阻擋與否 |
|---|---|---|
| `ignore-guard` | 執行 `scripts/git-ignore-guard.sh`（規格見附錄 B）：哨兵 `git check-ignore -q --no-index`、反向 `git ls-files` 敏感 pattern、`git ls-files` 不得有 `hwyuan-(charts\|gitops\|infra\|operators\|portal\|site)/` 前綴 | 必要檢查（必綠） |
| `secret-scan` | gitleaks CLI（釘選 release 版本，執行 `detect --source . --redact --exit-code 1`，`fetch-depth: 0` 掃全歷史）或同等掃描器；輸出遮罩 | 必要檢查（必綠） |
| `docs-link-check`（可選） | 檢查 `docs/**` 相對連結與程式碼路徑引用 | **非阻擋**：`docs/LINK-CHECK.md` 既有 103 筆無效引用（多為歷史 WORKPKG），先清帳再談 gate |

- CI 的 `ignore-guard` 不能取代 §4 的人工複核，但可防止之後有人改壞 `.gitignore` 或 `git add -f` 讓敏感檔入庫。
- 建議 branch protection 把 `docs-ci / ignore-guard`、`docs-ci / secret-scan` 設為 required。
- 不需要在 6 個產品 repo 複製 guard 的全部規則；若日後要加，可把同一腳本放進各 repo，哨兵清單依 §4.3 的 repo 專屬項調整。

### 5.4 首次 push 的順序陷阱（重要）

1. `hwyuan-infra/.github/workflows/terraform.yml` 的 `push` paths 包含 `.github/workflows/terraform.yml`，所以**第一次 push 到 main**（含 workflow 檔）就會觸發 `check` → `apply`。`apply` 綁 `environment: production`：若 environment 尚未建立（或沒設 required reviewers），GitHub 會直接放行，接著因缺 AWS 憑證／backend 而失敗。
   - 對策：push 前先在 GitHub repo 建立 `production` environment 並設 required reviewers（讓 job 停在等待審核）；AWS 憑證與 backend 未定案前不要核准。或第一次只 push 到非 `main` 分支（例如 `bootstrap`），等設定完成再開 PR 合進 `main`（PR 只觸發 `check`／`plan` placeholder）。
2. `hwyuan-site/.github/workflows/deploy.yml` 同理：push main 觸發 `deploy`，需要 `production` environment 與 4 個 Variables；沒設定會直接失敗。先設好 environment 與 Variables（OIDC 角色／bucket／distribution），或第一次 push 避開 main。
3. `hwyuan-operators` 的 `isolation-test.yml` 只排程，首次 push 不會跑；但 runner 未註冊時排程 job 會 pending（workflow 註解已說明，屬預期）。
4. `hwyuan-charts`、`hwyuan-gitops`、`hwyuan-portal`、`hwyuan-operators/tests.yml` 首次 push 至 main 會直接跑 hosted runner 測試，無外部設定需求。
5. 上述設定都是 GitHub repo 層級，不寫進 repo 檔案；不在此工作包執行。

### 5.5 若日後改走 mono-repo／submodule 的 CI 成本（僅記錄）

- mono-repo：8 支 workflow 要集中到根 `.github/workflows/`，`paths` 全部加前綴（`hwyuan-infra/terraform/**` 等），每個 job 加 `defaults.run.working-directory`，`go-version-file: hwyuan-operators/go.mod`、`cache-dependency-path: hwyuan-portal/frontend/package-lock.json`、Terraform 的 `working-directory: hwyuan-infra/terraform/lab` 都要改；`production` environment 會被 infra 與 site 共用，審核耦合。這也是不採 B 的主要成本。
- submodule：root CI 不會自動跑 submodule 內的 workflow；各 repo CI 照舊；若 root 要驗證，只能加 `submodules: recursive` 後做唯讀檢查（如 SHA 可達性），不會取代各 repo 測試。

### 5.6 現有 CI 缺口（發現，不在本包修正）

1. `hwyuan-site/.github/workflows/deploy.yml` 的 paths 只含 `site/**`、`diagrams/**`、workflow；變更 `hwyuan-site/terraform/**` 或 `screenshots/**` 不會觸發任何 CI，且 site 的 terraform 沒有 `fmt/validate` 檢查。
2. `docs/CI.md` 寫 `hwyuan-operators` Python matrix 為 4 個元件，實際 `tests.yml` 已列 12 個（2026-12-16 補上 `plan-controller`、`tenant-backup-api` 等）。
3. 目前沒有任何 repo 有 ignore／secret 檢查；`docs-ci.yml` 只涵蓋 workspace repo。
4. `hwyuan-infra` 的 `plan` 為 placeholder、`apply` 缺認證與 backend（`docs/CI.md` 已註明）。
5. `hwyuan-gitops` 的 `kustomize` job 目前因無 `kustomization.yaml` 而自動跳過；`kyverno` job 僅 CLI 測試，未在真叢集 webhook 驗證（見 known-issues）。

---

## 6. 風險與對策

| 風險 | 影響 | 對策 |
|---|---|---|
| 根 `.gitignore` 沒補六行就 init | 根 repo 吸收 6 個 repo（709 檔）或產生未宣告 gitlink | 前置清單 §3.1；§4.2 判讀；CI ignore-guard |
| 誤在子目錄 `git init` | 多出 `.git`，後來的人 confused | 只在 7 個邊界根執行；init 後檢查 `.git` 數量＝7 |
| `git clean -fdx`／`-fdX` | 刪掉 ignored 的 kubeconfig、userdata、venv，且不可回復 | 全工作區禁用；kubeconfig 備份 repo 外；runbook 不提供 clean 指令 |
| `git add -f` | 繞過 ignore 把祕密入庫 | 政策禁止；CI 反向檢查；事故時先輪換 |
| `.terraform` 意外入庫 | repo 膨脹到 GB 級 | repo `.gitignore` 已有；§4.5 基準計數可即時看出異常 |
| 新文件寫入祕密 | 文件入庫外洩 | gitleaks（root CI）＋既有 CZ 掃描模式；文件只寫路徑與形狀 |
| workspace repo 公開 | 內部 IP、帳號 ID、runbook 外流 | workspace 一律 private；產品 repo 上線前 private |
| self-hosted runner 目錄重疊 | `actions/checkout` 的 clean 會刪 ignored 檔、或 runner 撿到不該看的檔案 | runner 工作目錄與 `/home/ubuntu/hwyuan` 分離；kubeconfig 只在 runner 本機固定路徑 |
| 第一次 push 觸發 apply/deploy | 未設 environment／vars 時 job 失敗或未審核就執行 | §5.4 順序：先設定、或先推非 main 分支 |
| 產品 repo 的 `.gitignore` 缺 p12/pfx/id_rsa | 若日後出現此類檔會被追蹤 | 低風險；建議下次 .gitignore 工作包補齊一致性 |

---

## 7. 驗收對照（BL-075）

| 要求 | 本文件對應 | 狀態 |
|---|---|---|
| 根目錄與 6 個 repo 的 `.git` 邊界 | §2.1–§2.3、§3.2 | 設計完成；未執行 init |
| submodule vs mono-repo | §2.1、§2.4、§5.5 | 定案：7 獨立 repo＋排除策略；submodule 延後 |
| 要排除哪些敏感檔 | §1、§2.5、附錄 A | 清單完成；根 `.gitignore` 追加待後續套用 |
| `git status --ignored` 覆核流程 | §4.1–§4.7 | 完成，含乾跑證據與基準 |
| CI 怎接 | §5.1–§5.6 | 完成；新 CI 檔尚未建立 |
| 不真的 init | 全文；`find` 量測 | 本包 0 個 `.git` 新增 |
| 不刪除／不搬移 | 全文 | 本包只新增兩份文件 |

---

## 附錄 A：根 `.gitignore` 建議追加區塊（**尚未套用**）

```gitignore
# --- Repo 邊界（6 個產品 repo 各自獨立版控；BL-075，2026-12-16）---
/hwyuan-charts/
/hwyuan-gitops/
/hwyuan-infra/
/hwyuan-operators/
/hwyuan-portal/
/hwyuan-site/

# --- 防禦性（根層目前無 terraform）---
.terraform/
```

套用注意：
- 追加在檔尾即可；不要刪除或改寫既有規則（DX 已建立的祕密／快取規則全部保留）。
- 套用後重跑 §4.1 預演，根追蹤候選應由 1,106 降到約 397。
- 若未來改用 submodule，這六行需移除再由 `git submodule add` 接手；兩者不可同時生效。

## 附錄 B：`scripts/git-ignore-guard.sh` 規格（**尚未建立**）

```bash
#!/usr/bin/env bash
# workspace repo 的 ignore 邊界守門（規格稿；CI 與本機皆可執行）
set -euo pipefail
ROOT="$(git rev-parse --show-toplevel)"
cd "$ROOT"
fail=0

sentinels=(
  "lab/kubeconfig.yaml"
  "lab/control-userdata.sh"
  "lab/worker-userdata.sh"
  "lab/cognito-test/token_meta.json"
  "lab/pw_fingerprint.txt"
  "lab/.sg_id"
  ".env"
  "server.key"
  "cert.pem"
  "prod.tfstate"
  "prod.tfvars"
  "tests/logs/run.log"
  "hwyuan-portal/backend/dev.db"
  "hwyuan-portal/frontend/.next/BUILD_ID"
  "hwyuan-infra/terraform/lab/.terraform/terraform"
)

for p in "${sentinels[@]}"; do
  if ! git check-ignore -q --no-index "$p"; then
    echo "::error::ignore 規則未涵蓋：$p"
    fail=1
  fi
done

forbidden='(^|/)(kubeconfig[^/]*|\.env(\..*)?|.*\.(pem|key|p12|pfx|tfstate|tfstate\..*|tfvars)|token_meta\.json|pw_fingerprint\.txt|\.sg_id|.*userdata.*\.sh|secrets\.yaml)$'
if git ls-files | grep -Ev '\.env\.example$|\.tfvars\.example$' | grep -Eq "$forbidden"; then
  echo "::error::追蹤清單含疑似敏感檔："
  git ls-files | grep -Ev '\.env\.example$|\.tfvars\.example$' | grep -E "$forbidden" || true
  fail=1
fi

if git ls-files | grep -Eq '^hwyuan-(charts|gitops|infra|operators|portal|site)/'; then
  echo "::error::workspace repo 追蹤到產品 repo 路徑（邊界失效）："
  git ls-files | grep -E '^hwyuan-(charts|gitops|infra|operators|portal|site)/' | head -20
  fail=1
fi

exit "$fail"
```

## 附錄 C：量測方法與限制

- 方法：在 `/home/ubuntu/.hermes/profiles/mian/cache/scratch/gk-dryrun/` 建立暫存 bare repo，以 `--git-dir=<暫存> --work-tree=/home/ubuntu/hwyuan/<邊界>` 執行 `git ls-files -o --exclude-standard`（＝將入庫候選）與 `-i`（＝ignored）；以 Python `os.stat` 加總大小。根邊界以暫存 `core.excludesFile` 模擬六行邊界 ignore。全程未在 workspace 建 `.git`、未改任何檔案。
- `git check-ignore` 哨兵用相同暫存 GIT_DIR 執行；另以 `git status --ignored --short --untracked-files=all` 量測輸出筆數與耗時。
- 限制：計數為 2026-12-16 16:05–16:07 CST 快照；`docs/` 仍在被其他工作包並行修改（root 在量測期間由 394 增至 397 檔）。`.terraform`、`node_modules` 等大小用 `du -sh` 量測；Git 入庫大小以檔案的實際 bytes 加總（未計壓縮）。
