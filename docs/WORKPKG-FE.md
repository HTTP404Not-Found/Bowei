# WORKPKG-FE — 文件索引再更新（收錄至 FD 之 WORKPKG＋新檔）

> 日期：2026-12-16（15:42–15:45 CST）｜執行者：subagent（工作包 FE）
> 範圍：只寫 `docs/INDEX.md` 與本檔。未刪除或搬移任何檔案；未寫入任何金鑰。
> 目標：承接工作包 CM 之索引更新，補收 CM 之後（至 FD，含掃描時點已產出之平行工作包）之 WORKPKG 文件，以及新檔（DELIVERABLES／OWNER-ACTIONS／BACKLOG／FINAL-URLS 等）。

## 結論

1. **`docs/INDEX.md` 已更新（15:45 掃描快照）**：
   - **WORKPKG 區**：補收 72 列（BJ／BK／BP／BZ＋CA–CD／CE–CF／CJ–CN／CP–CZ／DA–DQ／DV–DZ／EA–EJ／EK–EN／EO／ES／EU／EV／EX／EY／FA／FC／FD／FE／FG／GAPS），每列含標題摘要與狀態；CM 列保留為前次更新錨點。
   - **新檔收錄**：`DELIVERABLES.md`（EX）、`OWNER-ACTIONS.md`（FD）、`BACKLOG.md`（EY）、`FINAL-URLS.md`（DH／EC）、`api-reference.md`（DI）、`pricing.md`（CV）、`cognito-google-federation.md`（CW）、`TEST-RUN-final.md`（DC）、`TEST-RUN-final2.md`（ES）、`結案報告-v5-2026-12-16.md`（DF，v4 改標「已被 v5 取代」）。
   - **計數更新**：docs/ WORKPKG 共 144 份（含本檔 FE）＋`../hwyuan-gitops/docs/` 5 份（新增 DL）＝全 repo 149 份；根目錄非 WORKPKG 檔案數同步更新。
   - **注記改寫**：FE 包掃描註記取代 CM 包註記，並指向 `WORKPKG-GAPS.md`（FC 產出）作為編號缺口清單；明言掃描後仍有平行產出（EG／EH／EO／ES／EU／EY／FG 等），由下一整合包回收。
2. **驗收達成**：INDEX 已包含最新 WORKPKG 至 FD（且多收 FD 之後已產出者）；`WORKPKG-FE.md`（本檔）已建立。
3. **任務背景提及之 `BACKLOG.md`、`RESOURCE-INVENTORY.md`**：`BACKLOG.md` 已存在（15:42 由工作包 EY 產出）並收錄；`RESOURCE-INVENTORY.md` 於掃描時點（15:45）**尚不存在**（全 repo 查無），未虛構收錄，留待其產出後由下一整合包補收。

## 證據

| 項目 | 證據 |
|---|---|
| 收錄範圍 | 以 Python 比對 `docs/` 實際檔案清單 vs INDEX 內文：更新前 69 份 WORKPKG＋9 份新檔未收錄，更新後全部收錄（含 FE 本檔） |
| 計數 | `ls docs/WORKPKG-*.md \| wc -l`＝144（15:47 快照，含 FE／GAPS／EZ／FH；掃描期間持續有平行產出）；gitops docs/ 5 份（F／Y／BL／BT／DL） |
| FD 已收錄 | INDEX WORKPKG 區末段含 `WORKPKG-FD.md`（使用者待拍板清單／OWNER-ACTIONS.md）列 |
| 新檔來源可追溯 | DELIVERABLES←WORKPKG-EX、OWNER-ACTIONS←WORKPKG-FD、BACKLOG←WORKPKG-EY、FINAL-URLS←WORKPKG-DH／EC、api-reference←WORKPKG-DI、pricing←WORKPKG-CV、cognito-google-federation←WORKPKG-CW、TEST-RUN-final←WORKPKG-DC、TEST-RUN-final2←WORKPKG-ES、結案報告-v5←WORKPKG-DF（各檔開頭工作包標記核對） |
| 寫入驗證 | 更新後 INDEX.md 22,035→31,475 bytes；12 個關鍵檔名探測全數命中 |

## 未解決事項

1. **掃描競態**：多工作包並行產出中（本包執行期間新增 EK／ES／EU／EY／EO／FG／BACKLOG 等），INDEX 計數為 15:45 快照；其後新檔（含可能之 `RESOURCE-INVENTORY.md`）由下一整合包回收。
2. **WORKPKG 區狀態欄多为「詳見該檔」**：本包只做導航收錄，未逐一核實各包交付狀態；狀態核實屬 STATUS-MATRIX／結案報告職責。
3. **`../hwyuan-gitops/docs/` 之 WORKPKG-DL.md** 已計入總數，但該區索引點仍列於「相關但不在 docs/」段，未逐份展開（維持 CM 包既有做法）。