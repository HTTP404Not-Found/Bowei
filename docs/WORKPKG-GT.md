# WORKPKG-GT — 文件小修 bundle（VELERO-TEST 14→13、EF／DV 加註、INDEX 補收）

- 日期：2026-12-16
- 範圍：只寫 `lab/VELERO-TEST.md`、`docs/WORKPKG-EF.md`、`docs/WORKPKG-DV.md`、`docs/INDEX.md`、`docs/WORKPKG-GT.md`（本檔）。未刪除或搬移任何檔案；未寫入任何金鑰；同一步驟失敗 3 次即停手（本次無任何步驟失敗）。
- 工作量：約 12 次模型呼叫（上限 25）。

## 結論

| 項目 | 結果 |
|---|---|
| a) `lab/VELERO-TEST.md`「14 個 CRD」→13 | ✅ 第 19 行已更正為「13 個 CRD created」，並就地加兩行更正註（引用 WORKPKG-FZ／BL-041：實測 13 個 `*.velero.io` CRD 含 VSL，「14」為文件筆數誤差） |
| b) `docs/WORKPKG-EF.md` §三.5 加註 | ✅ 未解 5「差异未深查」下加註「已查清：13（含 VSL CRD）」，交叉引用 `WORKPKG-FZ.md`，並註明 VELERO-TEST.md 已同步更正；原文未刪未改 |
| c) `docs/WORKPKG-DV.md` 未解 1／2 加註 | ✅ 未解 1（api-guide 僅舊 28 路徑範例）加註已由 FW 解決（補 28 條新路徑 curl 範例，現行 56 路徑／71 操作）；未解 2（openapi.json 未重 dump）加註已由 FW 解決（56 路徑／71 操作，與即時 spec 一致）。另為未解 3（INDEX 未更新）加註本包已補收 |
| d) `docs/INDEX.md` 補收新檔 | ✅ WORKPKG 區補收 19 份：FB、FF、FJ–FZ（17 份）＋GT（本檔）；檔頭更新註記改為 GT（16:10），FE 註記保留為「前次更新」；另修正 api-guide.md 條目為 56 路徑／71 操作（FW 後已過時）、api-reference.md 條目加註仍為 51 路徑快照待重生 |
| FZ 未解 1／3、FW 未解 2 之交辦 | ✅ FZ 未解 1（VELERO-TEST 第 19 行）與未解 3（EF §三.5）已由本包處理；FW 未解 2 中「INDEX.md 引用舊 28／51 路徑數字」部分已由本包修正（STATUS-MATRIX.md 不在本包範圍，見未解事項） |

## 證據

- **VELERO-TEST.md**：`sed -n '17,21p' lab/VELERO-TEST.md` 可見第 19 行「13 個 CRD created」＋第 20–21 行更正註；全文 grep「14 個 CRD」已無命中（僅更正註內以引用方式提及原文）。
- **WORKPKG-EF.md**：§三.5 條目原文完整保留，其下新增一行「【WORKPKG-GT 加註（2026-12-16）】已查清：實測為 **13** 個 `*.velero.io` CRD（含 VSL CRD）…詳見 `WORKPKG-FZ.md`（BL-041）」。
- **WORKPKG-DV.md**：未解 1／2／3 各新增一行【WORKPKG-GT 加註】；三條原始文字未動。加註內容與 `WORKPKG-FW.md` 結論一致（FW：openapi.json 56 路徑／71 操作、api-guide 補 28 條新路徑 curl 範例）。
- **INDEX.md**：`grep -c "WORKPKG-F[BZ]" ` 等逐檔核對——補收前 FB／FF／FJ–FZ／GT 皆 0 命中，補收後各 1 命中；`docs/` 實有 WORKPKG-F*.md 共 24 份（FA–FZ，缺 FG 以外無缺口者如 FF 均已入表）。api-guide 條目新數字（56／71）與 `api-guide.md` 第 3 行狀態段一致。
- **交叉引用一致性**：`WORKPKG-FZ.md` 未解 1 所述「VELERO-TEST.md 第 19 行仍寫 14 個 CRD」之問題已由本包修正（FZ 原檔未改，屬歷史紀錄）；`docs/BACKLOG.md` BL-041 之結案標記不在本包範圍（見未解事項 1）。
- **用字**：本包新增文字皆為繁體中文；VELERO-TEST.md 原有兩處簡體字（第 152「数据」、175「路径」「关闭」）為既存內容、不在本包更正範圍，未動。
- **金鑰**：本包所有產出無任何金鑰、token 或憑証值。

## 未解決事項

1. **`docs/BACKLOG.md` BL-041 未標結案**：FZ 未解 2 所述；BACKLOG.md 不在本包可寫範圍，未修改。建議下一文件包標記結案並引用 `WORKPKG-FZ.md` 與本檔。
2. **`STATUS-MATRIX.md` 第 143／332 行仍記「51 paths／64 operations」**：FW 未解 2 之一部；該檔不在本包範圍。此為 DI 當時快照之歷史記載，是否更新屬主 agent 決策。
3. **`docs/api-reference.md` 本體未重生**：仍為 51 路徑／64 操作，待依最新 56 路徑 dump 重生（FW 未解 1）；本包僅在 INDEX 條目加註提醒，未改該檔。
4. **VELERO-TEST.md 既存簡體字**：第 152「数据」、175「路径」「关闭」等簡體字形為歷史內容；本包任務僅限 CRD 計數更正，未一併校正，可留待文件治理包。
5. **INDEX.md 掃描計數註未重算**：檔頭「docs/ 內 WORKPKG 共 144 份」為 FE 包掃描快照；本包補收 19 份後實際份數已變，註記明言「其後新派工作包請由下一整合包回收」，故未重算總數，留待下一整合包。

*本檔由工作包 GT 產生（2026-12-16）。*