# QA-FIXES — 2026-12-16 P1 清潔修正

依 `docs/REVIEW-2026-12-16.md` 的 P1 findings（F4、F7）及 backend STATUS 1.38 註記修正。
本文件僅記錄三類變更：殘留檔刪除、operators 測試設定補齊、backend STATUS.md 註記修正。
未碰 STATUS-MATRIX（由另一子代理處理）。

## 1. 刪除 gitops 殘留檔（F4）

- **刪除** `hwyuan-gitops/policies/kyverno/yaml`（835 bytes，mode `-rw-------`）。
- 刪除前確認：內容為 Kyverno CLI 測試過程誤存的 YAML 產物（`Namespace t-shared1` + 兩個 Pod，
  映像皆為 `REPLACE_ACCOUNT.dkr.ecr.REPLACE_REGION...` 佔位字串，**無任何真實帳號或金鑰**）。
- 確認未被引用：`policies/kyverno/kustomization.yaml` resources 僅列 5 個既有 `.yaml`；
  `policies/kyverno/tests/` 各 kyverno-test.yaml 亦只參照既有政策檔。無引用關係，安全刪除。

## 2. operators 元件補 pyproject.toml（F7）

`hwyuan-operators/` 原無任何 pyproject.toml／pytest.ini／requirements.txt，從 repo 根跑
pytest 會因 import 不到元件原始碼而爆（F7 實跑證據：`ModuleNotFoundError: No module named 'app_reconciler'`）。

**修正方式（不改任何程式碼）**：為 10 個 Python 元件目錄各新增一個 `pyproject.toml`，內容統一：

```toml
# 讓從 repo 根（hwyuan-operators/）執行 pytest 時，import 得到本元件原始碼。
# pythonpath 相對於 rootdir（本目錄），不改任何程式碼。
[tool.pytest.ini_options]
pythonpath = ["."]
```

原理：pytest 由測試路徑向上找到元件目錄的 `pyproject.toml`（含 `[tool.pytest.ini_options]`）即以其為
rootdir，`pythonpath = ["."]` 相對於 rootdir 解析，等效把元件根目錄加入 `sys.path`。

新增檔案（10 個，Go 元件 node-attestor、compose-converter 依任務指示略過）：

| 元件 | 佈局 | 新增檔 |
|---|---|---|
| image-inspector | 扁平（`inspector.py` + `test_inspector.py`） | `pyproject.toml` |
| image-importer | 套件（`image_importer/` + `tests/`） | `pyproject.toml` |
| compose-normalizer | 套件（`compose_normalizer/` + `tests/`） | `pyproject.toml` |
| tcp-gateway | 套件（`tcp_gateway/` + `tests/`） | `pyproject.toml` |
| billing-worker | 套件（`billing_worker/` + `tests/`） | `pyproject.toml` |
| node-broker | 套件（`node_broker/` + `tests/`） | `pyproject.toml` |
| dispatch-engine | 扁平（`engine.py` + `test_engine.py`） | `pyproject.toml` |
| docker-run-parser | 扁平（`parser.py` + `test_parser.py`） | `pyproject.toml` |
| abuse-worker | 套件（`abuse_worker/` + `tests/`） | `pyproject.toml` |
| app-reconciler | 套件（`app_reconciler/` + `tests/`） | `pyproject.toml` |

## 3. backend STATUS.md 1.38 註記修正

`hwyuan-portal/backend/STATUS.md` 1.38 表格：

- 旧：`| DB 與叢集不一致自動修正 | ❌ 未做（app-reconciler 是独立元件） |`
- 新：`| DB 與叢集不一致自動修正 | ✅ 由独立元件 hwyuan-operators/app-reconciler/ 實作（14 tests 通過）；本骨架僅保留路由位置 |`

## 4. 實際 pytest 結果（驗證）

指令：`cd hwyuan-operators && python3 -m pytest <dir>/tests -q`（扁平佈局元件以元件目錄為參數），
環境：`/home/ubuntu/.hermes/.../venv/bin/python3`（Python 3.14，pytest 9.2.0，PyYAML 6.0.3）。

| 元件 | 指令參數 | 結果 |
|---|---|---|
| image-inspector | `image-inspector` | ✅ 45 passed |
| image-importer | `image-importer/tests` | ✅ 29 passed |
| compose-normalizer | `compose-normalizer/tests` | ✅ 26 passed |
| tcp-gateway | `tcp-gateway/tests` | ✅ 15 passed |
| billing-worker | `billing-worker/tests` | ✅ 13 passed |
| node-broker | `node-broker/tests` | ✅ 22 passed |
| dispatch-engine | `dispatch-engine` | ✅ 30 passed |
| docker-run-parser | `docker-run-parser` | ✅ 30 passed |
| abuse-worker | `abuse-worker/tests` | ✅ 28 passed |
| app-reconciler | `app-reconciler/tests` | ✅ 14 passed |

**合計 252 passed、0 failed**；另以「各 dir 自己跑」（`cd <dir> && python3 -m pytest`）重驗，結果相同。
測試數與 `docs/REVIEW-2026-12-16.md` F3 记载一致（node-broker 22、compose-normalizer 26、
image-inspector 45、image-importer 29、tcp-gateway 15、billing-worker 13、docker-run-parser 30、
app-reconciler 14）。

### 排查備註（環境問題，非 repo 問題）

1. **abuse-worker 曾在 agent 子環境中 15 failed**：根因為該子環境的 `PYTHONPATH` 含
   `/home/ubuntu/.hermes/hermes-agent`，其 `tests/fixtures` 套件遮蔽了 abuse-worker 的
   `tests.fixtures`（`AttributeError: module 'tests.fixtures' has no attribute 'FINDING_CRYPTOMINING'`）。
   清除 PYTHONPATH 後 28 passed。repo 程式碼無問題，未做任何修改。
2. **compose-normalizer 依賴 PyYAML**（`compose_normalizer/yaml_safe.py` import yaml）：
   僅在無 PyYAML 的直譯器環境會 collection error；正式 venv（PyYAML 6.0.3）下正常。
   任務範圍不含新增 requirements.txt，故未補；如需可後續加 `dependencies = ["pyyaml"]`。

## 未做（超出本任務範圍）

- F5（gitops STATUS.md platform 目錄數 10→14）、F6（結案報告 helm-unittest 宣稱）、
  go.mod/STATUS 的 Go 版本敘述校正：屬其他子代理範圍。
- Go 元件（node-attestor、compose-converter）測試重驗：本環境無 `go` binary（F7 已註明）。
- STATUS-MATRIX：明令由另一子代理處理，未碰。