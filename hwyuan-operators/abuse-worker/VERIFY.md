# abuse-worker VERIFY

## 驗證方式

```bash
cd /home/ubuntu/hwyuan/hwyuan-operators/abuse-worker
python3 -m pytest tests/ -q
```

## 實際輸出（2026-12-16）

```
............................                                             [100%]
28 passed in 0.04s
```

- Python 3.14.9、pytest 9.2.0
- 28 個測試全過（≥ 12 個要求）
- 無任何真實網路／AWS 呼叫：所有外部副作用（通知、封堵、停用）以注入 hook 模擬

## 測試清單

1. `test_parse_finding_extracts_tenant_and_app` — tags 定位 tenant/app
2. `test_parse_sns_envelope_from_string` — SNS→EventBridge→finding 解析
3. `test_classify_cryptomining_high_severity_disables_app` — 高嚴重度挖掘 → 停用 app
4. `test_classify_load_test_finding_is_ignored` — 「壓測」fixture → IGNORE
5. `test_classify_phone_test_finding_is_ignored` — 「電話」fixture → IGNORE
6. `test_classify_medium_severity_blocks` — 中嚴重度掃描 → BLOCK
7. `test_classify_low_severity_notifies` — 低嚴重度 → NOTIFY
8. `test_classify_pentest_notifies` — PenTest → NOTIFY
9. `test_classify_untagged_finding_notifies_for_manual_triage` — 無標記 → 人工分流
10. `test_classify_repeat_violation_disables_tenant` — 累犯 → DISABLE_TENANT
11. `test_classify_malicious_tenant_only_disables_tenant` — 僅 tenant 標記 → DISABLE_TENANT
12. `test_worker_executes_disable_app_hook` — worker 停用 hook＋违规累計
13. `test_worker_block_hook_and_violation_count` — worker 封堵 hook
14. `test_worker_disable_tenant_permanently_demotes_trust` — 停用 tenant → 永久降級
15. `test_worker_ignores_test_finding_without_side_effects` — 測試 finding 零副作用
16. `test_trust_new_to_standard_on_payment_verified` — 付款驗證升級
17. `test_trust_standard_to_trusted_requires_review_and_clean_days` — 審查＋天數升級
18. `test_trust_violation_demotes_trusted_to_standard` — trusted 逐級降級
19. `test_trust_cumulative_violations_drop_to_new` — 累计降為 new
20. `test_trust_permanent_demotion_blocks_reupgrade` — 永久降級封鎖回升
21. `test_trust_audit_log_records_transitions` — audit log 紀錄
22. `test_new_tenant_minimal_plan_without_ports_allowed` — new 最小方案放行
23. `test_new_tenant_rejected_for_non_minimal_plan` — 非最小方案拒绝
24. `test_new_tenant_rejected_for_tcp_udp_ports` — TCP/UDP 埠拒绝
25. `test_new_tenant_rejected_for_dedicated_node` — 專屬節點拒绝
26. `test_standard_tenant_not_restricted` — standard 不受 new 限制
27. `test_abuse_report_downgrades_trust_level` — 檢舉自動下調
28. `test_abuse_report_without_target_needs_triage` — 無目標檢舉分流
