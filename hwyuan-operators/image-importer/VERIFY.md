# image-importer VERIFY（任務 1.36a）

## 驗證時間與環境

- 日期：2026-12-16（Asia/Taipei）
- Python 3.14.9（venv）、pytest 9.2.0
- 指令：`cd /home/ubuntu/hwyuan/hwyuan-operators/image-importer && python3 -m pytest tests/ -v`

## 實際輸出（結尾）

```
collected 29 items

tests/test_importer.py::test_public_target_path PASSED                   [  3%]
tests/test_importer.py::test_tenant_target_path PASSED                   [  6%]
tests/test_importer.py::test_invalid_tenant_rejected[] PASSED            [ 10%]
tests/test_importer.py::test_invalid_tenant_rejected[ab] PASSED          [ 13%]
tests/test_importer.py::test_invalid_tenant_rejected[aaaaaaaaaaaaaaaaaaaaa] PASSED [ 17%]
tests/test_importer.py::test_invalid_tenant_rejected[AB] PASSED          [ 20%]
tests/test_importer.py::test_invalid_tenant_rejected[a b] PASSED         [ 24%]
tests/test_importer.py::test_invalid_tenant_rejected[acme-team] PASSED   [ 27%]
tests/test_importer.py::test_invalid_tenant_rejected[../etc] PASSED      [ 31%]
tests/test_importer.py::test_invalid_tenant_rejected[ten_ant] PASSED     [ 34%]
tests/test_importer.py::test_invalid_tenant_rejected[\u79df\u6236] PASSED [ 37%]
tests/test_importer.py::test_invalid_digest_rejected[sha256:abc] PASSED  [ 41%]
tests/test_importer.py::test_invalid_digest_rejected[md5:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa] PASSED [ 44%]
tests/test_importer.py::test_invalid_digest_rejected[aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa] PASSED [ 48%]
tests/test_importer.py::test_invalid_digest_rejected[] PASSED            [ 51%]
tests/test_importer.py::test_invalid_digest_rejected[SHA256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa] PASSED [ 55%]
tests/test_importer.py::test_invalid_digest_rejected[sha256:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA] PASSED [ 58%]
tests/test_importer.py::test_dedup_within_batch PASSED                   [ 62%]
tests/test_importer.py::test_dedup_against_existing_digests PASSED       [ 65%]
tests/test_importer.py::test_dedup_state_persists_across_calls PASSED    [ 68%]
tests/test_importer.py::test_platform_only_copy_command PASSED           [ 72%]
tests/test_importer.py::test_no_platform_omits_flag PASSED               [ 75%]
tests/test_importer.py::test_crane_reference_format PASSED               [ 79%]
tests/test_importer.py::test_ca_bundle_prefix_for_private_registry PASSED [ 82%]
tests/test_importer.py::test_ca_bundle_path_with_spaces_is_quoted PASSED [ 86%]
tests/test_importer.py::test_mixed_public_and_private_plan PASSED        [ 89%]
tests/test_importer.py::test_invalid_source_rejected PASSED              [ 93%]
tests/test_importer.py::test_invalid_platform_rejected PASSED            [ 96%]
tests/test_importer.py::test_plan_many_fail_fast_does_not_record_state PASSED [100%]

============================== 29 passed in 0.06s ==============================
```

## 驗收對照

- [x] pytest 全過（29 passed，多於要求的 6 個）
- [x] 没有真實網路呼叫（純字串/路徑断言，未執行 crane）
- [x] 目標路徑規則：公開 → `mirror-public/<digest>`；私有 → `tenants/<tenant>/mirror/<digest>`
- [x] digest 去重：批次內、跨呼叫、预先存在三种情境都驗證
- [x] 只複製目標平台：`--platform linux/arm64` 出现在命令中；未指定時不带該旗标
- [x] crane 命令為可測試字串，含完整 `<source>@<digest>` 與目標路徑
- [x] 自簽 CA：`SSL_CERT_FILE=` 前缀（含带空格路徑的 shell quoting）【命令格式已驗證；實際 CA 行為待實測】

## 範例命令（測試中實際產生）

```
crane pull --platform linux/arm64 docker.io/library/nginx@sha256:aaa… mirror-public/sha256:aaa…
crane pull registry.corp.example/app@sha256:bbb… tenants/acme/mirror/sha256:bbb…
SSL_CERT_FILE=/etc/ssl/corp-ca.pem crane pull registry.corp.example/team/app@sha256:bbb… tenants/acme/mirror/sha256:bbb…
```

## 備註

- `.pytest_cache/` 為 pytest 自動產生，可安全刪除。