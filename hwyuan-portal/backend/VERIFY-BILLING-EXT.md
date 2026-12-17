# VERIFY-BILLING-EXT（1.46 欠費停機與恢復 / 1.47 金流 mock provider）

日期：2026-12-16（Asia/Taipei）
執行環境：`hwyuan-portal/backend/.venv/bin/python -m pytest`

## 結果

```
148 passed, 1 warning in 7.30s
```

- 基線：105 passed（任務開始前）
- 現狀：**148 passed，總數上升，無 failure**（新增 18 個測試來自本任務，其餘增加來自平行子代理）

## 新增檔案

| 檔案 | 內容 |
|---|---|
| `app/services/payments.py` | `PaymentProvider` Protocol、`MockProvider`（create_checkout／verify_webhook，HMAC-SHA256 驗章，密鑰 execution-time 隨機產生不落盤）、`checkout_topup`、`process_webhook`（驗章→入帳→AuditLog，event_id 冪等） |
| `app/services/suspension.py` | `BillingState` 狀態機（ACTIVE→LOW_BALANCE→GRACE_PERIOD→SUSPENDED→儲值恢復）、停機執行（快照 replicas/subdomain 後縮 0、撤路由）、恢復還原快照、通知寫 AuditLog |
| `tests/test_payments.py` | 9 個測試：protocol 實作、結帳建立、金額驗證、驗章成功入帳、壞簽章拒絕、金額篡改拒絕、未知訂單拒絕、replay 冪等、AuditLog |
| `tests/test_suspension.py` | 9 個測試：初始狀態、LOW_BALANCE 通知、GRACE_PERIOD 進入、寬限期到期停機（縮 0＋撤路由）、未到期不停機、通知 AuditLog 順序、儲值後恢復（replicas/subdomain 還原）、正餘額不停機、無錢包 raise |

未修改任何既有檔（billing.py、catalog.py、cognito_jwt.py 均未碰）。

## 重現指令

```bash
cd hwyuan-portal/backend && .venv/bin/python -m pytest -q
```

## 備註

- 停機狀態 record 為 process-local（記憶體）；正式部署可換 Redis/DB 後端，`SuspensionService` 介面不變。
- 實際叢集下達（縮 0、撤路由的 k8s 操作）由 operators 端接手；本服務负责入口、快照與 AuditLog 記錄。
- 未寫入金鑰、未真接外部金流（全域規則遵守）。
