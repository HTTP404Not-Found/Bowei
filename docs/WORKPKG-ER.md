# WORKPKG-ER — hwyuan-operators README／CI matrix 補新元件（plan-controller、tenant-backup-api）＋全元件 pytest／go 指令整理

> 產生：2026-12-16｜依據：`hwyuan-operators/README.md`、`hwyuan-operators/.github/workflows/tests.yml`、`hwyuan-operators/Makefile`、`hwyuan-operators/scripts/run-all-tests.sh`、各元件 `pyproject.toml`／`tests/`、`docs/ADDING-AN-OPERATOR.md`、`docs/CI.md`。
> 範圍聲明：只改 `hwyuan-operators/README.md` 與 `hwyuan-operators/.github/workflows/tests.yml` 兩個既有檔，新增本檔。未刪除或搬移任何檔案；未寫入任何金鑰；未動其他 workflow（isolation-test.yml／exposure-scan.yml 為其他包成果）。

## 一、結論

1. **README.md**：元件表 12→14 列，補上 `plan-controller/`（任務 2.22）與 `tenant-backup-api/`（任務 2.1a）；總數改為實測「合計 581 個單元測試（Python 534＋Go 47 個頂層測試），14 個元件全數通過」；目錄結構補列 3 個 workflow；跨元件整合點補 2 條（plan-controller ← plans.yaml 唯讀；tenant-backup-api → Velero CR）；測試方式改為裸 `pytest -v`（免 `pip install -e`）並列出外部依賴；CI 說明改為 12 元件矩陣。
2. **CI（.github/workflows/tests.yml）**：Python matrix 4→12 個元件（補齊 8 個：image-inspector、image-importer、dispatch-engine、docker-run-parser、abuse-worker、app-reconciler、plan-controller、tenant-backup-api），`fail-fast: false` 保留；job name 帶 `${{ matrix.service }}`。
   - 安裝步驟改為：`pip install pytest pyyaml`（全體）＋ tenant-backup-api 條件安裝 `fastapi>=0.110`、`httpx>=0.27`；**移除** `pip install -e ".[dev]" || pip install -e .`（tenant-backup-api flat-layout 會失敗；且各元件 `pythonpath=["."]` 直接跑 pytest 即可，不需安裝）。
   - pytest 指令由 `pytest tests/ -v` 改為 `pytest -v`：dispatch-engine、docker-run-parser、image-inspector 的測試檔在元件根（非 `tests/`），舊指令對它們必掛。
   - Go job 不變：`go vet ./...`＋`go test ./... -v` 已涵蓋全部 Go 元件（node-attestor、compose-converter；本包無新 Go 元件）。
3. **驗證**：乾淨 Python 3.12.3 venv（完全模擬 CI 步驟：pytest+pyyaml → 11 個元件；再加 fastapi+httpx → tenant-backup-api）12 元件全過、合計 **534 passed**；Go 1.27.1 `go vet ./...` 無輸出、`go test ./...` 全 ok（**47 個頂層 PASS**、67 個 RUN 含子測試）；`yaml.safe_load` 驗證 tests.yml 通過，matrix=12 且與 12 個含 `pyproject.toml` 的 Python 元件目錄逐一對齊（無缺無多）。
4. **「其他新加的」確認**：目錄比對（README 舊表 12 列 vs 14 個元件目錄）→ 未列的新元件只有 plan-controller、tenant-backup-api 這 2 個，沒有第三個；`manifests/`、`tests/`、`scripts/` 非元件目錄。

## 二、變更內容與證據

### 2.1 README.md（12→14 元件）

| 項目 | 前 | 後 |
|---|---|---|
| 元件數（開頭） | 12 個元件 | 14 個元件 |
| 元件表 | 12 列 | +2 列：`plan-controller/`（2.22）、`tenant-backup-api/`（2.1a） |
| 測試總數 | 281 個單元測試 | 581（Python 12 個元件 534、Go 2 個元件 47 個頂層測試；2026-12-16 實測） |
| 目錄結構 | 只列 tests.yml | `.github/workflows/`：tests.yml（Python pytest 矩陣＋Go job）、isolation-test.yml、exposure-scan.yml（排程） |
| 整合點 | 2 條 | +2 條（plan-controller ← plans.yaml 唯讀；tenant-backup-api → Velero CR；`manifests/tenant-backup-rbac.yaml` 未 apply） |
| 測試方式 | `pytest tests/ -v`、`pip install -e ".[dev]"` | 裸 `pytest -v`（`pythonpath=["."]`，免安裝）＋外部依賴清單＋CI 說明（12 元件矩陣） |

### 2.2 .github/workflows/tests.yml

- **matrix**：`service` 由 4 個 → 12 個：billing-worker、tcp-gateway、node-broker、compose-normalizer、image-inspector、image-importer、dispatch-engine、docker-run-parser、abuse-worker、app-reconciler、plan-controller、tenant-backup-api。
- **安裝步驟**：
  - 前：`pip install pytest`；`requirements.txt`（全 repo 無此檔）；`pip install -e ".[dev]" || pip install -e .`。
  - 後：`pip install pytest pyyaml`；僅 tenant-backup-api 時 `pip install "fastapi>=0.110" "httpx>=0.27"`；不再 `pip install -e`。
  - 理由：tenant-backup-api 的 `pip install -e ".[dev]"` 實測失敗（flat-layout：`manifests/` 與 `tenant_backup_api/` 同層，setuptools 無法自發現套件）；其餘元件 pyproject 僅有 `[tool.pytest.ini_options]`（`pip install -e .` 靠 setuptools 預設可成功，實測 billing-worker 可裝，但沒有必要——`pythonpath=["."]` 直接可跑）。
  - 依賴面（全 repo import 掃描）：`yaml` → compose-normalizer、image-importer、image-inspector、plan-controller；`fastapi`／`pydantic`／`httpx` → tenant-backup-api；其餘 7 個 Python 元件僅 stdlib＋pytest。`uvicorn` 僅在 tenant-backup-api/scripts/live_smoke.py 用到，測試不需。
