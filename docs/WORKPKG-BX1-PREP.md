# WORKPKG-BX1-PREP — 打包上傳所有代碼到 GitHub（準備＋機密清掃＋push）

> 日期：2026-12-17｜執行：WAI（Hermes sub-agent）
> 目標：`https://github.com/HTTP404Not-Found/Bowei.git`（空 repo，PUBLIC）→ branch `main`
> 授權：使用者先要求「未經確認不得 push」，後明確同意「打包＋清掃完成後直接 push」。

## 一、做了什麼

1. **環境盤點**：`/home/ubuntu/hwyuan` 原樹 ~12.7G（hwyuan-infra 11G 幾乎全是 `.terraform` providers；portal 778M、site 650M 多為 `.next`／`.venv`／providers）。無巢狀 git repo（僅 `lab/ki-git-local/ki-work/.git`、`lab/rc4-git/work/.git` 兩個工作副本）。
2. **權限檢查**：`gh auth status` ✓ Logged in as **HTTP404Not-Found**（token scopes: repo、workflow）；SSH `github_zero` key → `ssh -T git@github.com` 回「Hi HTTP404Not-Found!」✓；git config 既有 author：Zero <zero@users.noreply.github.com>。
3. **乾淨副本**：rsync → `/home/ubuntu/hwyuan/.upload-bowei`（原檔不動、不刪不搬），排除見 §四。
4. **機密清掃**：全樹掃描（§三），1 處真實命中改占位符，其餘排除。
5. **新增文件**：根層 `REBUILD.md`（另一 AWS 帳號從零重建步驟）；本報告。`.gitignore` 加 BX1 補充段。
6. **commit＋push**：branch `main`，push 到 origin（見 §五）。

## 二、副本統計

- 檔案數：**2,828 入 git**（磁碟 2,833＝rsync 2,831＋REBUILD.md＋本文件，已剔 dev.db、billing-live.sqlite；其中 5 檔被 .gitignore 忽略：tfvars×3＋Next.js 生成物×2，明細見 §五）
- 大小：~86M（含 3 份 5.7M CRD manifests 與 hwyuan-site screenshots；無 >100M 檔，符合 GitHub 單檔上限）
- 最大單檔：`lab/rc4-git/work/platform/kyverno/manifests.yaml` 5.7M（純文字 CRD schema）

## 三、機密掃描結果與處置

掃描法：AKIA/ASIA、`aws_secret_access_key`、`BEGIN * PRIVATE KEY`、ghp_/github_pat_/sk-/AIza/xox、base64 值形狀、敏感檔名（token/password/secret/creds/kubeconfig/pem/key/.env/tfstate）、app code 硬編碼 password。

| # | 命中 | 處置 |
|---|---|---|
| 1 | `lab/kubeconfig.yaml`（＋`.bak-public6443-*`）— cluster admin 憑證 | **排除** |
| 2 | `lab/admin-token.txt`、`lab/tenant-token.txt`、`lab/operators-temp-password.txt`、`lab/sy-temp-password.txt` | **排除** |
| 3 | `lab/token_meta.json`、`lab/cognito-test/bi1_token.json`、`lab/cognito-test/token_meta.json` | **排除** |
| 4 | `lab/.sg_id`（SG ID） | **排除** |
| 5 | `lab/tls/lego-apps/**`（ACME account key＋apps.hwyuan.uk 私鑰／憑證） | **排除** |
| 6 | `lab/control-userdata.sh`、`lab/worker-userdata.sh`（含 RKE2 cluster token，WORKPKG-CZ 確認） | **排除** |
| 7 | `hwyuan-infra/terraform/{dns,lab-cluster}/terraform.tfstate(.backup)` | **排除** |
| 8 | **`lab/ki-git-local/ki-work/platform/kube-prometheus-stack/manifests.yaml:77206` Grafana `admin-password` base64 明碼**（唯一真實秘密命中；rc4-git／hwyuan-gitops 兩份早已依 WORKPKG-RY 移除該行，僅 ki-git-local 殘留） | **改占位符** `REDACTED-BX1`＋註解指向 WORKPKG-RY |
| 9 | `BEGIN * PRIVATE KEY` 命中 5 檔 | **無害**：3 份 external-secrets manifests.yaml 為 CRD schema 文件範例（字面值 `[REDACTED PRIVATE KEY]`）；`docs/WORKPKG-CZ.md`／`WORKPKG-KI.md` 為掃描報告文字本身 |
| 10 | `aws_secret_access_key` 命中 | **無害**：cred-refresh-cronjob 的 `"…%s"` 格式字串、CRD 欄位描述、文件敘述 |
| 11 | AKIA/ASIA、ghp_/github_pat_/sk-/AIza/xox、硬編碼 password（portal backend/frontend/operators app code） | **無命中**（backend config 全讀 env，已驗證） |
| 12 | `.env` | 全樹僅 `hwyuan-portal/frontend/.env.example`（**保留**，內容為變數說明無秘密）；無真實 `.env` |
| 13 | 運行期 DB：`hwyuan-portal/backend/dev.db`、`hwyuan-operators/billing-worker/data/billing-live.sqlite` | **排除**（非重建素材） |
| 14 | `*.tfvars` ×3（lab-control-asg、ca-iam、lab/envs/staging） | **排除**（專案政策：SECRETS-MANAGEMENT.md §1.8＋原 .gitignore；內容已驗證無秘密、全為舊帳號值；變數結構寫入 REBUILD.md §3.1.2） |
| 15 | `repo-secret.yaml`（Argo CD repository secret）、`ecr-auth-token.yaml`、`clustersecretstore-aws.yaml`、`rke2-token-{ssm,publish}.sh`、`*.tftpl` userdata 模板、`windows-rke2-agent.ps1` | **保留**（逐檔驗證無憑證值：git:// 唯讀無帳密、IMDS/SSM 注入、模板無明碼） |
| 16 | `docs/ADMIN-TOKEN.md`、`SECRETS-MANAGEMENT.md` 等 | **保留**（文件明言「密碼與 token 值不寫入任何文件」；僅含 client/pool ID 等非秘密識別碼。⚠️ ADMIN-TOKEN.md 含一個個人 email 與 Cognito sub——repo 為 PUBLIC，如需去識別化請告知） |

