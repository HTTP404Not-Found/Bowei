# app-reconciler（1.38）VERIFY

## 驗證日期
2026-12-16（Asia/Taipei）

## 環境
- Python 3.14.9
- pytest 9.2.0

## 指令與結果

### 1. 單元測試（14 個，≥10 要求）
```
$ cd /home/ubuntu/hwyuan/hwyuan-operators/app-reconciler
$ python3 -m pytest tests/ -v
============================= test session starts =============================
platform linux -- Python 3.14.9, pytest-9.2.0, pluggy-1.7.0
collected 14 items

tests/test_reconciler.py::test_missing_app_detected PASSED
tests/test_reconciler.py::test_orphan_app_detected PASSED
tests/test_reconciler.py::test_drift_detected_on_image_mismatch PASSED
tests/test_reconciler.py::test_drift_detected_on_replicas_and_values PASSED
tests/test_reconciler.py::test_no_diff_when_identical PASSED
tests/test_reconciler.py::test_values_key_order_does_not_matter PASSED
tests/test_reconciler.py::test_duplicate_names_rejected PASSED
tests/test_reconciler.py::test_empty_both_sides_clean PASSED
tests/test_reconciler.py::test_actions_match_drift_categories PASSED
tests/test_reconciler.py::test_action_to_dict_shape PASSED
tests/test_reconciler.py::test_reconcile_diff_only_does_not_mutate PASSED
tests/test_reconciler.py::test_reconcile_apply_creates_updates_deletes PASSED
tests/test_reconciler.py::test_is_converged_false_when_drift_present PASSED
tests/test_reconciler.py::test_reconcile_is_idempotent_after_apply PASSED

============================== 14 passed in 0.05s =============================
```

### 2. CLI demo（diff + apply）
```
$ python3 -m app_reconciler.cli --apply
# summary: missing=1(worker), orphan=1(old-legacy), drift=1(web image 1.1.0→1.2.0)
# calls: update web → create worker → delete old-legacy
# converged=True
```

## 覆蓋面向
| 面向 | 測試 |
|---|---|
| missing/orphan/drift 偵測 | test_missing/orphan/drift_* |
| 相同狀態判 clean | test_no_diff_when_identical |
| values 鍵序無關 | test_values_key_order_does_not_matter |
| 輸入防錯（重複名稱） | test_duplicate_names_rejected |
| Action 種類與序列化 | test_actions_match_drift_categories / to_dict_shape |
| 注入 mock、apply 差異 | test_reconcile_* |
| 冪等收斂 | test_reconcile_is_idempotent_after_apply |
