# WORKPKG-LV：Kyverno 文件對齊 v1.20（KYVERNO-CLI-TESTS、README、STATUS）

> 日期：2026-12-16（Asia/Taipei）。範圍：`hwyuan-gitops/KYVERNO-CLI-TESTS.md`、`hwyuan-gitops/README.md`、
> `hwyuan-gitops/STATUS.md` 之修訂＋本檔（新檔）。**未修改任何集群物件、未修改 CI workflow、
> 未刪除或搬移任何檔案、未寫入金鑰**；同一步驟失敗未超過 3 次。
> 上游：`docs/WORKPKG-HE.md`（4 legacy 遷 CEL＋24 斷言）、`docs/WORKPKG-JV.md`（§2.3 CLI 版本矩陣、
> §四-4 CI 升級包移交）、`hwyuan-gitops/docs/WORKPKG-JP.md`（61/61 雙版本重跑）。
> 任務來源：大包「Kyverno 文件對齊 v1.20」——KYVERNO-CLI-TESTS.md、README、STATUS 仍寫
> v1.19.2／舊測試數（20/20、26/26），需更新到 v1.20、最新斷言數、legacy 排除口徑。

## 1. 結論

- **三份文件已對齊 v1.20 現行口徑**：
  - `KYVERNO-CLI-TESTS.md`：新增「v1.20 對齊（WORKPKG-LV）」節——現行矩陣為 **CLI v1.20.0 跑 7 目錄、45 斷言全過**；legacy 4 目錄標註「v1.20 無法載入、自 v1.20 排除」；檔案清單更新為 11 目錄 52 檔；未解決事項新增第 6 點（CI／外圍文件同步移交 WORKPKG-LO）。v1.19.2 時期各節全數保留為歷史紀錄（不刪檔、不抹歷史）。
  - `README.md`：測試方式第 3 點由「CLI 固定 v1.19.2」改為「現行口徑 v1.20.0＋legacy 排除」；元件清單 `policies/kyverno/` 列改為 4 legacy＋6 CEL＋11 測試目錄。
  - `STATUS.md`：1.17／1.18 之 CLI 測試敘述改為「legacy（v1.19.2 歷史）＋CEL 遷移版（v1.20.0 現行）」雙軌記載；檔案清單、相關狀態文件（20/20→45/45）、未解決事項 #2／#5 同步更新。
- **最新斷言數（本包 v1.20.0 實跑驗證，非轉抄）**：7 目錄 **45 passed / 0 failed**
  （dedicated-mutate-cel 3＋shared-pool-mutate-cel 4＋dedicated-validate-cel 5＋shared-pool-validate-cel 12＋tenant-images 9＋tenant-images-configured 5＋windows-validate 7）。
  任務書假設之「37」與實測不符——**以本包實跑之 45 為準**（37 疑為過時估算；HE 時期僅 4 目錄 24 斷言，JP 時期雙版本合計 61）。
- **legacy 排除口徑已寫入文件**：legacy 4 測試目錄（dedicated-mutate／dedicated-validate／shared-pool-mutate／shared-pool-validate）在 v1.20.0 下全數報 `Kyverno v1.20 removed execution of legacy kyverno.io policy types`，無法載入；其 v1.19.2 歷史結果（2＋3＋3＋8＝16 斷言）保留於文件各歷史節。
- **未做（範圍外，移交）**：`.github/workflows/validate.yml`（仍釘 v1.19.2）、`docs/CI.md`、`docs/INSTALL.md` 之版本同步屬 CI 升級工作包 **WORKPKG-LO**（JV §四-4）；本包僅在文件中標註此移交關係，不改 workflow。

## 2. 逐項變更

| 檔案 | 變更 |
|---|---|
| `hwyuan-gitops/KYVERNO-CLI-TESTS.md` | 頁首：新增 WORKPKG-LV 更新行；CLI 條目拆為「現行口徑 v1.20.0」＋「歷史紀錄 v1.19.2」；「為何不用 v1.20.0」改寫為「為何歷史紀錄用 v1.19.2＋現況已變」。快速結論：頂置 v1.20 45/45 新結論，舊結論（20/20、26）標註為歷史。新增「v1.20 對齊」節（矩陣表、legacy 排除、雙版本 61/61 說明、重現指令、配套驗證）。§1 標題加「歷史紀錄：v1.19.2」。檔案清單：更新為 11 目錄 52 檔（舊 22 檔清單保留為存查）。未解決事項：#4／#5 補記 LV 對齊與 JV 部署現況；新增 #6（CI 移交）。 |
| `hwyuan-gitops/README.md` | 元件清單 `policies/kyverno/` 列更新（legacy 4＋CEL 6＋tests 11 目錄）；測試方式 #3 由「固定 v1.19.2」改為「現行 v1.20.0＋legacy 排除＋LO 移交註記」。 |
| `hwyuan-gitops/STATUS.md` | 1.17 CLI 測試行：legacy v1.19.2（8/8、3/3、4/4）＋CEL v1.20.0（shared-pool-validate-cel 12/12、shared-pool-mutate-cel 4/4）。1.18 CLI 測試行：legacy（2/2、3/3、4/4）＋CEL（dedicated-mutate-cel 3/3、dedicated-validate-cel 5/5、tenant-images 9/9）。檔案清單 `policies/kyverno/` 註解更新。相關狀態文件：KYVERNO-CLI-TESTS.md 描述更新。未解決事項 #2／#5 補 v1.20 對齊與 LO 移交。 |
| `docs/WORKPKG-LV.md` | 本檔（新增）。 |

