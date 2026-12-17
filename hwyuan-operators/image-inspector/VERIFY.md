# image-inspector VERIFY（任務 1.36）

## 驗證時間與環境

- 日期：2026-12-16（Asia/Taipei）
- Python 3.14.9（venv）、pytest 9.2.0
- 指令：`cd /home/ubuntu/hwyuan/hwyuan-operators/image-inspector && python3 -m pytest test_inspector.py -v`

## 實際輸出（結尾）

```
collected 45 items

test_inspector.py::test_inspect_full_linux_amd64 PASSED                  [  2%]
test_inspector.py::test_healthcheck_extracted PASSED                     [  4%]
test_inspector.py::test_select_windows_platform_with_os_version PASSED   [  6%]
test_inspector.py::test_select_arm64_variant PASSED                      [  8%]
test_inspector.py::test_single_platform_auto_selected PASSED             [ 11%]
test_inspector.py::test_ambiguous_platform_raises PASSED                 [ 13%]
test_inspector.py::test_platform_not_found PASSED                        [ 15%]
test_inspector.py::test_digest_only_reports_all_platforms PASSED         [ 17%]
test_inspector.py::test_no_expose_no_volumes PASSED                      [ 20%]
test_inspector.py::test_config_os_version_from_config PASSED             [ 22%]
test_inspector.py::test_schema1_rejected PASSED                          [ 24%]
test_inspector.py::test_schema1_fingerprint_without_schema_version PASSED [ 26%]
test_inspector.py::test_artifact_manifest_rejected PASSED                [ 28%]
test_inspector.py::test_config_artifact_rejected PASSED                  [ 31%]
test_inspector.py::test_invalid_manifest_type PASSED                     [ 33%]
test_inspector.py::test_invalid_digest_argument PASSED                   [ 35%]
test_inspector.py::test_private_addresses_rejected[127.0.0.1] PASSED     [ 37%]
test_inspector.py::test_private_addresses_rejected[127.8.8.8] PASSED     [ 40%]
test_inspector.py::test_private_addresses_rejected[10.0.0.1] PASSED      [ 42%]
test_inspector.py::test_private_addresses_rejected[10.255.255.255] PASSED [ 44%]
test_inspector.py::test_private_addresses_rejected[172.16.0.1] PASSED    [ 46%]
test_inspector.py::test_private_addresses_rejected[172.31.255.255] PASSED [ 48%]
test_inspector.py::test_private_addresses_rejected[192.168.0.1] PASSED   [ 51%]
test_inspector.py::test_private_addresses_rejected[192.168.255.255] PASSED [ 53%]
test_inspector.py::test_private_addresses_rejected[169.254.169.254] PASSED [ 55%]
test_inspector.py::test_private_addresses_rejected[fc00::1] PASSED       [ 57%]
test_inspector.py::test_private_addresses_rejected[fd12:3456:789a::1] PASSED [ 60%]
test_inspector.py::test_private_addresses_rejected[::1] PASSED           [ 62%]
test_inspector.py::test_private_addresses_rejected[::ffff:10.0.0.1] PASSED [ 64%]
test_inspector.py::test_private_addresses_rejected[::ffff:127.0.0.1] PASSED [ 66%]
test_inspector.py::test_public_addresses_allowed[8.8.8.8] PASSED         [ 68%]
test_inspector.py::test_public_addresses_allowed[1.1.1.1] PASSED         [ 71%]
test_inspector.py::test_public_addresses_allowed[93.184.216.34] PASSED   [ 73%]
test_inspector.py::test_public_addresses_allowed[172.15.0.1] PASSED      [ 75%]
test_inspector.py::test_public_addresses_allowed[172.32.0.1] PASSED      [ 77%]
test_inspector.py::test_public_addresses_allowed[11.0.0.1] PASSED        [ 80%]
test_inspector.py::test_public_addresses_allowed[192.169.1.1] PASSED     [ 82%]
test_inspector.py::test_public_addresses_allowed[2001:4860:4860::8888] PASSED [ 84%]
test_inspector.py::test_public_addresses_allowed[2606:4700:4700::1111] PASSED [ 86%]
test_inspector.py::test_hostname_public_via_resolver PASSED              [ 88%]
test_inspector.py::test_hostname_private_via_resolver PASSED             [ 91%]
test_inspector.py::test_private_url_forms_rejected PASSED                [ 93%]
test_inspector.py::test_unresolvable_host PASSED                         [ 95%]
test_inspector.py::test_unsafe_scheme PASSED                             [ 97%]
test_inspector.py::test_ip_like_invalid_forms PASSED                     [100%]

============================== 45 passed in 0.09s ==============================
```

## 驗收對照

- [x] pytest 全過（45 passed，含正常、多平台、無 EXPOSE、schema1、artifact、內私址、公開址、健康檢查等场景）
- [x] 没有真實網路呼叫（fixture JSON + fake resolver；`_default_resolver` 仅在未注入 resolver 時使用，測試均未觸發）
- [x] 拒 Schema 1（含無 schemaVersion 的 Schema 1 指紋）
- [x] 拒 mediaType 含 artifact 的非映像 artifact（manifest 與 config）
- [x] SSRF：拒 127/8、10/8、172.16/12、192.168/16、169.254/16、fc00::/7、::1（含 mapped、十進位變體、非 http(s) scheme）；公開位址与邊界外位址（172.15/172.32/11.x/192.169）均允许

## 備註

- `.pytest_cache/` 為 pytest 自動產生，可安全刪除。