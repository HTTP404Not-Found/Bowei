# WORKPKG-FN — 修復 plan-controller 缺陷 A／B（BL-025／BL-026）

> 產生：2026-12-16｜依據：`docs/BACKLOG.md`（BL-025、BL-026）、`docs/WORKPKG-EN.md`（缺陷重現與證據）、`hwyuan-operators/plan-controller/plan_controller.py`、`hwyuan-operators/plan-controller/tests/test_plan_controller.py`。
> 範圍聲明：只修改 `hwyuan-operators/plan-controller/plan_controller.py` 與 `hwyuan-operators/plan-controller/tests/test_plan_controller.py`，並新增本檔。未刪除或搬移任何既有檔案、未寫入任何金鑰。叢集驗證僅限自建測試 ns `env-plan-test-fn`（KUBECONFIG=`lab/kubeconfig.yaml`），測完已刪除並驗證消失。

## 一、結論

1. **缺陷 A（execute stdin）已修**：
   - `patch_command(namespace, payload)` 改以內聯 `--patch=<json>` 傳遞 payload，不再產生 `kubectl patch ... --patch-file -`；`patch` 子命令的提示指令同步更新。
   - `apply_namespace()` 的 execute 路徑不再呼叫 `kubectl patch`，改走完整 manifest 流程：先 `kubectl delete resourcequota plan-quota --namespace <ns> --ignore-not-found`，再 `kubectl apply -f -` 套用 ResourceQuota 與 LimitRange。
   - 每一步都檢查 `returncode`；任一步失敗立即停止，`executed` 維持 `false`，新增 `error` 欄位記錄 stderr；`cmd_apply()` 只要有 namespace 失敗即回傳 exit code `1`。
2. **缺陷 B（strategic-merge 降級殘留舊鍵）已修**：execute 前先刪除舊 ResourceQuota，再以完整 manifest 重建，`spec.hard` 為全量覆蓋而非合併；降級後不再殘留 `requests.nvidia.com/gpu` 等舊鍵。`build_patch_payload()` 的誤導註解已更正，明示 strategic-merge 對 map 是合併語意且 execute 已不使用。
3. **測試全過**：`python3 -m pytest -q` → **38 passed**（原 32 個，替換 2 個、新增 8 個），涵蓋成功、各階段失敗、CLI exit code、缺陷 A／B 回歸。
4. **叢集實測通過**：以 `lab/kubeconfig.yaml` 在 `env-plan-test-fn` 實跑 dedicated-gpu → shared-mini 降級，GPU 鍵消失、指令全數 rc 0、exit 0；不存在的 namespace 失敗路徑得 exit 1、`executed: false`。

## 二、證據

### 2.1 程式變更（`hwyuan-operators/plan-controller/plan_controller.py`）

- `build_patch_payload()`（L196）：更新 docstring，說明 strategic-merge 合併語意與 execute 路徑已改用完整覆蓋。
- `patch_command()`（L211）：新增 `payload` 參數，改用 `--patch=<json>` 內聯；不再出現 `--patch-file` 與 `-`。
- `apply_namespace()`（L254）：execute 流程改為 3 步（delete `--ignore-not-found` → apply ResourceQuota → apply LimitRange）；逐步檢查 returncode，失敗即回傳 `executed: false` 與 `error` 訊息。
- `cmd_patch()`（L317）：提示指令帶入內聯 JSON，並註明降級請用 `apply --execute`。
- `cmd_apply()`（L333）：追蹤失敗旗標，任何 namespace 執行失敗回傳 `1`。

### 2.2 單元測試（`tests/test_plan_controller.py`）

```
$ cd hwyuan-operators/plan-controller && python3 -m pytest -q
......................................                                   [100%]
38 passed in 0.34s
```

新增／更新測試：

- `test_patch_command_targets_plan_quota`：驗證 `--patch=<json>` 內聯、無 `--patch-file`、無 `-`。
- `test_apply_execute_replaces_quota_with_full_manifest`：驗證 delete 順序與兩份完整 manifest、全程不出現 `kubectl patch`／`--patch-file`。
- `test_apply_execute_failure_is_not_executed_true`：delete 失敗時 `executed false`、記錄 error、不繼續執行。
- `test_apply_execute_stops_when_quota_apply_fails`／`test_apply_execute_stops_when_limitrange_apply_fails`：中途失敗即停。
- `test_cli_apply_execute_failure_exits_nonzero`：CLI 失敗回傳 `1` 且輸出 `executed: false`。
- `test_cli_apply_execute_partial_namespace_failure_exits_nonzero`：多 namespace 部分失敗仍回傳 `1`。
- `test_cli_apply_execute_success_exits_zero`：成功回傳 `0`。
- `test_apply_execute_downgrade_leaves_no_stale_gpu_key`：以 `StatefulQuotaRunner` 模擬叢集狀態，dedicated-gpu → shared-mini 後無 GPU 鍵、`limits.memory` 為 `4Gi`；runner 若收到 `--patch-file` 會回傳 kubectl v1.37 錯誤，確保舊路徑不再被呼叫。

