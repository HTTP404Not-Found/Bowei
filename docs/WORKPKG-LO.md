# WORKPKG-LO：CI 升級 Kyverno CLI v1.20＋legacy 目錄排除（validate.yml 雙版本）＋文件同步

> 日期：2026-12-16（Asia/Taipei）。範圍：`hwyuan-gitops/.github/workflows/validate.yml`（改寫）、
> `docs/CI.md`、`docs/INSTALL.md`、`hwyuan-gitops/KYVERNO-CLI-TESTS.md`、`hwyuan-gitops/README.md`、
> `hwyuan-gitops/STATUS.md`、`hwyuan-gitops/docs/WORKPKG-Y.md`（同步敘述）＋本檔（新檔）。
> **未刪除或搬移任何檔案、未修改任何集群物件、未寫入金鑰**；同一步驟失敗未超過 3 次。
> 上游：`docs/WORKPKG-HE.md` §4.3（CI 應升 v1.20.0、排除 legacy 測試目錄）、`docs/WORKPKG-JV.md` §四-4
> （CI 升級包定義）、`hwyuan-gitops/docs/WORKPKG-JP.md` §2.3（61/61 雙版本矩陣）、
> `hwyuan-gitops/KYVERNO-CLI-TESTS.md`「v1.20 對齊」節（WORKPKG-LV 已對齊文件口徑）。
> 任務來源：大包「CI Kyverno v1.20 升級」——CI 釘 v1.19.2，跑 `*-mutate-cel` 會 panic
> （cel-go `reflect.Set` bug，非政策問題）；需升 v1.20.0 並排除 legacy 目錄、修 workflow、同步文件。

## 1. 結論

1. **`validate.yml` 已改為「雙版本並行」4 jobs**（79 行→136 行）：
   - `yaml-lint`／`kustomize`：維持原邏輯（yq 逐檔解析、kustomize 掃描＋無 kustomization.yaml 時跳過）。
   - `kyverno`（**v1.20.0，現行口徑**）：跑 `policies/kyverno/tests/` 的 **7 個非 legacy 目錄**
     （dedicated-mutate-cel 3、dedicated-validate-cel 5、shared-pool-mutate-cel 4、
     shared-pool-validate-cel 12、tenant-images 9、tenant-images-configured 5、windows-validate 7，
     **合計 45 斷言**）；legacy 4 目錄顯式 skip 並輸出提示；另有「非 legacy 目錄數＜7 即紅」防呆。
   - `kyverno-legacy`（**v1.19.2，過渡期**）：跑 legacy 4 目錄
     （dedicated-mutate 2、dedicated-validate 3、shared-pool-mutate 3、shared-pool-validate 8，
     **合計 16 斷言**）；目錄缺失誤判會標 `::error`（legacy 清理後可順勢移除本 job）。
   - 兩組互不重疊，**45＋16＝61**，與 WORKPKG-JP §2.3「61/61」一致。
2. **legacy 排除方式為「workflow 層 skip」而非刪檔**：符合「不得刪除或搬移任何檔案」限制；
   legacy 4 政策檔與 4 測試目錄全數保留（集群清理屬 owner 拍板後之部署包，HE §4.6／JV §四-1）。
3. **本機驗證通過**：以真實 v1.20.0／v1.19.2 二進位抽出 workflow `run` 腳本模擬兩個 kyverno job，
   皆 exit 0（45＋16 全過）；YAML 語法 `yaml.safe_load` 通過。
4. **文件同步完成**：`docs/CI.md`（CI 表格＋假設 #4）、`docs/INSTALL.md`（工具表＋§5 驗證指令＋FAQ）、
   `KYVERNO-CLI-TESTS.md`（未解決事項 #6 結案）、`README.md`（CI 節）、`STATUS.md`（未解決事項 5）、
   `hwyuan-gitops/docs/WORKPKG-Y.md`（未解決事項 3：validate.yml 現為 4 jobs）。
5. **未 commit／未 push**：工作區經探查**不是 git repo**（根目錄與 `hwyuan-gitops/` 皆無 `.git`），
   所有變更以純檔案寫入交付（與 `docs/CI.md`「純檔案寫入、未提交未推送」之 repo 慣例一致）。

## 2. 逐項變更

### 2.1 `hwyuan-gitops/.github/workflows/validate.yml`（79→136 行，主變更）

