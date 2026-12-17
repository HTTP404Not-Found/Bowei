# 工作包 MA：1.27 TTL 雙層守（client-side 上限驗証）

- **日期**：2026-12-16
- **範圍**：`hwyuan-operators/node-broker/` ＋本文件
- **來源**：`docs/WORKPKG-KU.md` 未解決事項 4——rke2 server **不**強制 900s 上限
  （`--ttl` 接受任意時長、default 24h；KU 4B 實測证实），900s 上限必須由
  node-broker client-side 政策強制，且「部署時 IAM policy／程序應再加一道」。
- **驗收**：`python3 -m pytest tests/` 全過；本文件交付。

## 問題定義

| 層 | 誰守 900s 上限 | 狀態（本包前） |
|---|---|---|
| rke2 server | ❌ 不守（`--ttl` 任意時長、default 24h） | KU 4B 實測证实，無法依賴 |
| node-broker `TokenService.create()` | 部分（只挡 `>900`，不挡 0／負數／非整數） | 既有測試 1 條 |
| node-broker `TokenService.deliver()` | ❌ 只挡「过期」與「已撤銷」，不验 token TTL 中繼資料 | 缺口 |
| 政策／部署層 | ❌ 無 | 缺口 |

## 交付內容（雙層守＋政策層）

### 第一層：建立驗証（`node_broker/token.py`）

- 新增 `validate_ttl_seconds(ttl_seconds)`：必須為整數（拒 bool／float／字串）、
  必須 >0、不得超過 `TOKEN_TTL_SECONDS`（900）；違反拋新例外
  `TokenTTLExceededError`。
- `TokenService.create()` 改用此函式（取代原本只挡 `>900` 的簡易檢查），
  拒绝時不留命令軌跡（`create_commands` 不寫入）。
- `node_broker/errors.py` 新增 `TokenTTLExceededError(NodeBrokerError, ValueError)`：
  同时继承 `ValueError`，相容既有以 `pytest.raises(ValueError)` 攔截的呼叫端
  （`test_token_ttl_over_15m_rejected` 不改仍過）。

### 第二層：交付驗証（`node_broker/token.py`）

- `TokenService.deliver()` 在「已撤銷」「过期」檢查之間加入
  `validate_ttl_seconds(tok.ttl_seconds)`：即使 token 物件是绕过 `create()`
  注入的（外部來源、反序列化、測試樁、server 端被改成 24h 後回撈），
  TTL 超過上限仍 **fail-closed** 拒绝交付，且不送出任何 SSM 命令。

### 政策層（部署層模拟）

- `node_broker/policy.py` 新增 `IamPolicy.assert_token_ttl(ttl_seconds)`：
  以同一 `validate_ttl_seconds` 邏輯於政策層重复验証，模拟「部署時 IAM
  policy／程序再加一道」（真實環境應以 admission policy／程序檢查强制同一上限）。
- `node_broker/broker.py` `deliver_token()` 在建 token 前先用
  `self.policy.assert_token_ttl(TOKEN_TTL_SECONDS)`（政策層先守，再進
  TokenService 第一層，交付時第二層——三關卡同一上限）。
- `node_broker/__init__.py` 匯出 `validate_ttl_seconds`。

## 測試（`tests/test_ttl_guard.py`，新增 15 條）

| 組 | 覆盖 |
|---|---|
| `validate_ttl_seconds` | 边界值（1／900 允許）、over-cap（901／86400＝rke2 default 24h）、0／負數、非整數（float／str／bool／None／list）、`ValueError` 相容 |
| 第一層 `create()` | over-cap 拒绝且無命令軌跡、900 與預設值成功、0 拒绝 |
| 第二層 `deliver()` | 注入 over-cap token 拒绝且**無 SSM 命令送出**、注入 0-TTL token 拒绝、上限內但过期仍拒（既有行為不回退）、正常 token 交付成功 |
| 政策層 | `assert_token_ttl` 边界、`deliver_token` 正常路徑、政策層被 tamper 成 over-cap 時在建立 token 前即拒（節點維持 `running`、無命令軌跡） |

## 測試證據（2026-12-16，本機）

```
$ python3 -m pytest tests/ -q
........................................................................ [100%]
72 passed in 0.27s
```

原 57 條全數通過（無回退）＋新 15 條。

## 本輪改動檔案

- 修改：`node_broker/errors.py`（`TokenTTLExceededError`）
- 修改：`node_broker/token.py`（`validate_ttl_seconds`、create／deliver 双層守）
- 修改：`node_broker/policy.py`（`IamPolicy.assert_token_ttl`）
- 修改：`node_broker/broker.py`（`deliver_token` 政策層验証）
- 修改：`node_broker/__init__.py`（匯出）
- 新增：`tests/test_ttl_guard.py`
- 新增：`docs/WORKPKG-MA.md`（本檔）

## 限制遵守

- 未刪除／搬移任何檔案；只新增與修改上述檔案。
- 未寫入任何金鑰：測試用 token 全為 mock 字串（`kubernetes-the-safe-word.N` 格式、
  `tok-forged` 樁），不落盤、不入日誌。
- 未改 STATUS-MATRIX.md（屬維護者職責，沿 KU 例）。
- 同一步驟失敗未達 3 次（本包一次通過）。

## 未解決事項（供後續工作包）

1. **真實部署層 enforcement**：本包的政策層为程式碼模擬；真實環境需在部署時
   加一道（admission policy／CI 檢查／程序文件），确认 `rke2 token create`
   呼叫端一律带 `--ttl ≤15m`。屬部署層，超出 node-broker 單元測試範圍。
2. **KU 未解決事項 1（`BotoSSMClient` 預設路徑 TypeError）**：仍未修（屬另一包）。
3. **端到端真實交付**：仍需正式環境租戶節點（KU 未解決事項 2）。