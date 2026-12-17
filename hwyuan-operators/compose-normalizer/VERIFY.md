# VERIFY.md — compose-normalizer 實際測試輸出

執行環境：Linux（Oracle）、Python 3.14.9、pytest 9.2.0、docker 29.1.3、Docker Compose v2.40.3。
執行指令：

```bash
cd /home/ubuntu/hwyuan/hwyuan-operators/compose-normalizer
python3 -m pytest tests/ -v
```

結果：**26 個測試全數通過**（exit code 0），無真實網路呼叫（compose 執行用本機 docker 子行程＋mock runner）。

## pytest 完整輸出

```
============================= test session starts ==============================
platform linux -- Python 3.14.9, pytest-9.2.0, pluggy-1.7.0 -- /home/ubuntu/.hermes/installs/5f0a1ff4045d044e/environments/40c3e0b81c544f8bad8ba8dc6160ab6c/venv/bin/python3
cachedir: .pytest_cache
rootdir: /home/ubuntu/hwyuan/hwyuan-operators/compose-normalizer
plugins: anyio-4.15.1
collecting ... collected 26 items

tests/test_normalize.py::test_compose_over_256kib_rejected PASSED        [  3%]
tests/test_normalize.py::test_compose_exactly_256kib_ok PASSED           [  7%]
tests/test_normalize.py::test_project_archive_over_10mib_rejected PASSED [ 11%]
tests/test_normalize.py::test_env_file_over_limit_rejected PASSED        [ 15%]
tests/test_normalize.py::test_extract_rejects_absolute_path PASSED       [ 19%]
tests/test_normalize.py::test_extract_rejects_dotdot PASSED              [ 23%]
tests/test_normalize.py::test_extract_rejects_symlink PASSED             [ 26%]
tests/test_normalize.py::test_extract_rejects_too_many_files PASSED      [ 30%]
tests/test_normalize.py::test_extract_rejects_zip_bomb PASSED            [ 34%]
tests/test_normalize.py::test_extract_safe_file_written PASSED           [ 38%]
tests/test_normalize.py::test_yaml_alias_expansion_bomb_rejected PASSED  [ 42%]
tests/test_normalize.py::test_yaml_normal_aliases_ok PASSED              [ 46%]
tests/test_normalize.py::test_yaml_rejects_non_mapping PASSED            [ 50%]
tests/test_normalize.py::test_remote_include_rejected PASSED             [ 53%]
tests/test_normalize.py::test_remote_include_git_prefix_rejected PASSED  [ 57%]
tests/test_normalize.py::test_remote_extends_rejected PASSED             [ 61%]
tests/test_normalize.py::test_local_include_and_extends_ok PASSED        [ 65%]
tests/test_normalize.py::test_normalize_calls_runner_with_expected_args PASSED [ 69%]
tests/test_normalize.py::test_normalize_runner_timeout_becomes_normalize_error PASSED [ 73%]
tests/test_normalize.py::test_normalize_runner_nonzero_exit PASSED       [ 76%]
tests/test_normalize.py::test_normalize_invalid_json_output PASSED       [ 80%]
tests/test_normalize.py::test_missing_variables_listed PASSED            [ 84%]
tests/test_normalize.py::test_missing_variables_from_env_file_and_process_env PASSED [ 88%]
tests/test_normalize.py::test_missing_variables_in_result PASSED         [ 92%]
tests/test_normalize.py::test_normalize_from_project_archive PASSED      [ 96%]
tests/test_normalize.py::test_normalize_requires_one_input PASSED        [100%]

============================== 26 passed in 0.26s ==============================
```

## 真實 docker compose smoke test（離線、本機子行程）

指令與輸出：

```text
$ python3 - <<'EOF'
> from compose_normalizer import normalize, SubprocessComposeRunner
> text = 'services:\n  web:\n    image: nginx\n    ports:\n      - "${WEB_PORT:-8080}:80"\n'
> r = normalize(compose_text=text, env_text="WEB_PORT=9090\n",
>               runner=SubprocessComposeRunner(), environment={})
> print("config services:", list(r.config_json["services"].keys()))
> print("published port:", r.config_json["services"]["web"]["ports"][0]["published"])
> print("missing_vars:", r.missing_vars)
> print("env:", r.env)
> EOF
config services: ['web']
published port: 9090
missing_vars: []
env: {'WEB_PORT': '9090'}
```

證明 `SubprocessComposeRunner` 實際呼叫 `docker compose config --format json` 成功、
`.env` 變數插值正確（8080 預設被 9090 覆寫）、缺少變數清單為空。
此 smoke test 只呼叫本機 docker，無任何網路請求。
