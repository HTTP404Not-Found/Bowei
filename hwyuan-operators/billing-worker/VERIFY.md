# billing-worker VERIFY

## 驗證方式

```bash
cd /home/ubuntu/hwyuan/hwyuan-operators/billing-worker
python3 -m pytest tests/ -q
```

## 實際輸出（2026-12-16）

```
.............                                                            [100%]
13 passed in 0.05s
```

- Python 3.14.9、pytest 9.2.0
- 13 個測試全過（≥ 8 個要求）
- 無任何真實網路呼叫：OpenCost 以 `MockOpenCostClient` 模擬

## 測試清單

1. `test_hourly_rate_from_requests` — CPU/記憶體 requests → 小時費率 × 副本數
2. `test_hourly_rate_includes_gpu_and_scales_with_replicas` — GPU 與副本數擴展
3. `test_five_minute_estimate` — 每 5 分鐘扣款 = 小時費率 × 5/60
4. `test_dedicated_instances_billed_per_instance_hour` — 专属節點依實例小時計
5. `test_estimate_tick_debits_balance_and_records_ledger` — tick 扣款入帳
6. `test_reconcile_adds_charge_when_actual_exceeds_estimate` — 對帳補扣
7. `test_reconcile_refunds_when_actual_below_estimate` — 對帳退費
8. `test_reconcile_tick_applies_adjustment_to_balance` — worker 對帳入帳
9. `test_state_machine_low_balance_then_grace` — 低餘額 → 通知 → 寬限期
10. `test_state_machine_grace_expiry_suspends` — 寬限期滿 → 停機（hook 執行）
11. `test_state_machine_topup_resumes` — 儲值恢復 ACTIVE
12. `test_worker_suspend_hook_and_recovery` — worker 層停機 hook 與儲值恢復
13. `test_worker_full_suspension_flow` — 連續 tick 扣負 → 寬限期開始