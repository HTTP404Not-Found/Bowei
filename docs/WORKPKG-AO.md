# WORKPKG-AO：hwyuan-site 收尾（1.65／1.66／1.67／1.68）

日期：2026-12-16。範圍：`hwyuan-site/`（可寫）、本檔。未 push、未碰真實 AWS／叢集、未寫入任何金鑰。
任務來源：`plan/docs/tasks.md` 第 284–292 行（1H 介紹網站）；前輪狀態見 `hwyuan-site/STATUS.md`、`hwyuan-site/VERIFY.md`。

## 結論

四項任務皆有實際變更或明確「維持」判定：

| 任務 | 判定 | 本輪動作 |
|---|---|---|
| 1.65 S3＋CloudFront＋ACM | **維持**（程式碼完成、不 apply） | 重跑 `terraform fmt -check -recursive`（exit 0）＋`terraform validate`（Success!，Terraform v1.17.3）；未執行 apply（範圍禁止） |
| 1.66 網頁內容 | **推進**（❌→✅ 三項） | 補做手機＋桌面截圖檢查（8 張，`hwyuan-site/screenshots/`）、15 張 SVG 使用情況核對、價格數字逐字確認；`html-validate@11` 四檔重跑通過 |
| 1.67 自動部署 | **推進**（文件＋演練完成，上線維持 ❌） | OIDC 角色 placeholder 改寫為 README 文件說明（信任政策＋權限政策＋Variables 表）；用 moto 在本機完整演練 deploy job（sync×2、--delete、invalidation）；未 push |
| 1.68 架構圖頁 | **推進**（❌→✅ 兩項） | mmd↔規劃文件逐圖比對（15/15 一致）；手機水平捲動實測（390px 視口） |

## 證據

### 1.66 網頁內容完整性＋截圖清單

- 截圖：4 頁（index／architecture／status／404）×桌面 1440×900＋手機 390×844，共 8 張全頁 PNG，存 `hwyuan-site/screenshots/`（在 `site/` 之外，不上傳 S3）。清單與逐張檢查結果寫入 `STATUS.md`「手機截圖清單」節。
- 目視檢查：繁中、白底明亮簡潔、無跑版；手機版四個頁面 `scrollWidth`＝390（無水平溢出）。
- 15 張 SVG 使用情況核對：每個 `site/assets/diagrams/*.svg` 在 `architecture.html` 恰好被引用 2 次（`<img class="dg__img">`＋figcaption「開啟原尺寸」），15/15 無孤兒、無缺引用；`diagrams.css` 15 條寬度規則齊全（記錄於 `VERIFY.md` 7.4）。
- 價格：三個 HTML grep 無任何價格數字，僅 `index.html:190`「方案與價格即將公布」→ DoD「價格未定前不顯示數字」通過。
- HTML 驗證：`npx --yes html-validate@11 site/*.html` → exit 0（404／architecture／index／status）。
- 外部資源：workflow check job 同款 grep（`<script|<style|<foreignObject|src="https?://|...`）零命中。

### 1.67 部署 workflow 演練（不 push）

- `README.md` 新增兩節：「OIDC 部署角色（gha-site-deploy）說明」（4 個 GitHub Variables 表、信任政策 JSON—僅限本 repo main 分支、權限政策 JSON—僅該 bucket 寫入＋該 distribution 失效，佔位符標明 apply 後由 `outputs.tf` 取值）與「本機模擬步驟（deploy workflow 演練）」（8 步 moto 流程＋2026-12-16 演練結果＋無法本地模擬部分）。
- `.github/workflows/deploy.yml`：頭部註解補充「placeholder 說明見 README 兩節」（指令本體未動）。
- 本機演練（moto v5.2.7，`python -m moto.server -p 5000`，假 credentials＋`--endpoint-url`）：
  - 兩段 `aws s3 sync`（資產 max-age=604800、HTML max-age=300＋`text/html; charset=utf-8`）：26/26 檔上傳，`head-object` 標頭驗證正確。
  - `--delete`：多放的 `stale.txt` 被sync 刪除。
  - `cloudfront create-invalidation`：回 `Invalidation.Id=ZW4HSU4ISGTDT`、`Status: Completed`。
  - check job 兩段檢查本機重跑：外部資源 grep 通過、svg↔mmd↔html↔css 對應 exit 0。
  - 演練後清理：bucket 已刪除、moto server 已關閉。
- 無法本地模擬（如實標註）：OIDC `sts:AssumeRoleWithWebIdentity`、`production` environment 審核、Actions 部署紀錄——需首次 push 後觀察。

### 1.65 Terraform 檢視

- `terraform fmt -check -recursive` → exit 0；`terraform validate` → `Success! The configuration is valid.`（記錄於 `VERIFY.md` 7.1）。
- 明確判定：**維持**「程式碼完成、未 apply」。Cloudflare DNS、S3 直連被拒實測仍屬對外動作，維持未完成。

### 1.68 架構圖核對

- mmd↔規劃文件：程式化逐行 diff（去來源註解、忽略空白行），15/15 IDENTICAL——`architecture.md` 12 張、`ui-plan.md` 2 張、`tasks.md` 1 張，0 差異（`VERIFY.md` 7.3）。
- 手機水平捲動：390px 視口下 15 個 `.dg__scroll` 中 14 個可捲動；`dedicated-node-lifecycle` 原圖 419px 窄於視口、無需捲動（屬正常，非缺陷）；整頁無水平溢出；16/16 張圖 lazy 載入成功。
- 15 張 SVG 全數在 `/architecture.html` 渲染（桌面＋手機截圖確認）。

## 變更檔案清單

| 檔案 | 動作 |
|---|---|
| `hwyuan-site/README.md` | 新增「OIDC 部署角色說明」「本機模擬步驟」兩節 |
| `hwyuan-site/.github/workflows/deploy.yml` | 頭部註解指向 README 說明（指令未動） |
| `hwyuan-site/STATUS.md` | 1.65–1.68 表格狀態更新、新增「手機截圖清單」節、總結更新 |
| `hwyuan-site/VERIFY.md` | 新增第 7 節「AO 收尾輪驗證」（7.1–7.7） |
| `hwyuan-site/screenshots/` | 新增 8 張 PNG（desktop/mobile × index/architecture/status/404） |
| `docs/WORKPKG-AO.md` | 本檔（新增） |

未動：`site/` 網站內容、`terraform/` 程式碼、`diagrams/`、`tools/`。

## 未解決事項（皆屬對外動作，維持原判定）

1. Terraform apply（CloudFront 在 Learner Lab 曾被拒）→ 1.65 正式上線、S3 直連被拒實測。
2. Cloudflare 驗證 CNAME 與 `cloud` CNAME。
3. `gha-site-deploy` OIDC 角色實際建立＋GitHub Variables 設定＋首次 push 到 main（1.67 上線、Actions 紀錄）。
4. 正式 CloudFront CSP 環境下的資源載入實測（本機已用相同標頭測過，但非真實 CloudFront）。
5. RKE2 替代部署（`site-demo` NodePort 30082）的副本數仍為 1，Disk 穩定後可 scale 回 2（見 `STATUS.md` 部署事實節）。