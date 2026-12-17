# LINK-CHECK-AFTER：plan 文件復參後檢查報告

- 產生時間：2026-12-16（重跑 `scripts/link-check.py`）
- 動作：已將原計畫文件 `cp -a` 至 `/home/ubuntu/hwyuan/plan/`（唯新增，未改任何既有檔）：
  - `plan/README.md`
  - `plan/docs/tasks.md`、`plan/docs/architecture.md`、`plan/docs/project-brief.md`、`plan/docs/ui-plan.md`
- 掃描結果：154 個 md 檔、25 個 Markdown 連結、1554 個行內程式碼引用
- **剩餘無效引用：50 個**（明細見 `docs/LINK-CHECK.md`）

## 與前次（41 個）差異說明

前次報告（41 broken）產生於 06:32–06:53 間其他任務大量編輯 docs/ 之前。
本次複製「只新增檔案、掃描範圍不變」，在邏輯上不可能增加 broken 數
（plan/ 不在掃描目錄內；新檔只讓檔案索引變大、只會讓引用更容易解析）。
41 → 50 的增加來自同期其他文件編輯引入的新引用，與本次複製無關。

## 剩餘 50 個 broken 分類

| 類別 | 數量 | 說明 |
|---|---|---|
| `_aws-preflight.md` | 12 | 引用 scratch 內檔案，未納入 repo |
| 截圖 PNG（SCREENSHOT-GUIDE.md） | 9 | `01-store.png` 等截圖尚未產出 |
| `hwyuan-cloud-plan-v0.11/docs/*` | 5 | 見下方說明 |
| `_task-index.json` | 4 | scratch 內檔案 |
| ops/account-deletion 資料檔 | 4 | `manifest.json`、`apps.json`、`usage.csv`、`audit.json` |
| `config.yaml` | 3 | 未存在 |
| scratch 絕對路徑（`~/.hermes/...plan...`） | 2 | 不可解析的絕對路徑引用 |
| `secrets.yaml` | 2 | 刻意不入 repo（参见 GITIGNORE-NOTE） |
| 其他散落引用 | 9 | `lab/RECOVERY.md`、`charts/generic-app/VERIFY.md`、`compose.yaml` 等 |

## 關於 `hwyuan-cloud-plan-v0.11/docs/*` 的 5 個引用

`docs/STATUS-PHASE2-DOCS.md`、`risks-status.md`、`decisions.md`、`evaluations/phase2-remaining.md`、`hwyuan-operators/STATUS.md`
引用的是 `hwyuan-cloud-plan-v0.11/docs/tasks.md` 等路徑，而本次依任務規格將文件放在 `plan/docs/`，
故這 5 個引用仍解析失敗。

**建議（未執行，屬既有檔案修改，超出本任务「唯新增」範圍）**：
建立符號連結 `ln -s plan /home/ubuntu/hwyuan/hwyuan-cloud-plan-v0.11`（唯新增），
即可讓這 5 個引用一次修復；剩餘 broken 將降至 45。

## 驗收

- `plan/docs/{tasks,architecture,project-brief,ui-plan}.md` 與 `plan/README.md` 已存在，可比對原計畫（來源：scratch `hwyuan-cloud-plan-v0.11/`，內容一致，cp -a 保留時間戳）。
