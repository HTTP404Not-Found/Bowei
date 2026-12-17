# WORKPKG-CM — 文件索引更新（INDEX／README 收錄 WORKPKG 至 CH／CM＋新目錄）

> 日期：2026-12-16｜性質：純文件索引包（不產出 repo 程式碼、不做對外動作）。
> 可寫範圍：`README.md`、`docs/INDEX.md`、本檔。未刪除或搬移任何檔案；未寫入任何金鑰。

## 範圍與步驟

1. 盤點 `docs/` 全部檔案與子目錄（`ls docs`＋子目錄點名）。
2. 更新 `docs/INDEX.md`：WORKPKG 區、根目錄計數、windows/ 區、新增 pentest/ 區。
3. 更新 `README.md`：新增「快速入口（什麼在哪）」一頁總覽；修正文件索引區的過時計數。

## 盤點結果（2026-12-16 實測）

### WORKPKG 計數

| 位置 | 份數 | 備註 |
|---|---|---|
| `docs/WORKPKG-*.md` | 71（含本檔 CM；BG／CI／CG／CH 為本包掃描期間由平行工作包新增） | A–CH 區間 |
| `hwyuan-gitops/docs/WORKPKG-*.md` | 4（F、Y、BL、BT） | 另有 `kata-runtimeclass.md` 非工作包檔 |
| 全 repo 合計 | 75 | |

A–BZ 區間**未見檔案**者：AC、AL、AT、BJ、BK、BZ（BG、CI 已於本包掃描期間由平行工作包產出，一併收錄）。
其中 BK 於 `WORKPKG-BO.md` 內提及「hwyuan-charts（BK 在跑）」，屬派工中／未產出報告；BZ 尚未派工或未產出。已在 INDEX 註記，未擅自補造內容。

### docs/ 根目錄（不含 WORKPKG）

61 份 md。INDEX 原列 60 份，漏收 `結案報告-v4-2026-12-16.md`（工作包 AS 產出、STATUS-MATRIX 第六版整合），本次補入；同時把 v3 的狀態由「最終結案報告」改為「已被 v4 取代」。

### 子目錄

| 目錄 | 份數 | INDEX 狀態 |
|---|---|---|
| `legal/` | 4 | 原有，不變 |
| `ops/` | 6（含 `pending-decisions.md` 43 項集中決策表） | 原有，不變 |
| `runbooks/` | 8 | 原有，不變 |
| `evaluations/` | 18 | 原有，不變 |
| `phase2/` | 4（2.4–2.7，工作包 V） | 原有，不變 |
| `phase3/` | 7 | 原有，不變 |
| `windows/` | 7 份 md（README＋2.13／2.14／2.15／2.16／2.20／2.21，工作包 BO）＋`userdata/windows-rke2-agent.ps1` | 原列 1 份，本次擴充 |
| `pentest/` | 2 份 py（`test_ssrf.py`、`test_node_broker_iam.py`，工作包 BP／3.2） | 本次新增區 |

## 交付內容

### `docs/INDEX.md`

- 表頭更新註記改為 CM 包版本註記（保留 AR 包歷史指標）。
- 根目錄區：60→61 份；補 `結案報告-v4-2026-12-16.md`；v3 改為「已被 v4 取代」。
- WORKPKG 區：37→71 份（docs/）＋4 份（gitops/）＝75 份；補收 AM、AN、AP、AQ、AS、AV、AW、AY、AZ、BA、BB、BC、BD、BE、BF、BG、BH、BI、BM、BN、BO、BQ、BR、BS、BU、BV、BW、BX、BY、BL、BT、CI、CG、CH、CM 共 35 條；註記缺號（AC、AL、AT、BJ、BK、BZ）。
- `windows/` 區：1→7 份 md＋1 份 userdata 腳本，逐檔列出（BO 產出）。
- 新增 `pentest/` 區（2 份，BP 產出）。

### `README.md`

- 新增「快速入口（什麼在哪）」：15 列對照表，涵蓋 STATUS-MATRIX、INDEX、結案報告 v4、WORKPKG（含 gitops 4 份）、待拍板決策、legal／ops／runbooks／evaluations／phase2／windows／pentest／phase3、實測報告、lab 部署事實。
- 文件索引區：evaluations 計數 6→18 份；「濫用举报」錯字改「濫用檢舉」。

## 驗證

- `ls docs/WORKPKG-*.md | wc -l` ＝ 66（寫入本檔前）；INDEX 收錄條目逐條對照磁盤檔名。
- INDEX 根目錄區條目數與磁盤 61 份 md 對照。
- 未修改任何 WORKPKG 報告檔、STATUS-MATRIX.md、lab/ 記錄；未刪除或搬移檔案。

## 未解決事項

1. WORKPKG-AC、AL、AT、BJ、BZ 無檔案（BK 見下）：若已派工，請各包補產報告後由下一整合包回收進 INDEX。
2. WORKPKG-BK（hwyuan-charts）BO 包提及「在跑」，截至本包掃描尚未產出 `WORKPKG-BK.md`。
3. `docs/windows/README.md` 宣稱 v0.2 覆蓋 2.13–2.21，但 `docs/windows/` 僅有 6 份任務檔（2.17／2.18 無獨立交付檔，屬 evaluations／R 包範圍）；INDEX 照實收錄，未補造。
4. README「下一步」區仍依第二輪 STATUS-MATRIX 撰寫（push／GitOps 落地等），與第六版矩陣的落差未在本包處理（超出可寫範圍）。