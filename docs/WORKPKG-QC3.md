# WORKPKG-QC3 — 上傳同步報告（2026-12-18）

> 任務：同步 174 檔改動到 Bowei（GitHub）＋機密清潔＋第二帳號部署文件補強。
> 前序：WORKPKG-QC2-probe（定位）、WORKPKG-PZ1（上次全量同步）。

## 0. 摘要

| 項目 | 結果 |
|---|---|
| 待同步檔 | QC2 dry-run 174 → 实际 **103 檔**傳輸（73 個 `.pytest_cache/` 快取檔被新規則排除；＋3 個新檔） |
| 入 commit | **101 檔**（33 新增／68 修改，+3,017／−861 行）；manifests.yaml 僅 mtime 更新、內容零變更 |
| Grafana base64 明碼 | **根因修除**：本機檔改 `REDACTED-BX1` placeholder（與 repo 位元組一致）；CZ1/PZ1 第三次復發點消除 |
| 11 類機密掃描 | **通過**：全樹 3,075 檔，0 個真实機密命中（詳 §2） |
| push＋驗證 | 詳 §4（含回填） |
| 部署文檔 | REBUILD.md 補 **§7 新帳號必改變數速查**（15 項）＋§4 指標 |

## 1. 排除清單重建（`docs/rsync-excludes.txt`，43 條規則）

- 來源：PZ1 53 條規則清單（43 條非註解規則）＋ QC2 建議（`.pytest_cache/`）＋ 任務要求放寬比對。
- 任務要求項目全数涵蓋：`.pytest_cache/`、`*.db`（含 dev.db）、`*.tfstate*`、`*.tfvars`（保留 `!*.tfvars.example`）、`*kubeconfig*`、`*token*.txt`、`*password*.txt`、`*.pem`、`*.key`、`.env`（保留 `!.env.example`）。
- 已落地留存於 `docs/rsync-excludes.txt`（隨本次同步入庫），下次同步直接 `--exclude-from` 使用。

## 2. 機密清掃（11 類）

### 2.1 Grafana base64 明碼（CZ1/PZ1 兩次復發點）— 已根除
- 檔：`lab/ki-git-local/ki-work/platform/kube-prometheus-stack/manifests.yaml`（本機）行 77206。
- 處理：`admin-password` 的 base64 明碼值 → `REDACTED-BX1` placeholder（與 repo 版同一行文字，含說明註解）。
- 結果：本機檔與 repo 版 `cmp` 位元組一致；rsync 僅更新 mtime（`>f..t......`），repo 內容零變更、不入 diff。PZ1 §5 教訓（「本機該檔清掃／佔位化」）至此落實。

### 2.2 全樹掃描（.upload-bowei，3,075 檔，排除 .git）
- **檔名檢查**（kubeconfig/tfvars/tfstate/token·password txt/pem·key·p12·pfx/db·sqlite/.env/id_rsa/creds.json/userdata）：0 個机密檔入庫。唯一命中為 `docs/KUBECONFIG-AND-ACCESS.md`——純文件，實測無credential material（client-certificate-data／client-key／token 欄位／長 base64 均 0 命中），PZ1 已判定 benign，保留。
- **內容檢查**（8 類模式：AWS access key `AKIA…`、aws_secret_access_key 賦值、PRIVATE KEY 區塊、base64 密碼值、JWT `eyJhbGciOi…`、GitHub token、Slack token、Google API key）：
  - 命中 6 處，全部位於 **3 個既有 tracked 檔**（`lab/ki-git-local/…`、`lab/rc4-git/work/…`、`hwyuan-gitops/platform/external-secrets/manifests.yaml`，各 2 處，行 9765／24866）：內容為 Sigstore `subject-credentials` 配置範例中的 **`<private-key>` placeholder 模板**（BEGIN/END 標記間是字面 `<private-key>`，非金鑰 Material）。三檔 git status clean（本次 rsync 未觸碰），PZ1 11 類掃描已判定 benign。
  - 其余 7 類模式：0 命中。
- **本機敏感檔覆盖確認**（QC2 §4 清單，全部被排除規則覆蓋，未入庫）：
  - tfvars×3（`ca-iam`、`lab-control-asg`、`lab/envs/staging`）、tfstate×4（`dns`、`lab-cluster` 各＋backup）
  - kubeconfig×2（`lab/kubeconfig.yaml`＋`.bak-public6443-20261217`）
  - token/password txt×4（`admin-token.txt`、`tenant-token.txt`、`operators-temp-password.txt`、`sy-temp-password.txt`）
  - cognito-test×3（`pw_fingerprint.txt`、`bi1_token.json`、`token_meta.json`）、`.sg_id`
  - tls 私鑰×2（`lab/tls/lego-apps/**.key`）、`dev.db`、`billing-live.sqlite`、venv `cacert.pem`（benign，亦被 `*.pem` 排除）

