# WORKPKG-ES — 全測試回歸重跑工作包紀錄（第二場）

> 日期：2026-12-16（Asia/Taipei），執行 15:34–15:41
> 位置：`/home/ubuntu/hwyuan/`
> 產出：`docs/TEST-RUN-final2.md`（完整報告）、本檔（工作包全表）
> 目的：DC 場（15:05，`docs/TEST-RUN-final.md`）之後，EK 等包改動了 chart／policy／backend，重跑全測試確認無回歸。
> 限制遵守：唯讀驗證、未改任何 code／測試、未刪除或搬移任何檔案、僅新增兩份文件、無任何步驟失敗 3 次、未寫入金鑰。

## 工作包全表（驗收用，含全部 exit code）

| 項 | 步驟 | 指令（實際執行） | exit code | 結果 | 通過數 | 失敗數 |
|----|------|------------------|-----------|------|--------|--------|
| ES-1 | pytest backend | `cd hwyuan-portal/backend && .venv/bin/python -m pytest -q` | 0（最終確認跑；首跑 rc 亦為 0 但見下方觀察 1） | ✅ | 291 | 0 |
| ES-2 | pytest operators（DC 基準 9 元件，逐一） | `pytest -q`（abuse-worker／app-reconciler／billing-worker／compose-normalizer／image-importer／node-broker／tcp-gateway／dispatch-engine／docker-run-parser） | 0（各元件） | ✅ | 50+14+51+30+**105**+38+28+52+30＝398 | 0 |
| ES-3 | pytest operators（附加 3 元件，「operators 全部」範圍） | `pytest -q`（plan-controller／tenant-backup-api／image-inspector） | 0（各元件） | ✅ | 32+47+57＝136 | 0 |
| ES-4 | go test operators | `go test -count=1 -v ./node-attestor/... ./compose-converter/...` | 0 | ✅ | 47（20+27） | 0 |
| ES-5 | helm unittest generic-app | `helm unittest hwyuan-charts/charts/generic-app` | 0 | ✅ | 50 tests（Snapshot 5/5） | 0 |
| ES-6 | helm unittest stack | `helm unittest hwyuan-charts/charts/stack` | 0 | ✅ | 26 tests | 0 |
| ES-7 | helm unittest tenant | `helm unittest hwyuan-charts/charts/tenant`（15:38 測試檔再版後重跑確認） | 0 | ✅ | **27** tests | 0 |
| ES-8 | helm lint ×3（附加） | `helm lint hwyuan-charts/charts/<c>` | 0 ×3 | ✅ | 3/3 chart，0 failed | 0 |
| ES-9 | helm template examples（附加） | `helm template <chart> -f examples/<v>.yaml` ×7 | 0 ×7 | ✅ | 7 檔（6/1/2/3/3/14/5 manifests） | 0（cycle.yaml rc=1 為預期負例，訊息含「偵測到循環依賴」） |
| ES-10 | kyverno test ×5（DC 基準目錄） | `kyverno test tests/<dir>/`（dedicated-mutate／dedicated-validate／shared-pool-mutate／shared-pool-validate／tenant-images）；tenant-images 於 15:39–15:40 policy 改動後重跑 | 0（各組） | ✅ | 2+3+3+8+4＝20 | 0 |
| ES-11 | kyverno test windows-validate（附加） | `kyverno test tests/windows-validate/` | 0 | ✅ | 6 | 0 |
| ES-12 | kyverno test tenant-images-configured（附加，執行中新目錄） | `kyverno test tests/tenant-images-configured/` | 0 | ✅ | 5 | 0 |

## 環境與版本

- PATH：`$HOME/.local/bin:/usr/local/go/bin`
- Python 3.14.9（backend .venv）、Go 1.27.1 linux/arm64、Helm v4.3.3+gcd79a89（unittest plugin 1.3.0）、Kyverno v1.19.2

## 與 DC 基準對照（摘要）

| 項目 | DC（15:05） | ES（本場） | 變化 |
|------|------------|-----------|------|
| backend | 291 | 291 | 無變化 |
| operators（9 元件） | 332 | 398 | image-importer +66（SSRF 新測試，15:18） |
| Go | 47 | 47 | 無變化 |
| helm unittest | 97 | 103 | tenant +6（EK globalnetworkpolicy 等，15:26／15:38） |
| kyverno（基準 5 目錄） | 20 | 20 | 無變化 |

## 關鍵觀察

1. **backend 首跑瞬態失敗（非回歸）**：首跑（約 15:34–15:35）`5 failed / 286 passed`，失敗全部集中在 `tests/test_builds_wpv.py`（fastapi exceptions）。同時段另一工作包正在改 backend 原始碼（`models.py` 15:36:28 重寫、`schemas.py`／`route53.py`／alembic migration 15:33 落盤），首跑落在併發編輯窗口內。其後單跑該檔 6/6、全量重跑 ×3 均 291/291（rc=0），且最後一次重跑前後核對 mtime 無變動。判定為瞬態，最終確認狀態與基準一致。
2. **執行期间仍有併發編輯**：15:39:22 `tenant-images.yaml` policy、15:40:03 其測試檔、15:40 前後新建 `tests/tenant-images-configured/`（另一工作包）。本場對最新版重跑：tenant-images 4/4、tenant-images-configured 5/5、tenant chart unittest 27/27，且重跑期間 mtime 無進一步變動。
3. **helm template 語法**：VERIFY-ALL.md §3 所寫 `helm template <values.yaml>` 語法有誤（DC 場已記錄）；本場以正確語法 `helm template <chart-dir> -f <values>` 執行，7 檔全過。未更動 VERIFY-ALL.md（超出本包範圍）。
4. **附加覆蓋**：DC 基準未含的 plan-controller／tenant-backup-api／image-inspector（Python）與 windows-validate／tenant-images-configured（kyverno）本場一併執行，全過；operators Python 總計 825 passed（含附加）。
5. **未跑**：kustomize platform 15 目錄（§5，platform/* 15:05 後有多處改動，如需驗證請另行派包）、smoke.sh（§8）、terraform、link-check（link-check 會改寫 `docs/LINK-CHECK.md`，違反本包「只寫兩份新檔」限制）。

## 結論

12 個步驟全數完成、0 失敗（無任何步驟觸及「失敗 3 次停手」規則）。**無回歸**：DC 場後 EK 等包的 chart／policy／backend 改動全部被覆蓋並通過。完整數據見 `docs/TEST-RUN-final2.md`。