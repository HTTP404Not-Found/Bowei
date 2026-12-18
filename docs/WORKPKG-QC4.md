# WORKPKG-QC4：代碼同步上傳（Bowei repo）

日期：2026-12-19（Asia/Taipei）
執行者：Hermes（mian profile）

## 任務

使用者要求「上傳所有代碼」。將本機 `/home/ubuntu/hwyuan/` 的全部改動同步到
`/home/ubuntu/hwyuan/.upload-bowei/`（GitHub repo `HTTP404Not-Found/Bowei`），
经機密掃描後 commit＋push。全部本地操作，無需 kubectl／cluster。

## 步驟與結果

### 1. 同步前狀態確認

- HEAD＝`832cc29`（＝origin/main），working tree clean，tracked 3,075 檔。
- remote：`git@github.com:HTTP404Not-Found/Bowei.git`（fetch／push 同一）。
- 排除清單 `docs/rsync-excludes.txt` 共 60 條，已含 `.upload-bowei/`（不會遞迴同步自己）。

### 2. rsync

```
rsync -a --exclude-from=/home/ubuntu/hwyuan/docs/rsync-excludes.txt \
    /home/ubuntu/hwyuan/ /home/ubuntu/hwyuan/.upload-bowei/
```

- exit 0；**無 `--delete`**（保留 repo 獨有檔）。
- 同步後 `git status`：19 檔有變（7 修改＋12 新增）。

### 3. 同步檔案清單（19 檔，+803／−9 行）

修改（7）：

| 檔案 | 對應工作包 |
|---|---|
| `hwyuan-gitops/platform/portal/backend.yaml` | gitops digest／映像設定 |
| `hwyuan-portal/backend/app/routers/builds.py` | QD3（/builds 排序） |
| `hwyuan-portal/backend/app/services/stack_deploy.py` | QE3（env／command 渲染） |
| `hwyuan-portal/backend/tests/test_builds_wpv.py` | QD3 測試 |
| `hwyuan-portal/frontend/app/apps/page.tsx` | QE4（/apps 堆疊區） |
| `hwyuan-portal/frontend/app/builds/page.tsx` | QD4（已建置映像選擇） |
| `hwyuan-portal/frontend/app/globals.css` | QE4 樣式 |

新增（12）：

- `docs/WORKPKG-QE2-probe.md`、`WORKPKG-QF2-probe.md`、`WORKPKG-QG2-probe.md`、`WORKPKG-QG3-probe.md`、`WORKPKG-QG4-probe.md`、`WORKPKG-QG5-probe.md`
- `hwyuan-portal/backend/tests/test_workpkg_qe3.py`（QE3 測試，122 行）
- `hwyuan-portal/docs/WORKPKG-QD3.md`、`WORKPKG-QD4.md`、`WORKPKG-QE4.md`
- `hwyuan-portal/frontend/lib/stacks.ts`、`stacks.test.ts`（QE4 堆疊 helper＋測試）

### 4. 機密掃描（全部通過）

- 檔名模式（`.tfstate`／`.tfvars`／`kubeconfig`／`token`／`password`／`.pem`／`.key`／`.env`／`.db`／credentials／secret）：19 檔中**零命中**。
- 內容模式（AWS `AKIA…`、`ghp_…`、`github_pat_…`、PRIVATE KEY、Slack `xox*`、OpenAI `sk-…`、JWT `eyJhbGciOi`）：**零命中**。
- 關鍵字抽檢（password／token／secret 等字樣）：命中 12 檔，逐行覆核後全部為**變數名、函式名、import、測試 fixture 或文件中已 `***` 遮罩的佔位值**（如 `MARIADB_ROOT_PASSWORD` env 名稱、`getAuthToken` import、`file:///etc/passwd` 路徑穿越測試字串），無任何實際密鑰值。

### 5. commit＋push＋驗證

- commit：`fb04776`「sync: 2026-12-18 晚間改動（QD1/QD3/QD4/QE3/QE4＋QE2/QF2/QG2-5 probes）」
- `git push origin main`：`832cc29..fb04776`，rc=0。
- 驗證：`git rev-parse HEAD`＝`git ls-remote origin main`＝`fb04776da7e9d09532762bd6c6c78891ec096261`；working tree clean（0 檔）。
- 本檔（WORKPKG-QC4.md）寫於 push 之後，隨其後一個 docs commit 入庫（見下方補記）。

## 補記

本檔本身以 follow-up commit 補推，確保 repo 內文件完整。QC3（`832cc29`）→ QC4（`fb04776`）之間無 force push、無 --delete。

## 未定義／遺留

- 本包未涉及 QD1（CPU 100m）——該改動若已在 `832cc29` 或此前同步中入庫則無事；若未入庫，git status 未顯示相關檔案變動，【不確定】QD1 改動是否落在本次 rsync 範圍（可能已在此前 commit）。
- 叢集 502／lab session 到期問題與本包無關，留待後續工作包處理。