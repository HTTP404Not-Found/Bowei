# WORKPKG-FG — 0.5 Docker Hub PAT ＋ 0.6a PSL 申請準備包

> 日期：2026-12-16｜執行：工作包 FG
> 範圍：只寫新檔，不改既有檔——
> - `docs/owner-actions/0.5-dockerhub.md`（新增）
> - `docs/owner-actions/0.6a-psl.md`（新增）
> - 本檔（新增）
> 限制遵守：未刪除／搬移任何檔案；未寫入任何金鑰；同一步驟失敗未達 3 次（本次零失敗）。

## 一、工作內容與產出

| 產出 | 內容 | 對應 |
|---|---|---|
| `docs/owner-actions/0.5-dockerhub.md` | Docker Hub 上游帳號→PAT（權限、到期日、存放）→Secrets Manager→驗證 的完整 step-by-step，含 GHCR／GitLab／Azure CR／Chainguard 比照表 | tasks.md 0.5、decisions.md #14、OWNER-ACTIONS D2／B6 |
| `docs/owner-actions/0.6a-psl.md` | PSL 私人區條目格式（`apps.hwyuan.uk`、`tcp.hwyuan.uk`）、RFC 8553 `_psl` TXT 驗證、PR 模板草稿文字、送出與 merge 後追蹤步骤 | tasks.md 0.6a、decisions.md #6、OWNER-ACTIONS D3／B5 |

## 二、事實依據（外部文件核對）

- Docker PAT 權限層級（`Repo Public Read-only` 為最低／預設，無法限制單一 repo）：Docker 官方 Access token reference（docs.docker.com/security/access-tokens/reference/），2026-12-16 查證。
- PSL 私人區提交規則（續約 ≥ 2 年、只收網域擁有者本人、`_psl` TXT 指向 PR 連結、驗證後永久保留、無 SLA 數週）：publicsuffix/list wiki Guidelines（2025-05 修訂版），2026-12-16 查證。
- 專案端既有結論：0.5 PAT 存放位置 `ecr-pullthroughcache/docker-hub`（phase0-baseline.md §0.5，Learner Lab 內 Secrets Manager 建立未實測——已在文件中標註）；0.6a 條目與 `_psl` 主機記錄名稱（tasks.md 0.6a DoD）。

## 三、使用者需要做的決策（本包無法代勞）

1. **D2／B6**：Docker 訂閱等級（免費／Team／Business）→ 拍板後照 0.5 文件操作。
2. **D3／B5**：PSL 是否正式送出 → 拍板「送」後照 0.6a 文件操作；送出前需完成網域續約 ≥ 2 年確認。
3. **A9 連動**：子網域回收天數（現行草稿 30 天）需在 PSL 送出前定案。

## 四、驗收對照

- [x] 兩個 step-by-step 可照做：每步含明確操作對象（哪個頁面／哪個指令）、完成判準、卡點提示；0.5 含 Secrets Manager 存放指令（token 經 stdin，不落檔不入 chat）；0.6a 含可直接複製的 PR 模板草稿與 `dig` 驗證指令。
- [x] WORKPKG-FG.md（本檔）。
- [x] 繁體中文台灣用字；無金鑰內容；未刪除／搬移檔案。

## 五、未解決事項（移交）

- `_psl` TXT 放 Cloudflare 還是 Route 53，取決於 0.14 委派進度——0.6a 文件已寫雙路徑處理方式，0.14 完成後回填。
- Learner Lab 內 Secrets Manager 建立權限未實測（0.5 文件已標註；正式環境無此問題）。
- 實際送出動作（建 PAT、送 PR）屬對外／外部帳號操作，依規則由使用者執行，本包只準備文字。
