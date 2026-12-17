# WORKPKG-GM — 收拾 WORKPKG-ER 未解：Makefile／run-all-tests.sh 補 2 元件、STATUS／VERIFY 補數、tenant-backup-api editable 安裝

> 產生：2026-12-16｜依據：`docs/WORKPKG-ER.md` 未解決事項 1／2／6、`hwyuan-operators/Makefile`、`hwyuan-operators/scripts/run-all-tests.sh`、`hwyuan-operators/STATUS.md`、`hwyuan-operators/VERIFY.md`、`hwyuan-operators/tenant-backup-api/pyproject.toml`、`docs/WORKPKG-FN.md`。
> 範圍聲明：只改 `hwyuan-operators/Makefile`、`hwyuan-operators/scripts/run-all-tests.sh`、`hwyuan-operators/STATUS.md`、`hwyuan-operators/VERIFY.md`、`hwyuan-operators/tenant-backup-api/pyproject.toml` 五個既有檔，並新增本檔。未刪除或搬移任何檔案；未寫入任何金鑰；`README.md` 未在範圍內故未改（見未解決事項 1）。

## 一、結論

1. **一鍵測試補齊 12 個 Python 元件**：`Makefile` 的 `PY_COMPONENTS` 與 `scripts/run-all-tests.sh` 的 `PY_COMPONENTS` 各補入 `plan-controller`、`tenant-backup-api`（10→12），腳本註解「以下 10 個目錄」改 12。實跑 `make test` 與 `scripts/run-all-tests.sh` 皆列出 12 個 Python 元件且 12/12 PASS。
2. **順手修掉 Makefile 的 Go 偵測缺陷**：原 `GO ?= $(shell command -v go >/dev/null 2>&1 || echo /usr/local/go/bin/go)` 在 `go` 已於 PATH 時輸出空字串，`make test-go` 直接印 `ERROR: go not found ()`（在本機以 `PATH=$PATH:/usr/local/go/bin make test-go` 重現）。改為 `$(shell command -v go 2>/dev/null || echo /usr/local/go/bin/go)`，兩種 PATH 情境都通過。
3. **STATUS.md 補 plan-controller 並重算合計**：元件表 13→14 列、合計 549→**587**（Python 502→**540**＋Go 47）；另補測試方式表、檔案清單、跨元件整合點，並更新基準註記與子目錄 STATUS／VERIFY 缺漏說明。
   - **數字與交付說明不同**：交付指示為「plan-controller 32 tests、合計 581」，但實測 plan-controller 為 **38**（`38 passed`）→ 合計 **587**。原因是 WORKPKG-ER 記 32 之後，WORKPKG-FN（15:52）修缺陷 A／B 時替換 2 個、新增 8 個回歸測試（32−2+8=38，見 `docs/WORKPKG-FN.md` §一-3）。本包以實測值 587 寫入，不沿用過期數字。
4. **VERIFY.md 的 Go 段改為實測 47**：由「33 個頂層測試（12＋21）、53 RUN」改為「**47 個頂層測試（node-attestor 20、compose-converter 27）、67 RUN**」，並以本次 `go test -count=1 -v ./...` 完整輸出替換原輸出區塊（舊輸出缺 6 個 compose-converter 與 8 個 node-attestor 測試，正是 33→47 的差額）。
5. **tenant-backup-api editable 安裝已修**：`pyproject.toml` 加 `[tool.setuptools] packages = ["tenant_backup_api"]`。以暫存複本驗證：修前 `pip install -e ".[dev]"` 失敗（`Multiple top-level packages discovered in a flat-layout: ['manifests', 'tenant_backup_api']`）；修後安裝成功、可從任意目錄 `import tenant_backup_api`、`pytest -q` 47 passed。

## 二、變更內容與證據

### 2.1 Makefile（`hwyuan-operators/Makefile`）

- `PY_COMPONENTS` 末行 `abuse-worker app-reconciler` → `abuse-worker app-reconciler plan-controller tenant-backup-api`（L13–15）；上方新增註解「Python 元件：以下 12 個目錄，各自含 pyproject.toml（pythonpath=["."]）」（L12）。
- `GO` 偵測（L18）修正如結論 2；`PYTEST` 偵測原樣不動。
- 重現與修正：

