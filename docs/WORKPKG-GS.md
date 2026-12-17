# 工作包 GS：將 `docs/api-reference.md` 重生至 56 paths／71 ops

- 日期：2026-12-16
- 範圍：只寫 `docs/api-reference.md`、`docs/WORKPKG-GS.md`（本檔）。未修改 backend 源碼與 `openapi.json`（僅讀取）；未改其他文件；未刪除或搬移任何檔案；未寫入任何金鑰。
- 工作量：約 8 次模型呼叫（上限 25）。

## 結論

| 項目 | 結果 |
|---|---|
| `docs/api-reference.md` 重生 | ✅ 由 `hwyuan-portal/backend/openapi.json`（工作包 FW 於 2026-12-16 dump 之 56 路徑／71 操作快照）以腳本完整重生，收錄全部 71 個操作 |
| DNS 2 路徑 | ✅ 新增「DNS（Route 53 記錄管理）」分組：`GET /v1/dns/zones`（公開）、`GET/POST/DELETE /v1/dns/records`（Auth=Y）共 4 操作 |
| admin 節點 3 路徑 | ✅ Admin 分組補入 `POST /v1/admin/nodes/{node_id}:cordon`、`:uncordon`、`:drain`（皆 Auth=Y）；Admin 操作數 5 → 8 |
| 端點總表 | ✅ 改為 19 個分組（原 18＋DNS），並新增「路徑數」欄與總計列（56／71） |
| 舊檔殘留錯誤修正 | ✅ 舊檔「注意」段宣稱 `openapi.json` 僅含 28 路徑落後於程式碼——FW 已重 dump，此註記更新為「已與即時 spec 一致」；另修正舊檔「唯讀原则」簡體字為「唯讀原則」 |
| 本檔 `docs/WORKPKG-GS.md` | ✅ 已建立 |

## 證據

- **來源核對**：`openapi.json` 實測 `paths 56`、`ops 71`（以 `.venv/bin/python` 計數 `get/post/put/patch/delete`）。
- **覆蓋比對腳本**：解析新 `api-reference.md` 表格列（Method＋Path）與 spec 逐條比對：
  - `spec ops 71 doc ops 71`；`missing in doc: []`；`extra in doc: []`。
  - `spec paths 56 doc paths 56`；path 對稱差集為空集合。
- **分組統計**：health 1、tenants 3、catalog 3、apps 7、stacks 10、domains 4、subdomains 1、dns 4、builds 4、streams 2、events 2、usage 1、quotas 2、registries 3、registry-credentials 3、account 4、billing 5、abuse 4、admin 8 → 合計 71 操作／56 路徑，與 spec 完全吻合。
- **用字**：以簡體字集合掃描新檔無命中（含修正舊檔的「原则」）。
- **金鑰**：全檔僅 `$TOKEN`、`$BASE` 佔位符；無真實金鑰。
- 檔案變更：`docs/api-reference.md` 204 → 218 行（原地更新，未刪除或搬移）。

## 執行步驟

1. **盤點**：讀 `docs/WORKPKG-FW.md`（56／71 dump 紀錄）、舊 `docs/api-reference.md`（51／64 快照）、`openapi.json` 計數確認 56 paths／71 ops。
2. **盤點新路由**：自 spec 抽出 DNS 4 操作與 admin 節點 3 操作的 summary、security、參數、請求本體、狀態碼；確認 `GET /v1/dns/zones` 無 security（公開），其餘 DNS 操作與節點操作皆 `HTTPBearer`。
3. **寫產生器腳本**（暫存於 scratch，非 repo 檔）：解析 spec → 按 tag 分組（19 組，DNS 插在 Subdomains 後）→ 逐操作輸出 Method／Path／說明／Auth／參數（`name:p`／`name:q`）／請求本體（schema 名或 `application/json`）／狀態碼；保留舊檔慣例段與「更新本文件」段格式。
4. **驗證**：路徑／操作雙向比對（見證據）、簡體字掃描、總表加總核對。
5. **落地**：以驗證通過的輸出原地覆蓋 `docs/api-reference.md`；建立本檔。

## 重要發現

- 舊檔的「Account」分組已含 `DELETE /v1/tenants/me`，與新 spec 一致；本次差異純粹是 DNS 分組（4 操作）與 admin 節點 3 操作，以及總表數字（51→56、64→71）。
- `/v1/admin/events/stream` 在 spec 中 tag 為 `events`（非 `admin`），沿用舊檔分組方式歸於 Events 分組，未改動。
- `GET /v1/dns/zones` 為公開端點（無 security），已於「慣例」段之公開端點列舉中補註。

## 未解決事項

1. **`docs/INDEX.md`、`STATUS-MATRIX.md`** 若引用舊 51／64 數字，不在本包範圍，未檢查與更新。
2. **`openapi.json` 內少數簡體字**（FW 已記錄，來自 backend docstring，共 14 個字形）：本檔表格僅使用 spec 的 summary／schema 名，未逕自引入；全繁化需改 backend 源碼（範圍外）。
3. **快照時效**：本檔為 2026-12-16 spec 快照；後端若再有路由變更，需重跑「更新本文件」段之指令並同步。

*本檔由工作包 GS 產生（2026-12-16）。*
