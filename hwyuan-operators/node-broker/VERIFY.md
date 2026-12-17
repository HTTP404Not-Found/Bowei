# node-broker VERIFY

## 環境

- Python 3.14.9、pytest 9.2.0（`/home/ubuntu/.hermes/installs/.../venv/bin/python3`）
- 無真實 AWS 呼叫：IAM／EC2／SSM／token 全部為純記憶體 mock。

## 指令與實際輸出

```
$ cd /home/ubuntu/hwyuan/hwyuan-operators/node-broker && python3 -m pytest tests/ -v
```

```
============================= test session starts ==============================
platform linux -- Python 3.14.9, pytest-9.2.0, pluggy-1.7.0 -- /home/ubuntu/.hermes/installs/5f0a1ff4045d044e/environments/40c3e0b81c544f8bad8ba8dc6160ab6c/venv/bin/python3
cachedir: .pytest_cache
rootdir: /home/ubuntu/hwyuan/hwyuan-operators/node-broker
plugins: anyio-4.15.1
collecting ... collected 22 items

tests/test_node_broker.py::test_create_node_success PASSED               [  4%]
tests/test_node_broker.py::test_operator_role_required PASSED            [  9%]
tests/test_node_broker.py::test_create_role_without_boundary_fails PASSED [ 13%]
tests/test_node_broker.py::test_create_role_with_wrong_boundary_fails PASSED [ 18%]
tests/test_node_broker.py::test_pass_other_role_fails PASSED             [ 22%]
tests/test_node_broker.py::test_run_instances_requires_tenant_launch_template PASSED [ 27%]
tests/test_node_broker.py::test_os_is_parameter PASSED                   [ 31%]
tests/test_node_broker.py::test_user_data_contains_no_token PASSED       [ 36%]
tests/test_node_broker.py::test_registration_before_launch PASSED        [ 40%]
tests/test_node_broker.py::test_token_ttl_15m PASSED                     [ 45%]
tests/test_node_broker.py::test_token_ttl_over_15m_rejected PASSED       [ 50%]
tests/test_node_broker.py::test_token_delivery_requires_running PASSED   [ 54%]
tests/test_node_broker.py::test_token_delivered_via_ssm PASSED           [ 59%]
tests/test_node_broker.py::test_ssm_send_command_requires_tenant_tag PASSED [ 63%]
tests/test_node_broker.py::test_token_deleted_when_node_appears PASSED   [ 68%]
tests/test_node_broker.py::test_expired_token_not_delivered PASSED       [ 72%]
tests/test_node_broker.py::test_node_appear_unregistered_rejected PASSED [ 77%]
tests/test_node_broker.py::test_health_failure_replaces_node PASSED      [ 81%]
tests/test_node_broker.py::test_retire_drain_terminate_cleanup PASSED    [ 86%]
tests/test_node_broker.py::test_retire_keeps_role_when_other_nodes_exist PASSED [ 90%]
tests/test_node_broker.py::test_eip_without_approval_rejected PASSED     [ 95%]
tests/test_node_broker.py::test_eip_with_approval_allocates_and_dns PASSED [100%]

============================== 22 passed in 0.08s ==============================
```

exit code：0。22 個測試全過（超過要求的 12 個）。