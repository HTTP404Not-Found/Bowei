# WORKPKG-CZ1 — GitHub Bowei 同步 push（2026-12-18）

> 包目標：把 BX1（0ccc3b9）之後所有本機改動（BZ1–CZ1 累計）同步到 GitHub `HTTP404Not-Found/Bowei`（main），完成機密清掃並 push。
> 執行：2026-12-18（Asia/Taipei）。方法照 `docs/WORKPKG-BX1-PREP.md`。
> 结果：commit `60e57cf24a068cdbc1256cd5eb1c73bdf3da273b` 已 push，遠端 ls-remote 驗證 = 本機 HEAD。

## 1. 做了什麼
1. **前置檢查**：`.upload-bowei` remote=`git@github.com:HTTP404Not-Found/Bowei.git`、HEAD=`0ccc3b9`、working tree 乾淨；gh（HTTP404Not-Found）＋ SSH（github_zero key）身分驗證通過；遠端 main 與本機一致。
2. **rsync 同步**：排除清單 `cz1-rsync-excludes.txt`（53 行：.terraform、node_modules、.next、.venv、__pycache__、logs、.kube、大 binary（crane×2、node-attestor 18M）、巢狀 .git、dev.db、*.sqlite、*.tfstate*、*.tfvars、kubeconfig*、*-token.txt、*password*.txt、token_meta.json、bi1_token.json、.sg_id、lab/tls/、control/worker-userdata.sh、*.pem、*.key、id_rsa*、creds.json）。結果：428 檔傳輸、約 109 檔新建、僅 1 筆刪除（REBUILD.md）——`P /REBUILD.md` 保護規則未擋住，故同步前備份、同步後還原（位元組不變）。`.upload-bowei` 自有 `.git` 經排除未被覆蓋（同步前後 HEAD 皆 0ccc3b9）。
3. **機密清掃**（詳 §3）：
   - Grafana admin-password 重新占位符化：rsync 以本機明碼 base64 值覆写了上傳副本 `lab/ki-git-local/ki-work/platform/kube-prometheus-stack/manifests.yaml:77206`，已改回 `REDACTED-BX1`（BX1 原標記＋CZ1 註記）。另兩份副本（hwyuan-gitops、rc4-git/work）無此明碼。
   - 刪除磁盤殘留 3 個 `*.tfvars`（untracked＋被 ignore，不會入 push；依任務排除清單清掉）：`hwyuan-infra/terraform/{lab/envs/staging,lab-control-asg,ca-iam}/`。
4. **README**：本機 README 已於 12-18 更新為「✅ 已 push」狀態（任務所述 12-16 舊描述已不存在）；僅順手修復過時的工作包計數行（A–CM 71 份 → A–CZ 455 份＋gitops 22 份）。
5. **commit＋push**：`60e57cf`「sync: 2026-12-18 update (BZ1–CZ1 cumulative)」→ origin/main（FF，base 顯示 `0a77634`＝ remote 短暫處於較舊祖先 commit，被本次 push 覆蓋，無損失）。
6. **本報告**：`docs/WORKPKG-CZ1.md`（第二個 commit）。

## 2. 改了哪些檔
- **Commit 1（60e57cf）**：211 檔（108 新增 A／103 修改 M），+21,931／−6,046 行。
- **tracked 檔案總數**：2,938（BX1 時 2,828）。
- **大小**：工作樹 87M（不含 .git）＋ .git 37M ≈ 124M。
- **主要內容**：docs/ 新 WORKPKG（BZ1–CZ1 係列、INCIDENT-CY1-repetition-loop、cf1-n8n-url-503.png）、hwyuan-gitops/（policies、scripts、tests、VAP-FIX、platform 31 元件）、hwyuan-portal/（backend、frontend、docs）、lab/DEPLOY_STATE.md、README.md、REBUILD.md（還原 unchanged）。

## 3. 機密清掃清單（11 類掃描，全數通過）
| # | 掃描項 | 結果 |
|---|--------|------|
| 1 | Grafana  real 密码 base64 值 | 已重新清掃為 `REDACTED-BX1` ✓（唯一命中 ki-git-local manifests.yaml:77206） |
| 2 | AKIA／ASIA 雲端金鑰 | 0 命中 ✓ |
| 3 | GitHub tokens（ghp_/gho_/ghs_/ghu_/github_pat_） | 0 命中 ✓ |
| 4 | sk-/AIza/xox | 0 命中 ✓ |
| 5 | 私鑰區塊（BEGIN…PRIVATE KEY） | 無真實 PEM；external-secrets manifests 含 `[REDACTED PRIVATE KEY]` 佔位符（ prior 清掃产物，126 bytes 短行）✓ |
| 6 | aws_secret_access_key | 全 benign：velero cronjob printf 格式字串、ebs-csi 環境變數名、CRD schema 說明文字 ✓ |
| 7 | Bearer tokens | 0 命中 ✓ |
| 8 | client_secret | 0 命中 ✓ |
| 9 | secret 欄位 base64 值 | 0 命中（Grafana 已清掃）✓ |
| 10 | 明文 password 字面值 | 0 命中（排除 placeholder／變數後）✓ |
| 11 | 禁止檔案形狀（tfvars/tfstate/db/kubeconfig/token/password/tls/creds/大 binary） | 僅 3 tfvars 磁盤殘留 → 已刪 ✓；無 tfstate/db/kubeconfig/tls/creds/大 binary ✓ |

- **clientId=*** 0 個值（僅 CRD schema 欄位名定義）。
- **tracked 敏感檔名**（ADMIN-TOKEN.md、KUBECONFIG-AND-ACCESS.md、ecr-auth-token.yaml×2、token.py、bi1_get_token.py、rke2-token-publish/ssm.sh、TFSTATE.md、terraform.tfvars.example）：BX1 已驗證為 mock／占位符／SSM 引用／schema 文件；本次複扫無真實秘密。
- **ADMIN-TOKEN.md 複查**：無 JWT（eyJ…）、無 32+ hex、無 40+ base64 長字串 → 無真實 token；含 email／Cognito sub（PII），repo 現為 PRIVATE，風險可接受，維持 BX1 決定。

## 4. 驗證
- `git ls-remote origin refs/heads/main` = `60e57cf24a068cdbc1256cd5eb1c73bdf3da273b` = 本機 HEAD ✓
- `.upload-bowei/.git` 完好（rsync 前後 HEAD 不变，`git status` 正常）✓
- REBUILD.md 保留（同步後還原，與 BX1 版位元組相同）✓
- 上傳版 `.gitignore` BX1 補充段保留（`- /.gitignore` 規則生效）✓
- Repo visibility：**PRIVATE**（gh repo view 實測；BX1 文件所載「PUBLIC」已過時）
- 禁止檔案複查：上傳樹內無 kubeconfig／tls／token.txt／password.txt／tfstate／db／creds ✓

## 5. 備註
- 本機樹保留真實秘密（Grafana 明碼、tfvars、kubeconfig 等）——僅上傳副本清掃，原檔不动（BX1 原則）。
- 巢狀 repo（hwyuan-gitops、lab/ki-git-local/ki-work、lab/rc4-git/work）自有 `.git` 已排除，內容以普通檔案上傳。
- push base `0a77634`：FF 成功 ⇒ 0a77634 必為 60e57cf 祖先 ⇒ 無任何 commit 遺失；remote 曾短暫落後於較舊 commit，已被本次 push 覆蓋。
- 第二個 commit（本報告）：`docs(WORKPKG-CZ1): CZ1 sync report`。