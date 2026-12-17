# 工作包 DI：API 文件最終化（openapi → docs/api-reference.md）

- 日期：2026-12-16
- 範圍：只讀 `hwyuan-portal/backend`（CO 在跑，未改任何 backend 檔案）；只寫 `docs/api-reference.md`（新檔）＋本檔。未刪除、未搬移任何檔案。
- 工作量：約 8 次模型呼叫（上限 25）。

## 交付摘要

| 項目 | 結果 |
|---|---|
| `docs/api-reference.md` | ✅ 新檔，204 行；收錄 **51 個路徑、64 個操作**（驗收門檻 ≥40 端點 ✅） |
| `docs/WORKPKG-DI.md` | ✅ 本檔 |
| backend 寫入 | 無（只讀） |
| 金鑰 | 無（文件中僅 `$TOKEN` 佔位符） |

## 執行步驟

1. **即時 dump OpenAPI**：於 `backend/` 以 `.venv/bin/python` 執行 `from app.main import app; app.openapi()`，輸出存至 scratch（`openapi-fresh.json`）。結果：51 paths／64 operations（OpenAPI 3.1.0，title `hwyuan-portal-api`，version 0.1.0）。
2. **解析操作**：逐路徑逐方法抽取 tags、summary、security（Auth Y/‑）、parameters、requestBody schema 名稱、responses 狀態碼，存 `ops.json`（scratch）。
3. **產生 markdown**：以腳本將 64 個操作依 18 個標籤分組（health、tenants、catalog、apps、stacks、domains、subdomains、builds、streams、events、usage、quotas、registries、registry-credentials、account、billing、abuse、admin），每組一張表：Method／Path／說明／Auth／參數／請求本體／狀態碼；另附端點總表與更新程序。
4. **修正**：移除端點總表內的空行（表格渲染問題）。

## 最新路由收錄確認（任務指定者）

- **domains**：`/v1/apps/{app_id}/domains`（GET/POST）、`/v1/apps/{app_id}/domains/{domain_id}`（DELETE）、`…/{domain_id}:verify`（POST）— 4 操作 ✅
- **usage**：`GET /v1/usage/summary` ✅
- **builds**：`GET/POST /v1/builds`、`GET /v1/builds/{job_id}`、`POST /v1/builds/{job_id}:cancel` — 4 操作 ✅
- **compose_advanced**：`POST /v1/stacks:convert-advanced`（`compose_advanced.router`，tags=stacks）✅
- **quotas**：`POST /v1/quotas/check`、`GET /v1/quotas/limits` ✅
- **abuse**：`POST /v1/abuse/alerts/check`、`POST /v1/abuse/check-image`、`GET /v1/abuse/high-risk-images`、`POST /v1/abuse/reports` ✅
- **billing checkout/webhook**：`POST /v1/billing/checkout`、`POST /v1/billing/webhook`、`/v1/billing/topup`、`/v1/billing/refund`、`GET /v1/billing/balance` — 5 操作 ✅

## 重要發現

- **`backend/openapi.json` 已過時**：僅含 28 路徑（36 操作），落後於程式碼實際的 51 路徑／64 操作。`docs/api-guide.md` 即依該舊檔整理，故其內容缺少 domains／usage／builds／compose_advanced／quotas／abuse／billing 等新路由。
- **`docs/api-reference.md` 不存在**（檢查時），故依任務指示建立新檔，未使用 `api-reference-final.md` 替代名。

## 未解決事項

1. `docs/api-guide.md` 未更新：任務範圍限定「只寫 api-reference.md＋WORKPKG-DI.md」，故未動它。其內容仍為舊版 28 路徑；建議後續以本次 `api-reference.md` 為準，或另開工作包同步 api-guide（含 curl 範例）。
2. `backend/openapi.json` 未重新 dump（backend 唯讀限制）；CO 結束後可執行 `backend` 內文件所述指令更新，使 dump 檔與程式碼一致。
3. 表格「說明」欄直接沿用 OpenAPI `summary`（多為英文短語如 "Create Build"）；若需繁中敘述，需人工或 LLM 逐條翻譯（超出本包範圍與呼叫預算）。