| 節 | 變更 |
|---|---|
| 檔頭註解 | 改為「雙版本：v1.20.0 現行＋v1.19.2 legacy 過渡，WORKPKG-LO」 |
| `yaml-lint` | 保留：`find -print0`＋`yq eval '.'` 逐檔，失敗標 `::error file=...` |
| `kustomize` | 保留：掃描所有 `kustomization.yaml` 目錄跑 `kubectl kustomize`，無則跳過 |
| `kyverno`（新口徑） | 下載 v1.20.0 CLI（URL 已實測 HTTP 200）；`working-directory: policies/kyverno`；`LEGACY_DIRS` 清單 skip＋提示；`ran≥7` 防呆；`status` 聚合（不遇錯即退，保留完整失敗清單） |
| `kyverno-legacy`（新增） | 下載 v1.19.2 CLI；顯式跑 legacy 4 目錄；目錄不存在標 `::error` 並提示「若 legacy 政策已清理，請一併移除 kyverno-legacy job」 |

關鍵註解（寫入 workflow 內）：v1.19.2 跑 MutatingPolicy 會 panic（cel-go bug，HE §3／JP §2.3）；
v1.20.0 無法載入 legacy `kyverno.io/v1`（報 `failed to process kyverno.io/v1, Kind=ClusterPolicy`）。

### 2.2 文件同步（釘 v1.19.2 舊敘述→雙版本口徑）

- `docs/CI.md`：hwyuan-gitops 表格列改為四步描述（yq／kustomize／kyverno v1.20.0 跑 7 目錄／
  kyverno-legacy v1.19.2 跑 legacy 4 目錄）；假設 #4 改為雙版本理由＋「owner 清理 legacy 後可移除
  kyverno-legacy job」；kustomize 敘述修正為「對所有含 kustomization.yaml 的目錄自動執行」
  （舊敘述「無 kustomization.yaml 會自動跳過」已過時，`policies/kyverno/kustomization.yaml` 存在）。
- `docs/INSTALL.md`：工具表 Kyverno CLI 列改為「v1.20.0（現行）＋v1.19.2（僅 legacy，過渡期）」；
  §5 驗證指令改為雙版本兩個迴圈（7 目錄 45＋4 目錄 16＝61 預期）；FAQ「CLI 版本」條改為
  「v1.20 無法載入 legacy；v1.19.2 跑 MutatingPolicy 會 panic；現行雙版本並行」。
- `hwyuan-gitops/KYVERNO-CLI-TESTS.md`：未解決事項 #6（LV 移交「CI 與外圍文件同步」）→ 結案，
  指向本檔。
- `hwyuan-gitops/README.md`：CI 節第 3 點「版本升級與 legacy 排除屬 WORKPKG-LO（仍釘 v1.19.2）」
  → 「已完成（WORKPKG-LO，2026-12-16）：雙版本並行，合計 61/61」。
- `hwyuan-gitops/STATUS.md`：未解決事項 5 補「CI workflow 升級已完成（WORKPKG-LO）」＋docs 已同步。
- `hwyuan-gitops/docs/WORKPKG-Y.md`：未解決事項 3「validate.yml 只有三個 job」→「現有 yq／kustomize／
  kyverno／kyverno-legacy 四個 job」；「逐 minor 上升、不得降版」DoD 仍未實作（維持原判）。

## 3. 驗證證據

### 3.1 二進位與下載源

| 項目 | 值 |
|---|---|
| v1.20.0 本機 | `/home/ubuntu/.hermes/profiles/mian/cache/scratch/he-cli/kyverno`（commit `f666af06e9bd310c7e730f1523c0430e90371a89`） |
| v1.20.0 tarball | 同目錄 `kyverno-cli.tar.gz`（46,829,650 bytes，sha256 `5365e02055b6934e421826881039b73006a414b738c32366585f2966717a1284`） |
| v1.19.2 本機 | `~/.local/bin/kyverno`（commit `e63308f1e16c05cd009ac4864be6ec25c66b49be`） |
| v1.20.0 release URL | `https://github.com/kyverno/kyverno/releases/download/v1.20.0/kyverno-cli_v1.20.0_linux_x86_64.tar.gz` → **HTTP 200 OK**（2026-12-16 實測） |

### 3.2 雙版本測試矩陣（本機實測，與 JP §2.3 一致）

