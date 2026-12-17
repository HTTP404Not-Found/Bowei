# dispatch-engine VERIFY（任務 1.37）

- 執行環境：Linux、Python 3.14.9、pytest 9.2.0
- 指令：`cd /home/ubuntu/hwyuan/hwyuan-operators/dispatch-engine && python3 -m pytest test_engine.py -v`
- 日期：2026-12-16
- 結果：**30 passed**

## 實際輸出

```
$ python3 -m pytest test_engine.py -v
============================= test session starts ==============================
platform linux -- Python 3.14.9, pytest-9.2.0, pluggy-1.7.0 -- /home/ubuntu/.hermes/installs/5f0a1ff4045d044e/environments/40c3e0b81c544f8bad8ba8dc6160ab6c/venv/bin/python3
cachedir: .pytest_cache
rootdir: /home/ubuntu/hwyuan/hwyuan-operators/dispatch-engine
plugins: anyio-4.15.1
collecting ... collected 30 items

test_engine.py::test_windows_2022_coming_soon_before_phase2 PASSED       [  3%]
test_engine.py::test_windows_2022_ok_after_phase2 PASSED                 [  6%]
test_engine.py::test_windows_other_version_rejected PASSED               [ 10%]
test_engine.py::test_windows_privileged_rejected PASSED                  [ 13%]
test_engine.py::test_windows_docker_socket_rejected PASSED               [ 16%]
test_engine.py::test_amd64_plain_goes_shared PASSED                      [ 20%]
test_engine.py::test_386_goes_shared PASSED                              [ 23%]
test_engine.py::test_arm64_only_goes_dedicated_arm64 PASSED              [ 26%]
test_engine.py::test_arm_v7_only_goes_dedicated_arm64 PASSED             [ 30%]
test_engine.py::test_mixed_amd64_arm64_prefers_x86_branch PASSED         [ 33%]
test_engine.py::test_ppc64le_rejected PASSED                             [ 36%]
test_engine.py::test_s390x_rejected PASSED                               [ 40%]
test_engine.py::test_schema1_rejected PASSED                             [ 43%]
test_engine.py::test_no_platform_entries_rejected PASSED                 [ 46%]
test_engine.py::test_string_platform_entries_parsed PASSED               [ 50%]
test_engine.py::test_gpu_goes_dedicated_gpu PASSED                       [ 53%]
test_engine.py::test_gpu_flag_from_gpus_option PASSED                    [ 56%]
test_engine.py::test_host_network_goes_dedicated_x86 PASSED              [ 60%]
test_engine.py::test_host_path_bind_mount_goes_dedicated_x86 PASSED      [ 63%]
test_engine.py::test_device_goes_dedicated_x86 PASSED                    [ 66%]
test_engine.py::test_kernel_modules_goes_dedicated_x86 PASSED            [ 70%]
test_engine.py::test_privileged_alone_stays_shared PASSED                [ 73%]
test_engine.py::test_privileged_with_docker_socket_goes_dedicated PASSED [ 76%]
test_engine.py::test_oversized_image_goes_dedicated_x86 PASSED           [ 80%]
test_engine.py::test_oversized_image_within_limit_stays_shared PASSED    [ 83%]
test_engine.py::test_oversized_image_custom_limit PASSED                 [ 86%]
test_engine.py::test_gpu_beats_oversized PASSED                          [ 90%]
test_engine.py::test_to_dict_roundtrip PASSED                            [ 93%]
test_engine.py::test_decide_accepts_object_with_attributes PASSED        [ 96%]
test_engine.py::test_empty_run_options_defaults_to_shared PASSED         [100%]

============================== 30 passed in 0.04s ==============================
```