### 2.3 叢集實測（Lab RKE2，kubectl v1.37.4）

```
$ kubectl create ns env-plan-test-fn
namespace/env-plan-test-fn created

$ python3 plan_controller.py apply --plan dedicated-gpu --namespaces env-plan-test-fn --execute
UP_RC=0
{'executed': True, 'error': None, 'commands': [
  {'cmd': 'kubectl delete resourcequota plan-quota --namespace env-plan-test-fn --ignore-not-found', 'returncode': 0},
  {'cmd': 'kubectl apply -f - (resourcequota)', 'returncode': 0},
  {'cmd': 'kubectl apply -f - (limitrange)', 'returncode': 0}]}
$ kubectl get resourcequota plan-quota -n env-plan-test-fn -o jsonpath='{.spec.hard.requests\.nvidia\.com/gpu}'
1

$ python3 plan_controller.py apply --plan shared-mini --namespaces env-plan-test-fn --execute
DOWN_RC=0
{'executed': True, 'error': None, 'commands': [ ... 三步皆 returncode 0 ... ]}
$ kubectl get resourcequota plan-quota -n env-plan-test-fn -o jsonpath='{.spec.hard}'
{"limits.cpu":"2","limits.memory":"4Gi","persistentvolumeclaims":"1","pods":"5",
 "requests.cpu":"1","requests.memory":"2Gi","requests.storage":"1Gi","services":"5",
 "services.loadbalancers":"0","services.nodeports":"0"}
          ← 已無 requests.nvidia.com/gpu
$ kubectl get limitrange plan-limits -n env-plan-test-fn -o name
limitrange/plan-limits
```

內聯 `--patch` 實際可用性（修正後的 `patch_command` 直接送 kubectl）：

```
INLINE_PATCH_RC= 0 OUT= resourcequota/plan-quota patched ERR=
HAS_PATCH_FILE= False STDIN_DASH= False
```

失敗路徑（不存在的 namespace）：

```
$ python3 plan_controller.py apply --plan shared-mini --namespaces env-plan-test-fn-missing --execute
FAIL_RC=1
{'executed': False,
 'error': 'Error from server (NotFound): error when creating "STDIN": namespaces "env-plan-test-fn-missing" not found',
 'commands': [
   {'cmd': 'kubectl delete resourcequota plan-quota --namespace env-plan-test-fn-missing --ignore-not-found', 'returncode': 0},
   {'cmd': 'kubectl apply -f - (resourcequota)', 'returncode': 1}]}
```

### 2.4 清理證據

```
$ kubectl delete ns env-plan-test-fn --wait=true
namespace "env-plan-test-fn" deleted
$ kubectl get ns env-plan-test-fn
Error from server (NotFound): namespaces "env-plan-test-fn" not found
```

- 測試輸出擷取檔 `/tmp/fn-up.json`、`/tmp/fn-down.json`、`/tmp/fn-fail.json` 為本次新建，依「不得刪除檔案」規則未刪除；未更動任何既有檔案。
- 未新增或修改任何 `plans.yaml`、helm、terraform 或其他 repo 檔案。

## 三、未解決事項（移交）

1. **delete→apply 的短暫空窗**：重建期間（約數百毫秒）ResourceQuota 不存在，對新建 Pod 的配額攔截會短暫失效；既有 Pod 不受影響。本包依存檔建議採「先 delete 再 apply」；若要求零空窗，需改為帶 `resourceVersion` 的 `kubectl replace` 或 server-side apply 並補對應測試。
2. **降級現用量檢查仍未實作**（ops 文件 §6.4；沿用 WORKPKG-EN 未解決事項 3）：目前降級不會檢查既有用量是否超過新配額，仍屬下一輪。
3. **`--discover` 找不到 namespace 時無警告**、前綴 `t-` 與 `tenant-` 待 owner 定案（沿用 WORKPKG-EN 未解決事項 2、5）。
4. **`patch` 子命令仍為 strategic-merge**：已在 stderr 提示「降級請用 apply --execute」，但手動使用者若直接複製指令對既有 quota 降級，仍可能殘留舊鍵。是否將 `patch` 子命令改為輸出完整 manifest 或移除，待 owner 決定。
5. **真叢集 execute 尚未納入 CI**：本次為手動一次性驗證；常態 CI 仍以注入 runner 的單元測試為主（無測試叢集時無法跑真 kubectl）。
