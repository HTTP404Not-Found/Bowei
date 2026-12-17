# 工作包 FW：BL-044／045 — 重新 dump `openapi.json`、`api-guide.md` 補新路由 curl 範例

- 日期：2026-12-16
- 範圍：只寫 `hwyuan-portal/backend/openapi.json`、`docs/api-guide.md`、`docs/WORKPKG-FW.md`（本檔）。未修改 backend 源碼、未改其他文件；未刪除或搬移任何檔案；未寫入任何金鑰。
- 工作量：約 14 次模型呼叫（上限 25）。

## 結論

| 項目 | 結果 |
|---|---|
| BL-045 `openapi.json` 重新 dump | ✅ 以 `backend/.venv/bin/python` 執行 `app.main:app.openapi()` 後寫回；現為 **56 路徑／71 操作**（原 28 路徑／36 操作），與即時 dump 完全一致 |
| 驗收所述「51 paths」 | ⚠️ 現行後端實測為 **56 paths**。51 路徑／64 操作是 `api-reference.md` 的中間快照；工作包 CO 之後新增 DNS（2 路徑／4 操作）與 admin 節點操作（3 路徑／3 操作），故為 56。本包據實 dump，未刪減任何路徑 |
| BL-044 `api-guide.md` curl 範例 | ✅ 新增「新增路由 curl 範例（28 條）」章節，涵蓋舊 `openapi.json` 沒有的全部 28 條路徑（原 23 條＋DNS 2 條＋admin 節點 3 條）與 35 個新操作（含既有路徑上的 `DELETE /v1/tenants/me`） |
| 一覽表／狀態段／附註 | ✅ 更新為 28 條新路徑、56 路徑／71 操作；並標示 `api-reference.md` 仍停留在 51 路徑／64 操作、尚缺 DNS 與節點兩組，待後續同步 |
| 本檔 `docs/WORKPKG-FW.md` | ✅ 已建立 |

## 證據

- **dump 與比對**（於 `hwyuan-portal/backend`）：
  - `.venv/bin/python` 執行 `from app.main import app; spec = app.openapi()` → 輸出 `wrote 56 paths`。
  - 重新載入 `openapi.json` 與即時 `app.openapi()` 比對：`disk paths 56 ops 71`、`paths equal live: True`、`spec equal live: True`。
  - 差異：舊檔 28 paths／36 ops → 新檔 56 paths／71 ops（新增 28 條路徑、35 個操作；舊有路徑被移除或改名者 0 條）。
  - `openapi.json` 大小：70,668 → 144,861 bytes。
  - 換算：`api-reference.md` 的 51 路徑／64 操作 ＋ 工作包 CO 的 DNS 2 路徑／4 操作 ＋ admin 節點 3 路徑／3 操作 ＝ 56 路徑／71 操作（與 dump 完全吻合）。
- **`docs/api-guide.md`**：270 → 434 行；新增 11 組 curl 範例（Domains、Builds、Streams、Usage／Quotas、Stacks 進階、Registry Credentials、Account、Billing、Abuse、DNS、Admin 節點維護）。
  - 以腳本將 28 條新路徑的 `{param}` 轉為 `$APP_ID`、`$DOMAIN_ID`、`$JOB_ID`、`$REGISTRY_ID`、`$NODE_ID` 等變數後逐條比對：`new paths total: 28, missing in guide: []`。
  - 上述 28 條路徑共 34 個操作，加 `DELETE /v1/tenants/me` 共 35 個新操作，全部有對應 curl 範例。
  - Markdown 程式碼圍籬共 46 個（偶數、成對平衡）。
- **用字**：以簡體字集合掃描 `docs/api-guide.md` 無命中。
- **`openapi.json` 的簡體字**：偵測到 14 個不同簡體字形（來自 backend docstring 的簡體描述，例如「實際資源清理」、「物件歸屬」、「對應的租戶」、「嘗試次數達上限」等詞在來源中採簡體寫法；本包未改源碼）；詳見未解決事項第 3 點。
- **金鑰**：範例僅用 `$TOKEN`、`$REGISTRY_USER`、`$REGISTRY_PASSWORD` 等佔位符；無真實金鑰。

