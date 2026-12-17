# tcp-gateway VERIFY

## 驗證方式

```bash
cd /home/ubuntu/hwyuan/hwyuan-operators/tcp-gateway
python3 -m pytest tests/ -q
```

## 實際輸出（2026-12-16）

```
...............                                                          [100%]
15 passed in 0.03s
```

- Python 3.14.9、pytest 9.2.0
- 15 個測試全過（≥ 8 個要求）
- 無任何真實網路呼叫：NLB 以 `MockNLBClient` 模擬，埠表為纯記憶體

## 測試清單

1. `test_capacity_capped_at_50_for_few_nodes` — 節點數少時容量上限 50
2. `test_capacity_floor_formula` — `min(50, floor(500/N))` 各邊界
3. `test_capacity_inverse` — 反向推算最大節點數
4. `test_port_allocation_within_nodeport_range` — 分配落在 30000–32767
5. `test_port_release_and_reuse` — 释放後 FIFO 重用
6. `test_duplicate_owner_rejected` — 同 tenant/app 重複分配拒絕
7. `test_preferred_port_fallback` — 偏好埠占用時向後找
8. `test_plan_sync_creates_listener_and_targets` — 同號 listener + 註冊所有節點
9. `test_plan_sync_scale_up_and_down` — CA 增減同步（register/deregister）
10. `test_gateway_create_route_registers_all_pool_nodes` — 端到端建路由
11. `test_gateway_sync_after_ca_scale` — 扩容/縮容後 `sync_all_workers`
12. `test_gateway_dedicated_route_only_registers_dedicated_nodes` — 专属方案隔离
13. `test_gateway_pool_full_suggests_dedicated` — 池滿提示改用專屬方案
14. `test_gateway_delete_route_releases_port` — 删路由释放埠
15. `test_dns_hostname` — `<應用>-<用戶>.tcp.hwyuan.uk`