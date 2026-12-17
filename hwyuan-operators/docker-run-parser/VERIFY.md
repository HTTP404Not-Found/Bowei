# docker-run-parser VERIFY（任務 1.37a）

- 執行環境：Linux、Python 3.14.9、pytest 9.2.0
- 指令：`cd /home/ubuntu/hwyuan/hwyuan-operators/docker-run-parser && python3 -m pytest test_parser.py -v`
- 日期：2026-12-16
- 結果：**30 passed**

## 實際輸出

```
$ python3 -m pytest test_parser.py -v
============================= test session starts ==============================
platform linux -- Python 3.14.9, pytest-9.2.0, pluggy-1.7.0 -- /home/ubuntu/.hermes/installs/5f0a1ff4045d044e/environments/40c3e0b81c544f8bad8ba8dc6160ab6c/venv/bin/python3
cachedir: .pytest_cache
rootdir: /home/ubuntu/hwyuan/hwyuan-operators/docker-run-parser
plugins: anyio-4.15.1
collecting ... collected 30 items

test_parser.py::test_minimal_image_only PASSED                           [  3%]
test_parser.py::test_image_with_cmd PASSED                               [  6%]
test_parser.py::test_prefix_optional PASSED                              [ 10%]
test_parser.py::test_publish_ports PASSED                                [ 13%]
test_parser.py::test_env_both_forms PASSED                               [ 16%]
test_parser.py::test_env_inline_equals PASSED                            [ 20%]
test_parser.py::test_volume_bind_and_named PASSED                        [ 23%]
test_parser.py::test_docker_socket_not_host_level PASSED                 [ 26%]
test_parser.py::test_cap_add_and_drop PASSED                             [ 30%]
test_parser.py::test_sysctl_and_ulimit_and_addhost PASSED                [ 33%]
test_parser.py::test_shm_tmpfs_readonly_init_hostname PASSED             [ 36%]
test_parser.py::test_workdir_user_restart_network PASSED                 [ 40%]
test_parser.py::test_network_host_marks_dedicated PASSED                 [ 43%]
test_parser.py::test_pid_and_ipc_host_mark_dedicated PASSED              [ 46%]
test_parser.py::test_entrypoint PASSED                                   [ 50%]
test_parser.py::test_gpus_marks_gpu_required PASSED                      [ 53%]
test_parser.py::test_gpus_none_not_gpu PASSED                            [ 56%]
test_parser.py::test_privileged_flag PASSED                              [ 60%]
test_parser.py::test_device_marks_dedicated PASSED                       [ 63%]
test_parser.py::test_unsupported_flag_warns PASSED                       [ 66%]
test_parser.py::test_short_merged_flags PASSED                           [ 70%]
test_parser.py::test_unknown_short_flag_warns PASSED                     [ 73%]
test_parser.py::test_double_dash_separator PASSED                        [ 76%]
test_parser.py::test_quoted_values PASSED                                [ 80%]
test_parser.py::test_missing_value_warns PASSED                          [ 83%]
test_parser.py::test_bad_volume_spec_warns PASSED                        [ 86%]
test_parser.py::test_unbalanced_quotes_warns PASSED                      [ 90%]
test_parser.py::test_memory_cpus_name PASSED                             [ 93%]
test_parser.py::test_to_dict_is_plain_dict PASSED                        [ 96%]
test_parser.py::test_integration_with_dispatch_engine PASSED             [100%]

============================== 30 passed in 0.04s ==============================
```
