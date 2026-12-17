# 工作包 DV：api-guide.md 更新（指向 api-reference、補列新增路由）

- 日期：2026-12-16
- 範圍：只寫 `docs/api-guide.md`（維修）＋本檔（新檔）。未改任何 backend 源碼；未刪除、未搬移任何檔案。
- 工作量：約 10 次模型呼叫（上限 25）。

## 交付摘要

| 項目 | 結果 |
|---|---|
| `docs/api-guide.md` | ✅ 已更新（236 → 271 行）：開頭聲明舊 `openapi.json`（28 路徑）已過時、不得再作為唯一來源；權威参考指向 `docs/api-reference.md`（51 路徑／64 操作） |
| 新增路由一覽 | ✅ 新章節：以表格列出 23 條舊 spec 缺少、現行後端存在的路徑（Domains／Builds／Streams／Usage／Quotas／Stacks 進階／Registry Credentials／Account／Billing 結帳退費 webhook／Abuse 檢查），並導向 api-reference.md |
| 各章節注記 | ✅ Tenants／Apps／Registries／Billing／Abuse／Stacks 各節加上「後新增操作」注記，連回新增路由一覽 |
| 附註修正 | ✅ 舊版「沒有 `/account` 路由」敘述已標記為過時（現行後端已有 Account 群組 4 操作）；資料來源段改為「即時 dump → api-reference.md」程序 |
| 繁簡校正 | ✅ 全文簡體字形（「實」「映」「濫」「管」「權」等詞之簡體寫法，十餘種）已校正為繁體中文台灣用字 |
| `docs/WORKPKG-DV.md` | ✅ 本檔 |
| backend 寫入 | 無（未碰 `hwyuan-portal/backend/` 任何檔案，含過時的 `openapi.json`） |
| 金鑰 | 無（文件中僅 `$TOKEN` 佔位符） |

## 執行步驟

1. **現況盤點**：讀 `docs/WORKPKG-DI.md`、`docs/api-guide.md`（236 行，自述「由 `backend/openapi.json` 自動整理、共 28 路徑 36 操作」）、`docs/api-reference.md`（204 行，51 路徑／64 操作）。
2. **差異計算**：以腳本解析 `hwyuan-portal/backend/openapi.json`（實測 28 paths／36 ops，確認為舊 dump）與 api-reference.md 端點表，算出 api-reference 有、舊 spec 沒有的路徑共 **23 條**；反向差異 0 條（舊 spec 無專屬路徑，api-reference 為超集）。
3. **改寫 api-guide.md**：
   - 開頭導言：聲明舊來源過時、權威参考為 api-reference.md，本指南保留為含 curl 範例的舊版 28 路徑子集指南。
   - 新增「新增路由一覽」章節（23 條路徑、10 個群組）。
   - 6 個既有章節加注記連回一覽。
   - 附註：修正 `/account` 舊敘述、改寫資料來源段。
   - 全文繁簡校正為繁體中文。
4. **驗證**：grep 確認 `openapi.json` 僅出現在「已過時／不得作為唯一來源」的語境（3 處）；`api-reference.md` 連結 15 處；掃描常見簡體字無殘留。

## 重要發現

- 舊 `openapi.json`（28 paths）是 api-reference（51 paths）的真子集：23 條差異路徑全部為「後端新增」，無路徑被移除或改名，故 api-guide 只需「補列＋導向」，無需刪除任何舊內容。
- `docs/api-guide.md` 內文多處混用簡體字形（實際、映像、濫用等詞之簡體寫法），已一併校正為繁體；此為維修範圍內允許的動作。

## 未解決事項

1. api-guide.md 本文各表仍只涵蓋舊版 28 路徑的 curl 範例；若要為 23 條新路由補完整 curl 範例，需另一工作包（本包以「一覽＋導向」符合驗收）。
   - 【WORKPKG-GT 加註（2026-12-16）】已由工作包 FW 解決：`docs/api-guide.md` 已補「新增路由 curl 範例（28 條）」章節（原 23 條＋DNS 2 條＋admin 節點 3 條，共 35 個新操作），詳見 `WORKPKG-FW.md`。本條「23 條」為 DV 當時快照數字，現行後端為 56 路徑／71 操作。
2. `hwyuan-portal/backend/openapi.json` 本體仍未重新 dump（範圍限制：不得改 backend）；CO 結束後可依 api-reference.md「更新本文件」章節程序更新。
   - 【WORKPKG-GT 加註（2026-12-16）】已由工作包 FW 解決：`openapi.json` 已重新 dump 為 56 路徑／71 操作（與即時 spec 完全一致），詳見 `WORKPKG-FW.md`。
3. `docs/INDEX.md` 等索引檔未更新（範圍限定只寫 api-guide.md＋WORKPKG-DV.md）；若索引有列 api-guide 的舊描述，建議後續工作包同步。
   - 【WORKPKG-GT 加註（2026-12-16）】`docs/INDEX.md` 已於本包（GT）更新：補收 WORKPKG-FB／FF／FJ–FZ 等新檔；api-guide 條目描述未變（仍為「詳見該檔」導向），無舊數字殘留。

*本檔由工作包 DV 產生（2026-12-16）。*