**用字紀律**：新增內容全為繁體中文台灣用字；本包撰寫過程之簡體誤字（現→現、外圍、該等）已全數校正；檔案內既有歷史節之簡體用字（非本包所寫）未更動，以維持歷史紀錄原貌。

## 3. 驗證證據

**環境**：kyverno CLI **v1.20.0**（`/home/ubuntu/.hermes/profiles/mian/cache/scratch/he-cli/kyverno`，commit `f666af06e9bd310c7e730f1523c0430e90371a89`）；對照系統 CLI v1.19.2（`~/.local/bin/kyverno`）。

**v1.20.0 全目錄實跑（2026-12-16，`cd hwyuan-gitops/policies/kyverno`）**：

```console
$ for d in tests/*/; do kyverno test "$d" --remove-color; done   # 11 目錄
tests/dedicated-mutate-cel      → Test Summary: 3 tests passed and 0 tests failed
tests/dedicated-validate-cel    → Test Summary: 5 tests passed and 0 tests failed
tests/shared-pool-mutate-cel    → Test Summary: 4 tests passed and 0 tests failed
tests/shared-pool-validate-cel  → Test Summary: 12 tests passed and 0 tests failed
tests/tenant-images             → Test Summary: 9 tests passed and 0 tests failed
tests/tenant-images-configured  → Test Summary: 5 tests passed and 0 tests failed
tests/windows-validate          → Test Summary: 7 tests passed and 0 tests failed
                                → 合計 45 passed / 0 failed（7 目錄）

tests/dedicated-mutate          → Error: failed to load policies (... Kyverno v1.20 removed
tests/dedicated-validate        →     execution of legacy kyverno.io policy types ...)
tests/shared-pool-mutate        → （同上，4 目錄全部無法載入——legacy 排除之依據）
tests/shared-pool-validate      → （同上）
```

**配套驗證**：

```console
$ kubectl kustomize policies/kyverno → exit 0（BUILD OK；10 資源：4 ClusterPolicy＋2 MutatingPolicy＋4 ValidatingPolicy）
$ ls tests/ → 11 目錄；find tests -type f | wc -l → 52 檔
```

**與上游文件交叉核對**：

| 來源 | 記載 | 本包實跑 | 判定 |
|---|---|---|---|
| WORKPKG-HE §3 | 4 `*-cel` 套 24 斷言（3＋4＋5＋12） | 同 | ✅ 一致 |
| WORKPKG-JP §2.3 | v1.20.0：mutate-cel 3/3、4/4；validate-cel 5/5、12/12；windows 7/7；tenant-images 9/9、5/5 | 同 | ✅ 一致 |
| WORKPKG-JV §2.3 | legacy 4 套 v1.20 無法載入；v1.19.2 2＋3＋3＋8 | 同 | ✅ 一致 |
| 任務書「37 斷言」 | — | 45 | ⚠️ 不符，以實跑 45 為準（見 §1） |

**文件內部一致性檢查**：更新後 `grep -n "v1\.19" hwyuan-gitops/{KYVERNO-CLI-TESTS,README,STATUS}.md` 只剩歷史紀錄節與移交註記（無「現行固定 v1.19.2」類敘述）；`README.md`／`STATUS.md` 之斷言數（45、12/12、4/4、3/3、5/5、9/9）與本節實跑一一對應。

## 4. 未解決事項（移交）

1. **CI 升級（WORKPKG-LO）**：`.github/workflows/validate.yml` L56／L61／L63–66 仍釘 v1.19.2 且跑全部 `tests/*/`——升 v1.20.0 時必須排除 legacy 4 目錄（或過渡期雙版本並跑：v1.19.2 job 跑 legacy＋validate-cel＋tenant-images*＋windows，v1.20.0 job 跑全部 CEL）。`docs/CI.md` L13／L28、`docs/INSTALL.md` L18／L126／L201 之 v1.19.2 釘版敘述同步更新（JV §四-4 已列同一移交）。**LO 未完成前，文件（本包已改）與 CI（未改）口徑不一致，屬已知過渡狀態。**
2. **legacy 4 政策檔＋4 測試目錄之清理**：v1.20 叢集不再執行、v1.20 CLI 無法載入其測試；依「不刪檔」限制保留（HE §4.6、JV §三）。清理屬 owner 核准後之獨立工作包。
3. **部署落地**：4 條 `*-cel`＋windows-validate 仍未 apply 到集群（JV §四-1／-2，owner 拍板 BL-062 處置後執行）；本包為純文件包，未觸及。
4. **STATUS-MATRIX（1.17／1.18 矩陣裁決）**：JV §一-4 之矩陣建議（1.18 可能降「部分」）屬矩陣審核包範圍，本包未改 `STATUS-MATRIX.md`。
5. **apiVersion 統一**：`v1alpha1`（tenant-images、windows-validate）→ `v1`，非阻塞（HE §4.4、JV §四-6）。

---

*本報告由 WORKPKG-LV 產出；所有 CLI／kustomize 指令為本地唯讀驗證（未 apply 任何集群物件）；未寫入任何金鑰；未刪除或搬移任何檔案；同一步驟失敗未超過 3 次。*