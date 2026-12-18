# WORKPKG-PZ1 — GitHub Bowei 全量重新上傳（2026-12-18）

> 包目標：把 CZ1（60e57cf／03986bf）之後accumulated嘅全部改動（PR1–PR6、PN1、PA1–PA4、PT1、PF1、PS1、PX1、PY1、DA1、CW1、CV1、CY2、DC1、DB1、PI1、PK1 等，含 hwyuan-portal、hwyuan-gitops、hwyuan-site、charts、docs、lab AWS 設定）同步到 GitHub `HTTP404Not-Found/Bowei`（main）。
> 執行：2026-12-18（Asia/Taipei）。方法照 `docs/WORKPKG-CZ1.md`。
> 結果：commit `200dbdf` 已 push，遠端 ls-remote＋GitHub API 驗證 = 本機 HEAD。

## 1. 做了什麼
1. **前置檢查**：`.upload-bowei` remote=`git@github.com:HTTP404Not-Found/Bowei.git`、HEAD=`03986bf`、working tree 乾淨；gh（HTTP404Not-Found）＋SSH 身分驗證通過；遠端 main 與本機一致。
2. **排除清單重建**：CZ1 嘅 `cz1-rsync-excludes.txt` 已不存在，按 CZ1 §1.2 描述＋本次掃描重建（`pz1-rsync-excludes.txt`，約 50 條）：`.upload-bowei/`、巢狀 `.git/`、`.terraform/`、node_modules、.next、.venv、__pycache__、logs、*.log、.kube、kubeconfig*、`*userdata*.sh`、lab/tls/、`*.tfstate*`、`*.tfvars`（保留 `!*.tfvars.example`）、`*-token.txt`、`*password*.txt`、admin-token.txt、token_meta.json、bi1_token.json、.sg_id、pw_fingerprint.txt、creds.json、.env（保留 `!.env.example`）、*.pem、*.key、*.p12、*.pfx、id_rsa*、dev.db、*.sqlite、大 binary（crane×2、node-attestor 17.8M）。
3. **本地樹掃描**：確認 19 個敏感檔全部被排除規則覆蓋（tfvars×3、tfstate×4、kubeconfig×2、admin-token、tenant-token、operators/sy-temp-password、bi1_token、token_meta、pw_fingerprint、.sg_id、tls 私鑰×2）。lab 腳本（control/worker-userdata.sh 等）經 BL-074 改為外部注入（SSM／env），無硬編碼 token；rke2-token-*.sh 係 SSM 取用腳本（無明碼），照 CZ1 慣例保留入庫。
4. **.gitignore 同步**：本地根 `.gitignore` 補上 BX1 補充段（與上傳版一致），避免 rsync 覆蓋時丟失 BX1 清掃規則。
5. **rsync 同步**：`rsync -a --delete` ＋ 保護 filter（`P /REBUILD.md`、`P /docs/WORKPKG-CY2.md`——後者本地已無但 repo 有 tracked 版本，保留）。結果：169 檔入 commit（95 新增／74 修改），+27,733／−398 行；20.3MB 傳輸；`.git` 完好（HEAD 不變）。
6. **機密清掃**（詳 §3）：rsync 又將本機 Grafana admin-password base64 明碼覆写上傳副本 `lab/ki-git-local/ki-work/platform/kube-prometheus-stack/manifests.yaml:77206`（CZ1 §3.1 同類事件復發）→ 已還原 HEAD 嘅 `REDACTED-BX1` 標記行（該檔現與 HEAD 完全一致，不入本次 commit）。全樹 grep 確認該 base64 值無其他出現。
7. **commit＋push**：`200dbdf`「PZ1: 全量同步 2026-12-18 — 包含 PR1-6/PN1/PT1/PF1/PX1/PY1 等全部 AWS 設定與代碼」→ origin/main（FF：03986bf..200dbdf）。
8. **本報告**：`docs/WORKPKG-PZ1.md`（第二個 commit）。

