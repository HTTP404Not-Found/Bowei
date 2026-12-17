# ONBOARDING — 新人上手路線圖

> 目標：讓新加入的工程師（工程、維運、法遵均可）在最短時間建立正確的全局觀，
> 知道「現在到底做到哪、哪些是骨架、哪些已實測」。
> 原則：**先讀文件、再看程式碼、最後碰 Lab 環境**；Lab 動作一律先問。
> 更新：2026-12-16。

## 全局前提（第一天就要記住）

- 本工作區是「文件與程式碼工作區」，依據 `hwyuan-cloud-plan v0.11`（166 項任務）產出。
- **所有 repo 尚未 push 到 GitHub、尚未接 Argo CD 實際 apply**；骨架不算完成。
- 真實狀態只看两处：`STATUS-MATRIX.md`（166 項逐條）與各 repo 的 `STATUS.md`。
- ⚠️ `lab/kubeconfig.yaml` 含憑證，**只准唯讀、勿提交、勿外流**；文件內不得寫任何金鑰。

---

## Day 1：建立全局觀（讀為主，不做任何部署）

| 順序 | 讀什麼 | 重點 |
|---|---|---|
| 1 | [`../README.md`](../README.md) | 目錄結構、各 repo 一句話定位、Lab 部署現況摘要 |
| 2 | [`INDEX.md`](INDEX.md) | docs/ 全部檔案導覽；知道每份文件的狀態（草稿／已實測／待拍板） |
| 3 | [`STATUS-MATRIX.md`](../STATUS-MATRIX.md) | 166 項任務總覽：完成 22／部分 134／未開始 7／本機無法 3（2026-12-16 最新重算，見矩陣「統計」節；第二輪時點為 3／64／97／2） |
| 4 | [`glossary.md`](glossary.md) | 專有名詞表（租戶、attestor、信任分級等），之後所有文件的共同語言 |
| 5 | [`demo-guide.md`](demo-guide.md) | 實際 demo 流程：Lab 上 nginx/whoami、靜態站、portal 分別怎麼看 |

**Day 1 實作（只讀不寫）**：
- [ ] 用 `grep -rn "待使用者確認" docs/decisions.md` 感受「未拍板」項目的分布。
- [ ] 打开 `lab/DEPLOY_STATE.md`，對照 README 的 Lab 摘要，確認 4 節點 Ready、portal 1/1 Running 的事實。
- [ ] **不要**執行任何 `terraform apply`、`kubectl apply`、`teardown*.sh`。

---

## Week 1：理解架構與資料流（讀 + 局部動手）

| 主題 | 讀什麼 | 做什麼 |
|---|---|---|
| 架構 | [`architecture-summary.md`](architecture-summary.md) | 畫出（或默寫）infra → GitOps → operators → portal 的分層圖，對照不懂的名詞回查 glossary |
| 資料模型 | [`DATA-MODEL.md`](DATA-MODEL.md) | 讀 tenant／GPU 配額的核心表結構；注意與 alembic migration 是否一致 |
| API | [`api-guide.md`](api-guide.md) | 用 `curl` 對 Lab 上唯讀 endpoint 做一次 GET（僅讀取） |
| 前端路由 | [`FRONTEND-ROUTES.md`](FRONTEND-ROUTES.md) | 走一遍 portal 前端路由表，理解每個頁面對應哪個後端 API |
| 成本 | [`cost-model.md`](cost-model.md) | 注意：除實查外皆【推定】數字，引用時必須標注 |
| 安全底線 | [`SECURITY-BASELINE.md`](SECURITY-BASELINE.md)、[`EXPOSURE-SCAN.md`](EXPOSURE-SCAN.md)、[`ISOLATION-TEST.md`](ISOLATION-TEST.md) | 理解隔離測試 BLOCKED 的原因（環境阻塞，非腳本缺陷） |

**Week 1 實作**：
- [ ] 在本機跑一次各 repo 的既有測試腳本（如 `hwyuan-operators/tests/` 內的唯讀測試），記錄輸出。
- [ ] 挑一份 runbook（建議 [`runbooks/tenant-suspension.md`](runbooks/tenant-suspension.md)）逐條標記 `[待實測]` 段落，形成「回填清單」。
- [ ] 向 mentor 請教 `docs/decisions.md` 中 2–3 個【推定】決策的背景。

---

## Week 2：進入工作流（開始貢獻，但仍不碰對外動作）

| 主題 | 讀什麼 | 做什麼 |
|---|---|---|
| 開發流程 | [`CI.md`](CI.md)、[`TEST-SUMMARY.md`](TEST-SUMMARY.md)、[`QA-FIXES.md`](QA-FIXES.md) | 理解 CI 現況（純寫檔、未實際跑過）與已知 QA 修正項 |
| 已知風險 | [`known-issues.md`](known-issues.md)、[`risks-status.md`](risks-status.md)、[`ONCALL-CHEATSHEET.md`](ONCALL-CHEATSHEET.md) | 背誦 DiskPressure 抖動、kubeconfig 權限兩條紅線 |
| 加新元件 | [`ADDING-AN-OPERATOR.md`](ADDING-AN-OPERATOR.md) | 照模板寫一個 operator 骨架（僅本機，不 push） |
| 法遵輪廓 | [`legal/`](legal/)（ToS、privacy、AUP、abuse-report-process） | 只需知道「待律師審閱」，不要對外引用條款內容 |
| 營運輪廓 | [`ops/`](ops/)（退戶、配額、留存、SLA） | 了解租戶生命週期文件在哪 |
| 下一步工作 | [`NEXT-ACTIONS.md`](NEXT-ACTIONS.md)、[`WORK-BREAKDOWN-REMAIN.md`](WORK-BREAKDOWN-REMAIN.md) | 挑一個「本機可做」的任務開始做 |

**Week 2 實作（可交付）**：
- [ ] 完成一份 runbook 的 `[待實測]` 回填（需 mentor 同意環境操作範圍）。
- [ ] 或對 `docs/decisions.md` 任一待拍板項寫出比較表，供使用者決策。
- [ ] 送一次 PR／diff 給 mentor review（本機分支即可，因 remote 尚未建立）。

---

## 红线（任何时候）

1. 不 push 到 GitHub、不 apply 到 Lab、不執行 `lab/teardown*.sh` —— 除非使用者明確指示。
2. 不在任何文件、commit、截图中写入金鑰、token、kubeconfig 内容。
3. 法遵条款未經律師審閱前，不對外引用。
4. 引用成本數字時標注【推定】。

## 檢查自己是否上手

能回答以下問題即可畢業：
- 166 項任務目前完成多少？依據哪個檔案？
- 租戶隔離測試的最終狀態與原因是什麼？
- `hwyuan-gitops/` 為什麼還不能 say「GitOps 已落地」？
- Lab 上 portal 跑在哪個 namespace、用什麼映像 tag？
- 哪些文件在等律師、哪些在等使用者拍板？
