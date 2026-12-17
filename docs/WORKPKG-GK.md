# 工作包 GK：BL-075 git 初始化策略文件（不真 init）

> 日期：2026-12-16（Asia/Taipei）｜執行者：工作包 GK sub-agent
> 範圍：只新增 `docs/git-strategy.md`、`docs/WORKPKG-GK.md`（兩份新檔）。未修改任何既有檔案；未刪除或搬移任何檔案；未執行 `git init`／`git add`／`git commit`／`git push`；未寫入任何金鑰或憑證值。
> 來源：`docs/BACKLOG.md` 第 103 行 BL-075；背景文件 `docs/WORKPKG-DX.md`、`docs/WORKPKG-CZ.md`。

## 結論

1. **BL-075 定案：7 個獨立 repo 邊界（排除策略）**。6 個產品 repo（`hwyuan-charts`、`hwyuan-gitops`、`hwyuan-infra`、`hwyuan-operators`、`hwyuan-portal`、`hwyuan-site`）各自 `.git`；根目錄另立 workspace repo（建議名 `hwyuan-workspace`）收 `docs/`、`plan/`、`scripts/`、`lab/`、`README.md`、`STATUS-MATRIX.md` 與 `.gitignore`。根 `.gitignore` 以 `/hwyuan-*/` 六行排除產品 repo（**不採 mono-repo、v1 不採 submodule**）。
2. **邊界前置缺口（須在 init 前補）**：根 `.gitignore` 目前沒有那六行。乾跑實測：未排除時根 repo 會納入 **1,106 檔**（＝根 397＋六個 repo 709）；加上六行排除後根 repo 僅 **397 檔**。本包受「只寫兩份新檔」限制，未套用此 `.gitignore` 變更；`docs/git-strategy.md` 附錄 A 已給可直接追加的區塊。
3. **敏感檔排除覆蓋確認**：以暫存 bare repo 乾跑（不在 workspace 建 `.git`），`kubeconfig*`、兩支含 RKE2 token 的 userdata 腳本、`lab/cognito-test/token_meta.json`、`pw_fingerprint.txt`、`.sg_id`、`.env`、`*.pem`、`*.key`、`*.tfstate`、`*.tfvars`、`secrets.yaml`、`.terraform/`、`backend/dev.db`、`.next/` 等 **13/13 哨兵皆 IGNORED**；反向檢查 7 個邊界的追蹤候選清單**無任何敏感檔名命中**。
4. **入庫體積可控**：7 邊界合計可入庫 **1,106 檔／29.11 MB**（最大檔為 `hwyuan-gitops/platform/kyverno/manifests.yaml` 約 5.8 MB）；被 ignore 的 `.terraform`（infra 9.2 GB＋site 643 MB）、`node_modules` 318 MB、`backend/.venv` 127 MB、`.next` 74 MB、`lab/cognito-test/.venv` 74 MB 全不進 Git，無需 LFS。
5. **`git status --ignored` 覆核流程已文件化**（`docs/git-strategy.md` §4）：無 `.git` 預演 → init 後未 add 前以 `git status --ignored --short --untracked-files=all` 分類（根實測 `??` 397 行、`!!` 18,993 行，約 0.1 秒）→ `git check-ignore -q --no-index` 哨兵（含逐項規則行號）→ 反向 `git ls-files` 檢查 → commit 後抽驗；另列失敗處置與基準計數。
6. **CI 怎接**：6 個 repo 既有 **8 支 workflow**（charts 1、gitops 1、infra 1、operators 3、portal 1、site 1）都在各自 repo 根，維持 7 獨立 repo 即可直接接 GitHub Actions，不需改任何 workflow；workspace repo 建議新增 `.github/workflows/docs-ci.yml`（`ignore-guard`＋`secret-scan`，尚未建立，規格與腳本見策略文件 §5.3／附錄 B）。
7. **首次 push 的順序陷阱**：`hwyuan-infra` 的 `push` paths 含 workflow 檔，首次 push 到 `main` 就會觸發 `check`→`apply`；`hwyuan-site` 首次 push 到 `main` 會觸發 `deploy`。兩者都綁 `environment: production` 且缺 AWS 憑證／backend 或 4 個 site Variables，**須先設好 GitHub environment、Variables 與 runner，或第一次先推非 `main` 分支**。
8. **操作紅線**：禁止 `git clean -fdx`／`-fdX`（會刪掉被 ignore 的 `lab/kubeconfig.yaml` 等）、禁止 `git add -f`、self-hosted runner 工作目錄不得設成 `/home/ubuntu/hwyuan`（`actions/checkout` 預設 clean 會清掉 ignored 檔）。

## 證據

### 一、現況量測（2026-12-16 16:05–16:07 CST）

- `git --version` → 2.43.0；全域 `init.defaultBranch=main`；`find /home/ubuntu/hwyuan -maxdepth 3 -type d -name .git` → **0 筆**（本包執行前後皆為 0）。
- 6 個 repo 的 `STATUS.md`／`VERIFY.md`／`.github/workflows/` 均位於各自 repo 根；8 支 workflow 的 name／job 對照見 `docs/git-strategy.md` §1。
- 乾跑方法：在 profile cache scratch 建暫存 bare repo，以 `--git-dir=<暫存>`＋`--work-tree=<邊界>` 執行 `git ls-files -o --exclude-standard`（候選）與 `-i`（ignored）；根邊界另以暫存 `core.excludesFile` 模擬六行排除。全程未在 workspace 建立 `.git`、未修改任何既有檔案。