| CLI | 目錄 | 結果 |
|---|---|---|
| v1.20.0 | dedicated-mutate-cel | ✅ 3 passed |
| v1.20.0 | dedicated-validate-cel | ✅ 5 passed |
| v1.20.0 | shared-pool-mutate-cel | ✅ 4 passed |
| v1.20.0 | shared-pool-validate-cel | ✅ 12 passed |
| v1.20.0 | tenant-images | ✅ 9 passed |
| v1.20.0 | tenant-images-configured | ✅ 5 passed |
| v1.20.0 | windows-validate | ✅ 7 passed |
| v1.19.2 | dedicated-mutate | ✅ 2 passed |
| v1.19.2 | dedicated-validate | ✅ 3 passed |
| v1.19.2 | shared-pool-mutate | ✅ 3 passed |
| v1.19.2 | shared-pool-validate | ✅ 8 passed |
| v1.20.0 | legacy 4 目錄 | ❌ 全數 exit 1：`failed to process kyverno.io/v1, Kind=ClusterPolicy`（故須排除／由 v1.19.2 承接） |

合計：v1.20.0 組 **45**＋v1.19.2 組 **16**＝**61/61**。

### 3.3 CI 模擬（2026-12-16）

- `yaml.safe_load('validate.yml')` 通過；`jobs` 解析為 `['yaml-lint','kustomize','kyverno','kyverno-legacy']`；
  repo 內 9 支 workflow yml 全部 parse OK。
- 以 symlink stub（`lo-sim/bin/kyverno`→真實二進位）＋抽出之 `run` 腳本（`sim_v120.sh`／`sim_v119.sh`）
  本機重現兩個 kyverno job：**sim_v120 exit=0**（7 目錄 45 tests 全過、4 legacy 各印 skip 提示、
  末行「共執行 7 個非 legacy 測試目錄」）、**sim_v119 exit=0**（4 legacy 目錄 16 tests 全過）。
  **SIM RESULT: PASS**。
- 注意：GitHub Actions 無法在本機觸發，實際 runner 上的首跑需推送後觀察（見未解決事項 1）。

## 4. 未解決事項（移交）

1. **未 commit／未 push、Actions 未實跑**：工作區探查（`find -maxdepth 3 -name .git`）顯示**非 git repo**，
   無 commit／push 可做；`docs/CI.md` 亦記載所有 workflow 從未在 GitHub 上實跑。repo 恢復 git 或於
   GitHub 端落地後，需觀察首跑確認 4 jobs（特別兩個下載步驟的 URL 與 `sudo install` 權限）。
   （先前交接摘要曾記「hwyuan-gitops 是 git repo、HEAD 232341504」，與當前探查不符，以當前事實為準。）
2. **`kyverno-legacy` job 為過渡措施**：owner 清理 legacy 4 政策後（HE §4.6、JV §四-1），應一併移除
   `kyverno-legacy` job、`kyverno` job 的 `LEGACY_DIRS` skip 清單，並把防呆閾值從 7 調整為實際目錄數。
3. **v1.19.2 `linux_x86_64` release URL 未在本輪複驗 HTTP 狀態碼**（先前檢查輸出被截斷；KCT 記載
   v1.19.2 arm64 下載成功，release 存在性無虞）。若 CI 404，需核對該 URL。
4. **`docs/WORKPKG-MB.md` L80 仍寫「validate.yml 仍釘 v1.19.2，無法跑 CEL 套」**：MB 為歷史報告、
   不在 HE §4.3 同步清單內，本包未改（避免覆蓋其他工作包記錄）；後續報告引用時請以本檔為準。
5. **JV 引用的「GF §3.6」章節未在 `docs/WORKPKG-GF.md` 定位到**（`grep "3.6"` 無輸出），GF 原文未動。
6. **v1.19.2 是否可跑 `*-validate-cel` 目錄未實測**：新設計不依賴此（validate-cel 已由 v1.20 job 覆蓋）；
   JP 表格記 v1.19.2 跑 validate-cel 為 5/5、12/12，與 HE「v1.19.2 跑 MutatingPolicy panic」並存，
   僅 MutatingPolicy 受限之說法未獨立複驗。
7. **WORKPKG-Y 2.2 DoD「CI 只能逐 minor 上升、不得降版」仍未實作**（已在 WORKPKG-Y.md 未解決事項 3 標注）。
8. **windows-validate 斷言數以本輪實測 7 為準**（KCT 舊節曾記 6／合計 26，LV 已對齊 45 口徑）。