- **pytest 指令**：`pytest tests/ -v` → `pytest -v`。原因：元件根測試檔——dispatch-engine（`test_engine.py`、`test_matrix.py`）、docker-run-parser（`test_parser.py`）、image-inspector（`test_inspector.py`、`test_kata_job.py`）；其餘元件測試在 `tests/`；tenant-backup-api 的 pyproject 有 `testpaths=["tests"]`，裸 pytest 自動只收 tests/。裸 pytest 兩種佈局都涵蓋（已在 12 元件逐一實測）。
- **job name**：`Python pytest` → `Python pytest (${{ matrix.service }})`。
- **Go job**：未改（`go-version-file: go.mod` → go 1.24；`go vet ./...`＋`go test ./... -v` 涵蓋兩個 Go 元件）。

### 2.3 實測證據（2026-12-16）

**A. CI 等效模擬（Python 3.12.3，乾淨 venv，照 workflow 步驟）**

```
$ /usr/bin/python3.12 -m venv ci-venv2 && ci-venv2/bin/pip install pytest pyyaml
$ cd hwyuan-operators/<component> && ci-venv2/bin/pytest -q
billing-worker 51 passed / tcp-gateway 28 / node-broker 38 / compose-normalizer 30 /
image-inspector 57 / image-importer 105 / dispatch-engine 52 / docker-run-parser 30 /
abuse-worker 50 / app-reconciler 14 / plan-controller 32
$ ci-venv2/bin/pip install "fastapi>=0.110" "httpx>=0.27"
tenant-backup-api 47 passed, 1 warning（starlette TestClient deprecation，非失敗）
TOTAL = 534 passed, FAIL = 0
```

**B. 本機 Python 3.14.9 全量**：12 個 Python 元件 `python3 -m pytest -q` 合計 534 passed（與 3.12 結果一致）。

**C. Go（go1.27.1 linux/arm64）**

```
$ go vet ./...          → 無輸出（乾淨）
$ go test ./...         → node-attestor ok、compose-converter ok
$ go test -v ./... | grep -c "^--- PASS"  → 47（node-attestor 20、compose-converter 27）
$ go test -v ./... | grep -c "^=== RUN"   → 67（含子測試）
```

**D. YAML 驗證**

```
python3 -c "import yaml; d=yaml.safe_load(open('.github/workflows/tests.yml'))"
→ YAML OK; matrix count = 12; missing from matrix: []; extra in matrix: []
```

**E. 舊版 CI 指令缺陷（修前重現）**

```
$ cd tenant-backup-api && pip install -e ".[dev]"
error: Multiple top-level packages discovered in a flat-layout: ['manifests', 'tenant_backup_api']
```
→ 舊 install 步驟對 tenant-backup-api 必 fail；舊 `pytest tests/ -v` 對元件根測試的 3 個元件必 fail。

## 三、未解決事項（移交）

1. **Makefile／scripts/run-all-tests.sh 的 PY_COMPONENTS 仍只有 10 個**（缺 plan-controller、tenant-backup-api）——不在本包範圍（僅 README／workflows／WORKPKG-ER），未改；若要 `make test`／`run-all-tests.sh` 一鍵也涵蓋全部 12 個 Python 元件，需各補 2 行（Makefile line 12–14、run-all-tests.sh line 16–27），並把註解「以下 10 個目錄」改 12。
2. **根 STATUS.md 與實測不一致**：STATUS.md（WORKPKG-DY 回填版）現為 13 個元件／**549**（Python 502＋Go 47），仍缺 plan-controller（32）與其列；本包實測為 14 元件、Python 534＋Go 47 = **581**。另 VERIFY.md Go 段寫「33 個頂層測試（12＋21）、53 RUN」，實測為 47 個頂層（20＋27）、67 RUN。兩檔均不在本包範圍，未改，建議 owner 或以另一包重算更新。
3. **文件缺口**：plan-controller 無 STATUS.md／VERIFY.md；tenant-backup-api 無 VERIFY.md（`docs/ADDING-AN-OPERATOR.md` 慣例每元件應有兩者；不在本包範圍）。
4. **CI 從未在 GitHub 實際跑過**：`hwyuan-operators` 非 git repo（`git status` → fatal: not a git repository），workflow 為純檔案狀態（與 docs/CI.md 記載一致）；本包以乾淨 3.12 venv 模擬驗證，實際 GitHub run 仍待 push 後確認。
5. **Go 版本**：CI 以 `go-version-file: go.mod`（go 1.24）安裝；本機僅以 go 1.27.1 驗證，未在 go 1.24 實跑。
6. **tenant-backup-api editable 安裝缺陷未修**（本包以 CI 繞過）：若未來要可安裝，需在 `tenant-backup-api/pyproject.toml` 加 `[tool.setuptools] packages = ["tenant_backup_api"]`（或補 build-system）；該檔不在本包範圍，未動。
