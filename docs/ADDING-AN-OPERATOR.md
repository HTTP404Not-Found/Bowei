# 新增一個 hwyuan-operators 元件 — 步驟指南

本文件說明如何在 `hwyuan-operators/` 新增一個元件（component），並接入既有的測試與狀態追蹤流程。
現有元件可參考 `abuse-worker/`（套件＋tests/ 目錄的結構）與 `dispatch-engine/`（單檔＋單檔測試的精簡結構）。

## 總原則

- **純邏輯、離線驗證**：所有元件以單元測試＋mock 離線驗證，**不連真實 AWS／K8s**；外部副作用（通知、封堵、API 呼叫）一律以注入 hook 或 Mock 物件實作。
- **不改程式碼即可從 repo 根跑測試**：靠各元件 `pyproject.toml` 的 `pythonpath` 設定達成（見步驟 3）。
- **文件隨元件走**：每個元件目錄自帶 `STATUS.md`（做什麼、測試覆蓋、未做事項）與 `VERIFY.md`（實際執行指令與輸出）。
- **不寫入任何金鑰／憑證**：程式碼、fixture、文件皆不得含真实 secret。

## 步驟

### 1. 目錄命名

- 在 `hwyuan-operators/` 下建**小寫、連字號**命名的目錄，例如 `my-new-component/`。
- 名稱語意化、動詞化或角色化，與現有元件風格一致（`abuse-worker`、`dispatch-engine`、`billing-worker`、`app-reconciler`）。

### 2. 模組骨架（Python 元件）

二選一，依複雜度：

**精簡型**（單一邏輯模組，如 `dispatch-engine/`）：

```
my-new-component/
├── engine.py            # 核心邏輯（或直接叫 my_component.py）
├── test_engine.py       # 對應測試檔
├── pyproject.toml
├── STATUS.md
└── VERIFY.md
```

**套件型**（模組較多、需 fixtures，如 `abuse-worker/`）：

```
my-new-component/
├── my_component/
│   ├── __init__.py
│   └── core.py          # 判定／流程邏輯；外部副作用以 hook 注入
├── tests/
│   ├── conftest.py
│   ├── fixtures.py      # 測試資料（mock finding、mock API response 等）
│   └── test_core.py
├── pyproject.toml
├── STATUS.md
└── VERIFY.md
```

### 3. pyproject.toml（pythonpath）

在元件目錄放一個**只含 pytest 設定**的 `pyproject.toml`：

```toml
# 讓從 repo 根（hwyuan-operators/）執行 pytest 時，import 得到本元件原始碼。
# pythonpath 相對於 rootdir（本目錄），不改任何程式碼。
[tool.pytest.ini_options]
pythonpath = ["."]
```

套件型元件若要 `from my_component import ...`，把 `"."` 即可（package 目錄在 rootdir 下）；精簡型直接 `from engine import ...`。

### 4. 測試

- 測試檔放元件目錄下（精簡型 `test_engine.py`；套件型 `tests/`）。
- 用 `python3 -m pytest`（repo 慣用 Python 3.14 + pytest）。
- 從元件目錄跑：`cd my-new-component && python3 -m pytest -q`。
- 從 repo 根跑全部：`cd hwyuan-operators && make test-py`（前提：已把它加進 Makefile，見步驟 6）。
- 測試必須**全過且不依賴網路**；外部系統一律 Mock（参考 `tests/fixtures.py` 或 MockIAM/MockNLB 模式）。

### 5. STATUS.md 與 VERIFY.md

**STATUS.md**（元件內）：
- 狀態行（例如「核心邏輯完成，單元測試全數通過」）＋完成日期＋元件路徑＋測試指令。
- 表格對照任務 DoD：每項需求 → 實作方式與測試檔。
- 「未做（超出本任務範圍）」章節：明確列出範圍外事項。

**VERIFY.md**（元件內）：
- 驗證方式（可複製執行的指令 block）。
- 實際輸出貼上（測試日期、passed 數、Python/pytest 版本）。
- 強調「無任何真實網路／AWS 呼叫」。

### 6. 更新根 STATUS.md 與 Makefile

- **Makefile**：把元件目錄加進 `PY_COMPONENTS := ...` 變數（Python 元件），`make test` / `make test-py` 即自動涵蓋。
- **根 `STATUS.md`**：在「元件目錄總表」加一行（元件目錄｜對應任務｜測試數｜狀態），並更新底部合計測試數與元件數。
- 若有跨元件整合點（例如輸出餵給另一元件），在根 STATUS.md「跨元件整合點」補述。

### 7.（可選）根 VERIFY.md

若元件涉及 Go 或需在特定環境驗證，更新根 `VERIFY.md` 的執行環境說明。純 Python 元件通常只需元件內 VERIFY.md。

## 最小範例

假設新增 `quota-gate`（簡單決策元件，精簡型）：

```
hwyuan-operators/quota-gate/
├── gate.py
├── test_gate.py
├── pyproject.toml
├── STATUS.md
└── VERIFY.md
```

**gate.py**：

```python
"""quota-gate：租戶配額決策（任務 N.NN）。"""

def decide_quota(tenant_level: str, requested: dict, config: dict | None = None) -> dict:
    limits = {"new": {"cpu": 1, "mem_gb": 2}, "standard": {"cpu": 4, "mem_gb": 8}}
    limit = limits.get(tenant_level, {"cpu": 1, "mem_gb": 2})
    ok = requested.get("cpu", 0) <= limit["cpu"] and requested.get("mem_gb", 0) <= limit["mem_gb"]
    return {"allowed": ok, "reason": "" if ok else "exceeds quota for " + tenant_level}
```

**test_gate.py**：

```python
from gate import decide_quota

def test_new_tenant_within_quota():
    assert decide_quota("new", {"cpu": 1, "mem_gb": 2})["allowed"] is True

def test_new_tenant_over_quota():
    r = decide_quota("new", {"cpu": 8})
    assert r["allowed"] is False and "new" in r["reason"]
```

**pyproject.toml**：照步驟 3 原文貼上。

**接入**：
1. Makefile `PY_COMPONENTS` 加上 `quota-gate`。
2. 根 STATUS.md 總表加一行 `| quota-gate/ | N.NN（…） | 2 | ✅ 完成（Python） |`，合計 +2。
3. 元件內寫 STATUS.md（DoD 對照＋未做事項）與 VERIFY.md（實際 `python3 -m pytest -q` 輸出）。
4. 執行 `make test` 確認全綠。

## 檢查清單

- [ ] 目錄小寫連字號命名
- [ ] pyproject.toml 含 `pythonpath = ["."]`
- [ ] `cd 元件 && python3 -m pytest -q` 全過、無網路依賴
- [ ] 元件內 STATUS.md＋VERIFY.md 齊備
- [ ] Makefile `PY_COMPONENTS` 已加入
- [ ] 根 STATUS.md 總表已更新（含合計數）
- [ ] 無任何金鑰／憑證入 code 或 fixture