## 3. rsync 同步

- 指令：`rsync -a --itemize-changes --exclude-from=/home/ubuntu/hwyuan/docs/rsync-excludes.txt /home/ubuntu/hwyuan/ /home/ubuntu/hwyuan/.upload-bowei/`
- **不使用 `--delete`**：repo 有 12 檔本地不存在（`REBUILD.md`、`docs/WORKPKG-CY2.md`、`hwyuan-gitops/platform/{staging,test-app}/*` 10 檔）。PZ1 用 P filter 保護前兩者；本次直接不用 --delete 一次避開（QC2 dry-run 亦無任何 deletion 需求）。
- 結果：103 檔傳輸 → 101 檔实际內容變更；`.git` 完好（rsync 前後 HEAD 不變，皆 `c00ac9d`）。
- 與 QC2 174 檔之差：−73（`.pytest_cache/` 新排除）、＋3（`docs/WORKPKG-QC2-probe.md`、`docs/WORKPKG-QD2-probe.md`、`docs/rsync-excludes.txt`——QC2 dry-run 之後新增的檔）。

## 4. commit ＋ push ＋ 驗證

- Commit 1：`860d2ea`「sync: 2026-12-18 全量代碼與 AWS 設定（QC3）」— 101 檔（33 新增／68 修改）。
- Commit 2：`52d8326`「docs(WORKPKG-QC3): QC3 同步報告＋REBUILD.md 新帳號必改變數速查（§7，15 項）」— REBUILD.md＋本報告。
- push：`c00ac9d..52d8326 main -> main` ✓（SSH remote `git@github.com:HTTP404Not-Found/Bowei.git`）。
- **HEAD 驗證**：`git rev-parse HEAD`＝`git ls-remote origin main`＝`52d8326f15644ee7869638d656800bb9f69394e7` ✓ 相等。
- **repo 能見度**（GitHub API，gh CLI 已認証为 HTTP404Not-Found）：`private: true`（visibility=private，default_branch=main）✓ — 公開暴露風險無。
- 本回填 commit 已 push 並复驗：`HEAD` == `origin/main`、working tree clean（0 未提交變更）；報告不自我記錄自身 commit hash（避免遞歸回填），最終 tip 見 `git log`。

## 5. 部署文檔檢查（第二個 AWS 帳號）

- `REBUILD.md`：既有的重建指南已相當完整（§3.1 tfvars 結構與 state bucket、§3.3 bootstrap placeholders、§3.5 portal 全套 env、§4 秘密自備表、§5 排除清單）。
- `docs/INSTALL.md`：導向**舊 Lab 工作區**快速上手（profile `hwyuan`、帳號 175827184138、us-west-2），無新帳號變數集中清單。
- 缺口判定：帳號相關變數散見 §3／§4，**無集中速查表** → 已補 **§7 新帳號必改變數速查**（15 項：account_id、region、CLI profile、TF state bucket、ECR registry、GitOps repoURL、Cognito 池/client、RDS/DATABASE_URL、Cloudflare zone、Route53 zone／external-dns、AMI ID、RKE2 token、Grafana 密碼、TLS/ACME、文件內歷史 ID），並從 §4 加指標連入。未改動其他大段。

## 6. 改了哪些檔

**Repo（.upload-bowei）**：
- 同步 101 檔（清單見 `git show 860d2ea --stat`）：docs/WORKPKG-QA1–QZ1 等報告、portal backend/frontend（含 tests）、charts templates/tests/values、gitops charts、site status 檔、operators 等。
- 新增：`docs/rsync-excludes.txt`、`docs/WORKPKG-QC3.md`（本檔）、`docs/WORKPKG-QG1.md`（QC2 時已存在的 untracked 報告，一併入庫）。
- 修改：`REBUILD.md`（＋§7、§4 指標一行）。

**本機（/home/ubuntu/hwyuan）**：
- `lab/ki-git-local/ki-work/platform/kube-prometheus-stack/manifests.yaml`：base64 → placeholder（與 repo 一致，不入 commit）。
- `docs/rsync-excludes.txt`、`docs/WORKPKG-QC3.md`：新增（同步進入 repo）。

## 7. 備註／教訓

- **REBUILD.md 等 12 檔為 repo 独有**（本地無）：未来同步持續不用 `--delete`；若要用，需對這 12 檔加 P filter（PZ1 先例只保護了 2 檔，會漏 10 個 gitops 檔）。
- Grafana base64 已根除：本機檔現在是 placeholder，未来 rsync 不再復發。
- `.pytest_cache/` 已入排除清單與 .gitignore 双確認（repo .gitignore 原有規則＋rsync 排除）。