## 2. 改了哪些檔
- **Commit 1（200dbdf）**：169 檔（95 新增 A／74 修改 M），+27,733／−398 行。
- **新增分佈**：hwyuan-portal 36、docs 29（WORKPKG-PR1/PR5/PN1/PS1/PW1/PI1/PJ1/PK1/PM1/PA2/PG1-3/DD1、USER-JOURNEY-1…7、DEPLOY-PIPELINE-AUDIT、uj1/uj6-evidence png）、hwyuan-gitops 26（cert-manager 3 檔、WORKPKG-DC1/PF1/PM2/PQ1/PR3/PT1/PX1/PY1、generic-app ingressroute-tls＋tests）、hwyuan-charts 3、lab 1（docs/WORKPKG-PM3.md）。
- **tracked 檔案總數**：3,034（CZ1 時 2,939）。
- **大小**：工作樹 90M（不含 .git）＋ .git 42M ≈ 132M。
- **本地樹改動**：`/home/ubuntu/hwyuan/.gitignore` 補 BX1 補充段（與上傳版對齊）。

## 3. 機密清掃清單（11 類掃描，全數通過）
| # | 掃描項 | 結果 |
|---|--------|------|
| 1 | Grafana admin-password base64 明碼 | **1 命中 → 已清掃**：ki-git-local manifests.yaml:77206 還原 `REDACTED-BX1` 行；全樹無其他出現 ✓ |
| 2 | AKIA／ASIA 雲端金鑰 | 0 命中 ✓ |
| 3 | GitHub tokens（ghp_/gho_/ghs_/ghu_/github_pat_） | 0 命中 ✓ |
| 4 | sk-/AIza/xox | 0 命中 ✓ |
| 5 | 私鑰區塊（BEGIN…PRIVATE KEY） | 0 命中 ✓ |
| 6 | aws_secret_access_key 實值 | 0 命中 ✓ |
| 7 | Bearer tokens | 0 命中 ✓ |
| 8 | client_secret 實值 | 0 命中 ✓ |
| 9 | secret 欄位 base64 值（32+ chars） | 0 命中 ✓ |
| 10 | 明文 password 字面值 | 79 初判命中 → 全部復核係 CRD schema／TS 型別定義（`password:`＋`description:`、`password='string;'`），0 真實值 ✓ |
| 11 | 禁止檔案形狀（tfvars/tfstate/db/kubeconfig/token/password/tls/creds/私鑰/大 binary） | 19 個本地敏感檔全部被排除規則覆蓋；staged 清單 0 命中 ✓ |

- 補充：JWT（eyJ…）掃描 0 命中；`lab/rc4-git/repo-secret.yaml`（git URL、無帳密）與 `lab/sg-…-backup-….json`（SG 規則 metadata、無憑證）為 benign，照樣入庫。
- `git diff --cached --name-only` 敏感檔名複查：0 命中（.example 除外）。

## 4. 驗證
- `git ls-remote origin refs/heads/main` = `200dbdf739861cfcce00093d7ce54e9547d88a0d` = 本機 HEAD ✓
- GitHub API：commit `200dbdf` 存在、files=169、pushed_at=2026-12-18T04:52:12Z ✓
- Repo visibility：**PRIVATE** ✓
- 抽樣 4 檔確認喺 GitHub 上：`docs/WORKPKG-PN1.md`、`hwyuan-gitops/platform/cert-manager/issuer.yaml`、`lab/ssm-k8s-tunnel.sh`、`docs/WORKPKG-PI1.md` → 全部 OK ✓
- `.git` 完好（rsync 前後 HEAD 不變）；REBUILD.md、docs/WORKPKG-CY2.md 經 P filter 保留 ✓

## 5. 備註
- 本機樹保留真實秘密（Grafana 明碼、tfvars、kubeconfig 等）——僅上傳副本清掃，原檔不動（BX1／CZ1 原則）。
- 巢狀 repo（hwyuan-gitops、lab/ki-git-local/ki-work、lab/rc4-git/work）自有 `.git` 已排除，內容以普通檔案上傳。
- ⚠️ 教訓：每輪 rsync 都會將本機 Grafana 明碼 password 覆写上傳副本（已第三次）——呢個值一直留喺本機 `lab/ki-git-local/.../manifests.yaml`。長遠建議：本機該檔都清掃／佔位化，或喺排除清單加入该檔。
- 第二個 commit（本報告）：`docs(WORKPKG-PZ1): PZ1 sync report`。