```
$ export PATH=$PATH:/usr/local/go/bin && make test-go        # 修正前
ERROR: go not found ()
make: *** [Makefile:52: test-go] Error 1
$ export PATH=$PATH:/usr/local/go/bin && make test-go        # 修正後
==> [go] go version go1.27.1 linux/arm64
ok  github.com/hwyuan/hwyuan-operators/compose-converter (cached)
ok  github.com/hwyuan/hwyuan-operators/node-attestor (cached)
```

### 2.2 scripts/run-all-tests.sh

- `PY_COMPONENTS` 陣列補 `plan-controller`、`tenant-backup-api`；註解 L15「以下 10 個目錄」→「以下 12 個目錄」。`bash -n scripts/run-all-tests.sh` 無語法錯誤；`PYTEST='python3 -m pytest' bash scripts/run-all-tests.sh all` → 12 個 `==> [<元件>] PASS`、結尾 `RESULT: ALL TESTS PASSED`（rc=0）。

### 2.3 STATUS.md

| 項目 | 前 | 後 |
|---|---|---|
| 元件表列數 | 13 列（無 plan-controller） | 14 列；新增 `plan-controller/`（2.22，38 tests，✅ 完成） |
| 合計 | 549（Python 502＋Go 47）、13 個元件 | **587**（Python 540＋Go 47）、14 個元件 |
| 基準註記 | WORKPKG-DY 版 | 追加 WORKPKG-GM 段：plan-controller 38（原 ER 記 32，WORKPKG-FN 後 38）、Go 47、總計 587 |
| 跨元件整合點 | 5 條 | +2 條（plan-controller ← plans.yaml；tenant-backup-api → Velero） |
| 檔案清單 | 無 plan-controller | +`plan-controller/ ← 2.22（Python，38 tests）` |
| 測試方式表 | 11 列 | +plan-controller 38、tenant-backup-api 47、Python 合計 540（12 個元件）列 |
| 子目錄文件缺漏註 | 只提 compose-converter | 補 plan-controller（無 STATUS／VERIFY）、tenant-backup-api（無 VERIFY） |

### 2.4 VERIFY.md

- 摘要改為 47 個頂層（node-attestor 20、compose-converter 27）、67 RUN；`gofmt -l .` 的註解改為如實描述（重跑僅列 `compose-converter/converter_aq_test.go`：檔尾缺換行，非格式缺陷；該檔不在本包範圍，未動）。
- 完整輸出區塊以本次重跑結果整段替換（新增可見的 14 個測試：compose-converter 的 TestLinksMapped／TestUlimitsMapped／TestOsWindowsMapped／TestOsWindowsPrivilegedBlocked／TestPidIpcHostAdjusted／TestNewFieldsBackwardCompatible；node-attestor 的 8 個 TestOrchestrator*）。

### 2.5 tenant-backup-api/pyproject.toml

```toml
[tool.setuptools]
# 明確宣告套件，避免 flat-layout 自動探索把同層的 manifests/ 也當成 top-level package
# （pip install -e ".[dev]" 會因 "Multiple top-level packages discovered" 失敗）。
packages = ["tenant_backup_api"]
```

- 無 `[build-system]`，走 pip 預設的 setuptools legacy backend，實測可安裝（未新增 build-system，維持最小變更）。
- 驗證在暫存複本（`~/.hermes/profiles/mian/cache/scratch/gm-backup/tba-after`）進行，避免在 repo 內留下 `*.egg-info`／`build/` 產物：

```
# 修前（原 pyproject）
$ venv/bin/pip install -e '.[dev]'
error: Multiple top-level packages discovered in a flat-layout: ['manifests', 'tenant_backup_api']
ERROR: Failed to build ... when getting requirements to build editable

# 修後
$ venv/bin/pip install -e '.[dev]'      → Successfully installed ... tenant-backup-api-0.1.0
$ cd /tmp && venv/bin/python -c "import tenant_backup_api; print(tenant_backup_api.__file__)"
import ok: .../tba-after/tenant_backup_api/__init__.py
$ venv/bin/python -m pytest -q          → 47 passed, 1 warning in 1.12s
```

### 2.6 實測證據（2026-12-16，Python 3.14.9／Go 1.27.1 linux/arm64）