## 四、排除清單（建置產物／大檔）

`.terraform/`（providers ~10G）、`node_modules/`、`.next/`、`.venv/`、`__pycache__/`、`*.pyc`、`dist/`、`build/`、`logs/`、`*.log`、`.kube/`、`crane`×2（12M×2）、`node-attestor` 編譯產物（18M）、巢狀 `.git`×2。docs／scripts／manifests／terraform 原始碼全數保留。

## 五、commit 與 push

- commit author：Zero <zero@users.noreply.github.com>（沿用既有 git config）
- branch：`main`（git init.defaultBranch=main）
- remote：`https://github.com/HTTP404Not-Found/Bowei.git`（全域 insteadOf 會 rewrite 成 `git@github.com:HTTP404Not-Found/Bowei.git`，SSH key 已驗證為 repo owner）
- 手動等效指令：
  ```bash
  cd /home/ubuntu/hwyuan/.upload-bowei
  git init -b main && git add -A && git commit -m "..."
  git remote add origin https://github.com/HTTP404Not-Found/Bowei.git
  git push -u origin main
  ```
- 結果：✅ 已直接 push 成功（使用者授權）；明細見下方「push 結果」節。

## 六、驗證

- 副本重掃：AKIA／真實私鑰／token 檔／tfstate／kubeconfig／.env → 0 命中（唯一 Grafana 密碼已占位符化）
- \>2M 檔：僅 CRD manifests.yaml（5.7M 文字）×3、screenshots png（2.4M）——皆遠低於 GitHub 100M 單檔上限
- push 後：`gh repo view`＋`git ls-remote` 確認 remote main 存在、預設分支正確

## push 結果

- **代碼 commit**：`0a632773a910d08ca8b2281ed8c1a42b8bd2abea`（author Zero <zero@users.noreply.github.com>，branch `main`）
- **push**：✅ `git push -u origin main` → `* [new branch] main -> main`（走 SSH `github.com:HTTP404Not-Found/Bowei.git`，未被拒）
- **遠端驗證**（2026-12-17）：
  - `git ls-remote origin` → `0a632773… refs/heads/main`（與本機 HEAD 一致）✓
  - `gh repo view` → defaultBranchRef=`main`、visibility=PUBLIC、pushedAt=2026-12-17T10:20:13Z ✓
  - `https://github.com/HTTP404Not-Found/Bowei` → HTTP 200（可開啟）✓
  - remote tree（recursive）＝3,557 entries（2,828 檔＋729 目錄）、truncated=false ✓
- **git 追蹤 2,828 檔**；磁碟上有但被 .gitignore 忽略的 5 檔（皆合理）：
  - `hwyuan-infra/terraform/ca-iam/terraform.tfvars`、`lab-control-asg/terraform.tfvars`、`lab/envs/staging.tfvars` — 專案政策排除（SECRETS-MANAGEMENT.md §1.8；變數結構見 REBUILD.md §3.1.2）
  - `hwyuan-portal/frontend/next-env.d.ts`、`tsconfig.tsbuildinfo` — Next.js 標準產生物（create-next-app 預設忽略，build/dev 自動重生）
- 本報告回填於第二個 commit（`docs(WORKPKG-BX1-PREP): 回填 push 結果與遠端驗證`），代碼 commit hash 以本節所述 `0a632773…` 為準。