### 驗證指令（可重現）

```bash
cd /home/ubuntu/hwyuan/hwyuan-portal/backend
.venv/bin/python - <<'PY'
import json
from app.main import app
spec = app.openapi()
json.dump(spec, open('openapi.json', 'w', encoding='utf-8'), indent=2, ensure_ascii=False)
print('wrote', len(spec['paths']), 'paths')
PY
.venv/bin/python - <<'PY'
import json
from app.main import app
live = app.openapi(); disk = json.load(open('openapi.json'))
ops = lambda s: sum(1 for v in s['paths'].values() for m in v if m in ('get','post','put','patch','delete'))
print('disk paths', len(disk['paths']), 'ops', ops(disk), 'equal live:', disk == live)
PY
```

## 執行步驟

1. **盤點**：讀 `docs/WORKPKG-DV.md`、`docs/api-reference.md`、`docs/api-guide.md`、`docs/WORKPKG-CO.md`；檢視 `backend/openapi.json`（28 paths／36 ops）與 `backend/app/main.py` 註冊的 routers。
2. **重 dump**：以 `.venv/bin/python` 呼叫 `app.openapi()`，以 `indent=2, ensure_ascii=False` 寫回 `hwyuan-portal/backend/openapi.json`；驗證與即時 spec 完全相等（56 paths／71 ops）。
3. **差異計算**：新舊 path 集合比對 → 新增 28 條路徑、0 條移除；新路徑共 34 個操作，加上既有路徑新操作 `DELETE /v1/tenants/me` 共 35 個新操作。
4. **更新 `docs/api-guide.md`**：
   - 狀態段改為 56 路徑／71 操作，並註明 `api-reference.md` 仍為 51／64 待同步。
   - 「新增路由一覽」改為 28 條，補列 DNS（工作包 CO）與 Admin 節點維護（工作包 CO）兩列。
   - 新增「新增路由 curl 範例（28 條）」章節（11 組），以最短可行範例覆蓋每一條新路徑與 35 個新操作。
   - Admin 章節加註節點操作；附註更新權威來源與更新紀錄連結。
5. **驗證**：路徑覆蓋腳本、圍籬平衡、簡體字掃描、`openapi.json` 與即時 spec 相等。

## 重要發現

- `docs/WORKPKG-DV.md` 所記的 23 條新路由是工作包 CO 落地前的快照；CO 之後多了 DNS（`/v1/dns/zones`、`/v1/dns/records`）與 admin 節點（cordon／drain／uncordon）共 5 條路徑，故現行後端為 56 paths（非驗收文字所寫的 51）。
- 舊 `openapi.json` 的 28 條路徑全部保留於新 spec（old-only 0 條），新舊為嚴格超集關係；api-guide 原有 28 路徑的內容無需刪除。

## 未解決事項

1. **`docs/api-reference.md` 仍停在 51 路徑／64 操作**：未含 DNS（2 路徑／4 操作）與 admin 節點操作（3 路徑／3 操作）；因不在本包可寫範圍，未修改。建議後續工作包依最新 56 路徑／71 操作 dump 重生該檔。
2. **其他文件數字未同步**：`docs/WORKPKG-DV.md` 仍記載 23 條（歷史紀錄，未改）；`docs/INDEX.md`、`STATUS-MATRIX.md` 等若有引用舊的 28／51 路徑數字，未在本包範圍內檢查與更新。
3. **`openapi.json` 內少數簡體字**：`app/routers/abuse.py` 等 docstring 的簡體描述（例如「嘗試次數達上限」在來源中採簡體寫法）原樣進入 dump（共 14 個不同簡體字形）；如要全面繁體化，須修改 backend 來源後重新 dump（範圍外）。
4. **快照性質**：`openapi.json` 為 2026-12-16 當下 dump；後端若再有路由變更，需重跑上述 dump 指令並同步 api-guide。

*本檔由工作包 FW 產生（2026-12-16）。*