**A. `make test`（12 個 Python 元件逐一）**

```
$ cd hwyuan-operators && export PATH=$PATH:/usr/local/go/bin
$ make test PYTEST='python3 -m pytest'
...
==> [image-inspector] PASS            ==> [image-importer] PASS
==> [compose-normalizer] PASS         ==> [tcp-gateway] PASS
==> [billing-worker] PASS             ==> [node-broker] PASS
==> [dispatch-engine] PASS            ==> [docker-run-parser] PASS
==> [abuse-worker] PASS               ==> [app-reconciler] PASS
==> [plan-controller] PASS            ==> [tenant-backup-api] PASS
RESULT: ALL TESTS PASSED              (rc=0)
```

逐元件 `N passed` 加總 = **540**；加 Go 47 = **587**，與 STATUS.md 總表一致。`scripts/run-all-tests.sh all` 同樣 12 個 PASS、`RESULT: ALL TESTS PASSED`。

**B. 本機環境注意（非 repo 缺陷）**：不給 `PYTEST` 覆寫時，`make test`／腳本會優先用 PATH 上的 `pytest`（`~/.local/bin/pytest`，其解譯器為另一套 Python 3.14.7 工具環境，未裝 fastapi），tenant-backup-api 收集測試時報 `ModuleNotFoundError: No module named 'fastapi'` 而 FAIL；改用 `PYTEST='python3 -m pytest'`（該 Python 已具 fastapi／httpx）即全過。此為本機多 Python 環境的依賴落點問題，元件清單本身正確。

**C. Go（修正後）**

```
$ gofmt -l .      → compose-converter/converter_aq_test.go（僅檔尾缺換行；未動）
$ go build ./...  → 成功（無輸出）
$ go vet ./...    → 成功（無輸出）
$ go test -count=1 -v ./... > go-test-v.txt
$ grep -c '^--- PASS' go-test-v.txt → 47   （compose-converter 27、node-attestor 20）
$ grep -c '^=== RUN'  go-test-v.txt → 67
```

**D. 元件數對齊**：`ls */pyproject.toml` = 12，與 `PY_COMPONENTS`（Makefile 3 行續行、腳本 12 行）逐一相符，無缺無多；Go 2 個元件由 `go test ./...` 涵蓋（共 14 個元件）。

## 三、未解決事項（移交）

1. **README.md 數字仍為舊值**：`hwyuan-operators/README.md` L26 寫「合計 581 個單元測試（Python 12 個元件 534、Go 2 個元件 47 個頂層測試）」；WORKPKG-FN 之後應為「合計 587 個單元測試（Python 12 個元件 540、Go 2 個元件 47 個頂層測試）」。該檔不在本包範圍（僅 Makefile／腳本／STATUS／VERIFY／pyproject），未改。
2. **子目錄文件缺口**：`plan-controller/` 無 `STATUS.md`／`VERIFY.md`；`tenant-backup-api/` 無 `VERIFY.md`（`docs/ADDING-AN-OPERATOR.md` 慣例每元件應有）。本包未新增，僅在根 STATUS.md 註明。
3. **`gofmt -l .` 非空**：`compose-converter/converter_aq_test.go` 檔尾缺換行（`gofmt -d` 只差最後一個 `\n`），非邏輯或格式缺陷；該檔由其他包新增、不在本包範圍，未動。若要 `gofmt -l .` 回到無輸出，補一個檔尾換行即可。
4. **本機 `make test` 預設 pytest 的依賴落點**：見 2.6-B；在依賴齊備的環境（或 `make test PYTEST='python3 -m pytest'`、或乾淨 venv 內安裝 fastapi／httpx）即 12/12 通過。CI（tests.yml）已自行安裝 fastapi＋httpx，不受影響。
5. **CI 仍未在 GitHub 實際跑過**：`hwyuan-operators` 非 git repo，本次僅本機實跑；push 後仍待實際 workflow run 確認（同 WORKPKG-ER 未解 4）。
6. **editable 安裝只驗到 `-e` 與 `import`／pytest**：未驗 `pip install .`（非 editable）與 wheel 內容清單；`[tool.setuptools] packages` 只含 `tenant_backup_api`（該目錄無子套件，已確認 8 個 .py 全在單層）。若未來新增子套件需同步更新此清單。