| 邊界 | 追蹤候選檔數 | 大小 | ignored 檔數 |
|---|---:|---:|---:|
| workspace（根，含六行模擬排除） | 397 | 4.08 MB | 18,993 |
| `hwyuan-charts` | 73 | 0.25 MB | 0 |
| `hwyuan-gitops` | 164 | 15.57 MB | 0 |
| `hwyuan-infra` | 69 | 0.21 MB | 34 |
| `hwyuan-operators` | 195 | 0.85 MB | 281 |
| `hwyuan-portal` | 148 | 0.97 MB | 13,433 |
| `hwyuan-site` | 60 | 7.17 MB | 4 |
| **合計** | **1,106** | **29.11 MB** | — |

- 對照：根邊界不加六行排除時，候選為 **1,106 檔**（即 397＋709，六個產品 repo 全被根 repo 吸收）。
- `git status --ignored --short --untracked-files=all`（根、含模擬排除）→ `??` 397 行、`!!` 18,993 行；不帶 `-uall` 的摘要版只有 20 行，含 `!! hwyuan-charts/`～`!! hwyuan-site/`、`!! lab/kubeconfig.yaml`、`!! lab/control-userdata.sh`、`!! lab/worker-userdata.sh`。
- 註：量測後其他工作包仍持續新增 `docs/` 檔案（本包完成前 root 候選已由 397 增至 403），主 agent 覆核時請以當下計數與 `docs/git-strategy.md` §4.5 方法重算。

### 二、敏感路徑哨兵（乾跑 `git check-ignore -v`）

| 哨兵 | 命中 |
|---|---|
| `lab/kubeconfig.yaml` | `lab/.gitignore:8:kubeconfig*` |
| `lab/control-userdata.sh`、`lab/worker-userdata.sh` | `lab/.gitignore:9:*userdata*.sh` |
| `lab/cognito-test/token_meta.json` | `lab/.gitignore:10:token_meta.json` |
| `lab/pw_fingerprint.txt` | `lab/.gitignore:11:pw_fingerprint.txt` |
| `lab/.sg_id` | `lab/.gitignore:12:.sg_id` |
| `.env`、`server.key`、`cert.pem`、`prod.tfstate`、`prod.tfvars` | 根 `.gitignore:15/11/10/18/20` 對應規則 |
| `hwyuan-portal/backend/dev.db`、`hwyuan-portal/frontend/.next/BUILD_ID` | 根邊界 `/hwyuan-portal/`（portal 內為 `backend/.gitignore:5`、`frontend/.gitignore:2`） |
| `hwyuan-operators/tests/logs/run.log` | 根邊界 `/hwyuan-operators/`（operators 內為 `.gitignore:39`） |
| `hwyuan-gitops/foo/secrets.yaml` | 根邊界 `/hwyuan-gitops/`（gitops 內為 `.gitignore:8`） |
| `hwyuan-infra/terraform/lab/.terraform/terraform` | 根邊界 `/hwyuan-infra/`（infra 內為 `.gitignore:2`） |

- 反向檢查：以附錄 B 的 forbidden regex 掃 7 個邊界的追蹤候選清單，`hits=[]`（0 筆）。
- `hwyuan-portal/backend/dev.db`（270 KB）、`frontend/tsconfig.tsbuildinfo`（94 KB）由子層 `.gitignore` 排除，實測 `backend/.gitignore:5`、`frontend/.gitignore:4` 命中。
- 已核對 `docs/windows/userdata/windows-rke2-agent.ps1`：檔內註明不含 token、由 SSM 交付，可入庫。

### 三、方案與決策（詳見 `docs/git-strategy.md` §2）

| 方案 | 判定 | 關鍵理由 |
|---|---|---|
| A. 7 獨立 repo＋根層排除 | **採用** | 與 8 支 existing workflow、Argo CD repoURL、Go module 根、build context 相容；權限／CI 獨立；不需改任何既有檔 |
| B. 根 mono-repo | 不採用 | 需搬移並改寫 8 支 workflow 的 paths／working-directory；子目錄 workflow 不會被 GitHub 執行；infra/site 共用 `production` environment；內部文件與產品碼混在一起 |
| C. root＋6 submodule | v1 不採用 | 6 個 remote 尚未存在（0.7 未開始）；`.gitmodules` 操作摩擦；root CI 不跑 submodule workflow；目前無 release 可釘；條件成熟後再評估 |

### 四、CI 接入摘要（詳見 `docs/git-strategy.md` §5）

