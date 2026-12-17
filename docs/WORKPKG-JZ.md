# WORKPKG-JZ — 文件數字最終掃（接 WORKPKG-HM 未解 1–4）

執行時間：2026-12-16 17:25–17:40（台北）。執行者：文件數字最終掃大包。

**紀律声明**：未刪除或搬移任何檔案；未 git commit／push（本目錄非 git repo，`git status` 回 `fatal: not a git repository`）；本檔未寫入任何金鑰、密碼或權杖。

---

## 一、結論

HM 未解事項 1–3 全數處理完畢；未解 4（歷史 Test-Run 檔）依 HM/FJ 慣例判定為「保留不改之時點記錄」，未改寫（見 §三.4）。另發現並修正一處 HM 之後新產生之矛盾（矩陣統計表落後列計 1 列）。

### 1.1 已修（6 檔、8 处）

| # | 檔案:位置 | 修法 |
|---|---|---|
| 1 | `README.md:22` | 舊第二輪統計（3/64/97/2）改為最新統計 **22/134/7/3**（JZ 逐列重算），第二輪原值降為括注時點記錄 |
| 2 | `docs/ONBOARDING.md:23` | 同上，改為 22/134/7/3＋「第二輪時點為 3/64/97/2」註記 |
| 3 | `docs/REVIEW-2026-12-16.md:73` | QA 記錄屬第二輪時點，**保留原值不改**，加【WORKPKG-JZ 時點註記】指向矩陣「統計」節 |
| 4 | `STATUS-MATRIX.md` 統計表 | 21/135 → **22/134/7/3**，並加統計時點註記（見 §二.3：差异源於 WORKPKG-IC 16:49 升等 1.46） |
| 5 | `STATUS-MATRIX.md:359`（CO「backend 291→310」） | 加時點註記：CO 包當時數字；其後 HM 352、JZ 420 |
| 6 | `STATUS-MATRIX.md:361`（ES 回歸「backend 291、operators 534」） | 加時點註記：ES 包當時回歸數字；其後 HM backend 352／operators Python 540（＋Go 47＝587）、JZ backend 420 |
| 7 | `hwyuan-portal/backend/STATUS.md:4` | 加時點註記：基線已演進至 420（HM 352；291 為 DW 舊值） |
| 8 | `hwyuan-portal/backend/STATUS.md:121–122` | 基線改記 **420 passed**（JZ 17:33 實跑；HM 16:35 為 352）；演進鏈補「→352（HM）→420（JZ）」；原 DW 291 保留於演進鏈 |

### 1.2 數字基準（本包實測時點 2026-12-16 17:29–17:33）

- backend pytest：**420 passed, 1 warning**（`.venv/bin/python -m pytest -q`，sqlite in-memory；17:29 與 17:33 兩跑一致）
- 矩陣逐列重算（awk 按狀態欄計數）：**完成 22／部分 134／未開始 7／本機無法 3＝166**
- operators／helm unittest／Kyverno CLI 數字未重跑（沿用 HM 16:35 基準：operators Python 540＋Go 47＝587、helm 103、Kyverno CLI 未重驗）——非本包範圍

## 二、證據

1. **舊統計引用_scan**：`grep -rn "完成 3／部分 64"` 命中且僅命中 5 檔——`README.md:22`、`docs/ONBOARDING.md:23`、`docs/REVIEW-2026-12-16.md:73`（本包處理）、`docs/TIMELINE.md:26`、`docs/結案報告-2026-12-16-v2.md:246`（時點記錄，保留，見 §三.4）。
2. **矩陣列計 vs 統計表**：Python 逐列解析 166 列狀態欄 → 完成 22／部分 134／未開始 7／本機無法 3；而統計表（第九版）宣稱 21/135/7/3。差异 1 列＝**1.46**（列標「完成【WORKPKG-IC 真集群實測…】」，IC 檔 16:49 產出，晚於第九版 GW 16:24 重算）→ 統計表漏回填，本包已同步為 22/134。
3. **backend 測試數漂移軌跡**（全部實跑）：17:24 首跑 `5 failed, 405 passed`（当时 `test_workpkg_jl.py`／`test_retention.py` 正被平行包改寫，mtime 17:18–17:22）→ 17:26 二跑仍 5 failed（失败集不同）→ **17:29 三跑 `420 passed`** → 17:33 四跑 `420 passed`。17:26 之 5 個失败（test_retention 2＋test_workpkg_jl 3）由平行包（JL／retention 相關）自行收斂，非本包修复；本包未改任何測試檔。
4. **編輯競態防護**：STATUS-MATRIX.md 於 17:22:18 被平行程序改寫過（本包開始核查前）；本包所有 patch 均以唯一 old_string 定点替換，套用後逐一回讀確認，未覆寫他人段落。
5. HM 未解 1–3 之原文位置核對：`docs/WORKPKG-HM.md` §三.1（三处旧引用）、§三.2（:359/:361 历史敘事）、§三.3（backend STATUS:121 之 291 基線）——全数对应本包 §一.1 之 #1–#3、#5–#6、#7–#8。

## 三、未解決事項（移交）

1. **矩陣第十版重算**：本包已把統計表改為 22/134/7/3 並加註記，但矩陣「第九版」敘事段（:363 附近「統計（第九版…GW 重算）」）仍記 21/135——屬歷史版本敘事，本包未改；下一輪矩陣整合包（矩陣 owner）應產出第十版並宣告 22/134/7/3。
2. **backend 測試數為滾動值**：平行工作包（JL、retention、account 等）持续新增測試，420 係 17:33 時點；任何文件引用 backend 測試數都應附時點，否则会再過期。HM 未解 5（Go 版本表述 Go 1.24 vs go1.27.1）、未解 6（Kyverno CLI 31 未重驗）、未解 7（WORKPKG-DJ 其餘矛盾列）不在本包範圍，仍待后续包处理。
3. **README/ONBOARDING 之 operators 數字**：HM 已修（587/540），本包未重跑 operators 測試驗證；若后续包改動 operators，需同步 HM §一.1 之基準。
4. **HM 未解 4（歷史 Test-Run 檔）判定**：`docs/TIMELINE.md:26`、`docs/結案報告-2026-12-16-v2.md:246`、`docs/TEST-RUN-final.md:55`、`TEST-RUN-final2.md:60` 之 3/64/97/2 均為各檔案自身時點之記錄，沿 FJ 慣例**保留不改、不加註**（避免污染歷史 QA 記錄）；如下一輪矩陣整合包认为需统一加時點註記，再行处理。