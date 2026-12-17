# WORKPKG-GP — 文件治理：DELIVERABLES 同步第八版＋BACKLOG 結案標記＋INDEX 收新檔

> 日期：2026-12-16（Asia/Taipei）｜執行者：WORKPKG-GP sub-agent
> 上游：`docs/DELIVERABLES.md`（EX 產出、仍引第七版）、`docs/BACKLOG.md`（EY 產出）、`docs/INDEX.md`（GT 16:10 版）、`STATUS-MATRIX.md` 第八版（ET，21／135／7／3）。
> 範圍：`docs/DELIVERABLES.md`（修改）、`docs/BACKLOG.md`（修改）、`docs/INDEX.md`（修改）、本檔（新增）。**未刪除、未搬移任何檔案；未寫入任何金鑰；同一步驟失敗未達 3 次。**

## 一、工作內容

1. **DELIVERABLES.md 同步第八版矩陣**
   - 統計基準第七版（21／134／8／3）→ 第八版（21／135／7／3），引 `STATUS-MATRIX.md`【WORKPKG-ET】。
   - 未開始清單移除 0.23（FF 實測 `systemctl is-enabled rke2-server` → enabled，矩陣改列「部分」）。
   - 證據引用改「第八輪彙整」；API 文件數更新為 openapi 56 路徑／71 操作（FW）。
   - 未解決事項逐條核對最新證據：S7-1 SSRF 已修（DO）；A9 XFF 仍未修（DO 僅建議、移交 CO）；.gitignore 已補（DX）；RKE2-FINAL-DECISION §7 已修（EL）；DR 腳本 3 處預設值錯誤仍未修（CC）；新增 `import.sh` 參數缺陷（GD）。
   - 端點表保留 15:20–15:28 快照，加註第 5 節點（GA／GG）與 admin TG 修復（EO）。
2. **BACKLOG.md 結案標記**（新增 §五；主表「項目」欄加 inline 標記，快照內容不改）
   - ✅ 已結案 34 條、◐ 部分結案 11 條、BL-068 標進展註記（未結案），每條引用來源工作包與證據。
   - 結案判定原則：仅採「来源包自述已修且驗證」或「本包可核對之實測證據」；【不確定】【推定】不得升級為定論（依 §四.3）。
3. **INDEX.md 收新檔**
   - WORKPKG 區補收 19 份：CO／DY／EQ／ER／ET／GA／GB／GC／GD／GE／GF／GG／GH／GI／GK／GM／GN／GR＋本包 GP。
   - 非 WORKPKG 補收 8 份：`KATA-KVM-DECISION.md`、`RESOURCE-INVENTORY.md`、`git-strategy.md`、`evaluations/control-plane-metrics-security.md`、`owner-actions/0.5-dockerhub.md`、`owner-actions/0.6a-psl.md`、`pentest/RESULTS.md`、`phase2/2.1a-tenant-self-backup.md`（新增 owner-actions/ 區）。
   - 計數更正：WORKPKG docs/ 143→197（含 GP；收尾掃描快照，平行包仍在產出）＋gitops 5＝全 repo 202；根目錄 72→74；evaluations 18→19；phase2 4→5；pentest 2→3。
   - 狀態列同步：DELIVERABLES（第八版）、BACKLOG（§五）、RKE2-FINAL-DECISION（EL／FV）。

## 二、結案判定摘要（詳見 `docs/BACKLOG.md` §五）

| 結案包 | 結案 BL |
|---|---|
| FJ | BL-001、002、011、022、041、057 |
| FL | BL-003 |
| FK | BL-005、006、007、058 |
| FM＋GI | BL-008、009、070 |
| FN | BL-025、026 |
| FO／FT | BL-017（FO）；BL-013、014（FT，repo 層） |
| FU | BL-016 |
| FV | BL-043 |
| FW | BL-044、045 |
| FY | BL-040 |
| FZ | （BL-041 計數口徑，與 FJ 共同結案） |
| GA | BL-054 |
| GB | BL-060 |
| GC | BL-061 |
| GD | BL-066、067 |
| GE | BL-071 |
| GH | BL-072 |
| GJ | BL-073 |
| FP | BL-074 |
| EP／FS | BL-076 |
| ER／GR | BL-050 |
| GP（本包） | BL-021（矩陣第八版＋DELIVERABLES 同步） |

部分結案（◐）：BL-012（FK／FU 量測完、拍板待 owner）、BL-013／014（repo 層、未 apply）、BL-034／035（FX 設計完、未實作／未 apply）、BL-042（FV 評估完、暫不施加）、BL-052（GH 真 JWT E2E、瀏覽器層未_cover）、BL-062（GF 排查完、處置待 owner）、BL-064（GG 盤點＋建議、未刪除）、BL-065（FQ 源碼修復＋本機驗證、**映像未重建、对外 404 未解**）、BL-075（GK 策略文件、未執行 git init）。

## 三、證據

- `STATUS-MATRIX.md` 第八版統計表：完成 21／部分 135／未開始 7／本機無法 3＝166（【WORKPKG-ET】）。
- 各結案包結論節（FJ／FK／FL／FM／FN／FO／FP／FQ／FS／FT／FU／FV／FW／FY／FZ／GA／GB／GC／GD／GE／GG／GH／GI／GK／ER／GR／EO／EP／FF／DO）。
- `docs/BACKLOG.md` §五（本包新增）逐條引用來源包。
- 計數實測（walk，收尾掃描快照）：docs/ WORKPKG 197 份（含 GP）、`hwyuan-gitops/docs/` 5 份、全 repo 202 份、docs/ 根層非 WORKPKG md 74 份。平行工作包持續產出，計數以 INDEX 註記之掃描時點為準。

## 四、未解決事項（移交主 agent／下一治理包）

1. **BL-065（console `/api` 404）**：FQ 僅修源碼（`next.config.mjs` rewrites＋`API_BASE` 注入）並本機驗證；**未重建映像、未部署**，对外行為尚未改變——需部署工作包（可参照 `lab/FRONTEND-REDEPLOY.md` 類流程）後先重測再結案。
2. **BL-068**：GD 已收編 3 zone＋2 ACM 憑證並 plan 通過，但 `import.sh` 參數順序缺陷與模組 for_each 問題未修；Cloudflare 委派記錄覆蓋未確認——维持未結案，僅加進展註記。
3. **BL-020／BL-042／BL-062／BL-064／BL-012 等拍板與決策類**：依 §四.4 汇总進 `docs/OWNER-ACTIONS.md` 一次性請示（本包未改 OWNER-ACTIONS）。
4. **A9 XFF**：DO 移交 CO，CO 範圍未含 A9——仍未修，列入安全待辦。
5. **`api-reference.md`**：仍為 51 路徑／64 操作舊快照，待依 FW 之 56／71 重生（FW 未解 2）。
6. **INDEX 計數為掃描快照**：平行工作包仍在產出（掃描時已見 GM／GN／GR 新增），其後新包請由下一整合包回收（沿用 WORKPKG-GAPS.md 機制）。
7. **GG 之 24 份文件舊節點位址註記**：GG 已備妥統一註記文字但未套用（超出其範圍）；如需全面套用，另派文件包。