- `hwyuan-charts`：`helm` / `lint-and-template`（matrix 3 charts）。
- `hwyuan-gitops`：`gitops-validate` / `yaml-lint`、`kustomize`、`kyverno`。
- `hwyuan-infra`：`terraform` / `check`、`plan`(placeholder)、`apply`（push main、`production` environment）。
- `hwyuan-operators`：`operators-tests` / `python`（matrix 12 元件）、`go`；另有 `isolation-test-schedule`（self-hosted runner）與 `exposure-scan-schedule`（hosted runner，`schedule`＋dispatch 專用）。
- `hwyuan-portal`：`portal-ci` / `backend`、`frontend`。
- `hwyuan-site`：`site` / `check`、`deploy`（push main、`production` environment、OIDC＋4 個 repo Variables）。
- workspace repo：建議 `docs-ci.yml`（`ignore-guard`、`secret-scan`；`docs-link-check` 非阻擋，因 `docs/LINK-CHECK.md` 已有 103 筆無效引用）；尚未建立。
- 首次 push 前必備設定：`hwyuan-infra` 與 `hwyuan-site` 的 `production` environment（required reviewers）、`SITE_DEPLOY_ROLE_ARN`／`AWS_REGION`／`SITE_BUCKET`／`SITE_DISTRIBUTION_ID`、operators 的 self-hosted runner（labels `[self-hosted, linux]`）。

### 五、產出檔案與未變更證明

| 檔案 | 動作 | 大小 |
|---|---|---|
| `docs/git-strategy.md` | 新增 | 38,888 bytes（490 行） |
| `docs/WORKPKG-GK.md` | 新增（本檔） | 見檔案 |

- 本包未修改／刪除／搬移任何既有檔案（唯一寫入操作為新增上述兩檔）。
- 本包未執行 `git init`；執行前後 `find /home/ubuntu/hwyuan -maxdepth 3 -type d -name .git` 皆為 0 筆。
- 乾跑暫存檔只在 `/home/ubuntu/.hermes/profiles/mian/cache/scratch/gk-dryrun/`，不在 workspace 內。
- 全程無同一步驟失敗 3 次情事。

## 未解決事項

1. **根 `.gitignore` 六行尚未套用**：本包只能新增兩份文件。後續執行 init 的工作包**必須先**在 `/home/ubuntu/hwyuan/.gitignore` 追加 `docs/git-strategy.md` 附錄 A 的六行 `/hwyuan-*/`（＋建議 `.terraform/`），再 `git init`；否則根 repo 會吸收六個子 repo 的 709 檔或產生未宣告 gitlink。
2. **尚未實際 `git init`／commit／push**（依指示不真 init；任務 0.7 尚未開始）：remote owner、repo 名稱（`hwyuan-workspace` 為建議）與 GitHub 可見性（建議全部先 private）待 owner 確認；remote URL 目前以 `<OWNER>` 佔位。
3. **策略文件內兩項 CI 產物尚未建立**：`scripts/git-ignore-guard.sh`、`.github/workflows/docs-ci.yml` 只在 `docs/git-strategy.md` 附錄 B／§5.3 有規格，尚未寫檔（本包範圍限制）。
4. **`lab/control-userdata.sh`、`lab/worker-userdata.sh` 仍硬編碼 RKE2 cluster token**（DX 未解決 #1）：目前靠 `lab/.gitignore`＋根層 `*userdata*.sh` 防入庫；建議後續改為 `$RKE2_TOKEN` 注入或於 Lab 重建時輪換，避免只依賴 ignore。
5. **6 個產品 repo 的 `.gitignore` 缺 `*.p12`／`*.pfx`／`id_rsa*`**（僅根與 `lab/` 有）：屬一致性缺口、目前無此類檔案（低風險）；建議後續 `.gitignore` 工作包補齊。
6. **首次 push 的外部設定未完成**：`hwyuan-infra` 的 AWS 憑證／remote backend（apply 目前必失敗、plan 為 placeholder）、`hwyuan-site` 的 `production` environment 與 4 個 Variables／OIDC、`hwyuan-operators` 的 self-hosted runner（未註冊時 `isolation-test` 排程會 pending）；需 owner／主 agent 決定 push 前是否先完成設定或先推非 `main` 分支。
7. **既有 CI 缺口（本包僅記錄，未修）**：`hwyuan-site/.github/workflows/deploy.yml` 的 path filters 未涵蓋 `terraform/**`、`screenshots/**`，且 site 的 terraform 無 `fmt/validate` CI；`docs/CI.md` 仍寫 operators python matrix 4 個元件（實際 12 個）。
8. **文件邊界分裂**：`hwyuan-gitops/docs/` 有 5 份 WORKPKG（F／Y／BL／BT／DL）＋`kata-runtimeclass.md` 不在根 `docs/`；本包不搬移，這些檔案將歸 gitops repo，後續文件治理可決定是否集中。
9. **BACKLOG／INDEX 未更新**：本包只寫兩份新檔，未改 `docs/BACKLOG.md`、`docs/INDEX.md`；BL-075 結案狀態與 `WORKPKG-GK.md`／`git-strategy.md` 索引待主 agent 或下一文件治理包補登。
10. **量測數字為快照**：root 候選數在量測後因其他工作包新增 docs 而由 397 增至 403；init 前請以當下 `git ls-files` 重算並逐檔判讀（方法見 `docs/git-strategy.md` §4.1）。
