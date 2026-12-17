# WORKPKG-EN — 2.22 plan-controller：cluster 實地 dry-run 驗證＋缺陷回報

> 產生：2026-12-16｜依據：`docs/WORKPKG-CJ.md`（plan-controller 交付包）、`docs/ops/plans-and-quotas.md`（§3／§4 模板）、`hwyuan-operators/plan-controller/plan_controller.py`、`hwyuan-portal/backend/data/plans.yaml`（唯讀）。
> 範圍聲明：只寫本檔（新檔）。未改任何既有檔、未刪除或搬移任何檔案、未寫入任何金鑰。叢集操作僅限自建測試 ns `env-plan-test`（KUBECONFIG=`lab/kubeconfig.yaml`），測完已刪除並驗證消失；scratch 暫擋檔已清除。

## 一、結論

1. **dry-run 輸出合理**：`apply`（未加 `--execute`）的 patch payload 與 `plans.yaml`、ops 文件 §3 模板一致，單位轉換正確，且確認未觸碰叢集（`executed: false`、`commands: []`、ns 內無任何物件）。
2. **發現 2 個 execute 路徑缺陷**（dry-run 路徑不受影響）：
   - **缺陷 A（嚴重）**：`kubectl patch --patch-file -` 在 kubectl v1.37 下**不讀 stdin**，`apply --execute` 的 patch 步驟必然失敗；且失敗訊息不含 `"not found"`，fallback 條件不成立，控制器仍回報 `executed: true`、exit code 0，**完全沒有建立任何物件**（静默失敗）。
   - **缺陷 B（設計）**：strategic-merge patch 對 `spec.hard` 是**合併**而非覆蓋——降級（dedicated-gpu→shared-mini）後殘留 `requests.nvidia.com/gpu: "1"`。程式碼註解宣稱「hard 為 map，直接覆蓋」，與實際行為不符。
3. **手動驗證 fallback 路徑本身可用**：以檔案方式餡 patch／apply 渲染出的 manifest 均成功；server 端 NotFound 訊息（`resourcequotas "plan-quota" not found`）確實含 `"not found"`，故只要 stdin 傳遞修正，缺陷 A 的 fallback 邏輯即可正常觸發。
4. **配額實質過濾有效**：套用 shared-mini quota 後，建立 requests 100Gi 的 probe pod 被拒（`exceeded quota: plan-quota ... limited: limits.memory=4Gi, requests.memory=2Gi`），數值與 plans.yaml 吻合。

## 二、測試過程與證據

### 2.1 環境

- 叢集：Lab RKE2（kubectl v1.37.4 client）；測試 ns `env-plan-test`（背景指派；任務描述提 `t-ek-test`，依「自己 ns env-plan-test」指示執行）。
- 執行方式：`cd hwyuan-operators/plan-controller && python3 plan_controller.py ...`（PyYAML 已就緒，無其他依賴）。

### 2.2 dry-run 驗證（核心驗收點）

```
$ python3 plan_controller.py apply --plan shared-std --namespaces env-plan-test
[dry-run] 未加 --execute，只列出將套用的內容，不动叢集。
{ "namespace": "env-plan-test", "plan": "shared-std",
  "patch_payload": "...requests.cpu=4, requests.memory=8Gi, limits.cpu=8,
   limits.memory=16Gi, pods=20, services=15, services.nodeports=5,
   services.loadbalancers=0, persistentvolumeclaims=3, requests.storage=20Gi...",
  "executed": false, "commands": [] }   → EXIT=0
```

- shared-std 值與 ops 文件 §3 模板逐鍵一致；`8192MiB→8Gi`、`16384MiB→16Gi` 轉換正確。
- dedicated-gpu payload 另含 `requests.nvidia.com/gpu: "1"`、`requests.memory: 60Gi`／`limits.memory: 120Gi`，與文件 §2 表一致。
- dry-run 後 `kubectl get resourcequota,limitrange -n env-plan-test` → `No resources found`（未動叢集，符合設計）。
- `apply --plan shared-mini --discover`（預設前綴 `t-`）：叢集無 `t-*` ns，輸出為空、exit 0——**無任何警告訊息**（見未解決事項 3）。

### 2.3 execute 路徑實測（發現缺陷 A）

```
$ python3 plan_controller.py apply --plan dedicated-gpu --namespaces env-plan-test --execute
{ ..., "executed": true,
  "commands": [ { "cmd": "kubectl patch resourcequota plan-quota --namespace env-plan-test
                  --type strategic --patch-file -", "returncode": 1 } ] }   → EXIT=0
$ kubectl get resourcequota,limitrange -n env-plan-test
No resources found in env-plan-test namespace.        ← 失敗但回報成功
```

根因重現：

```
$ python3 plan_controller.py patch --plan dedicated-gpu --namespace env-plan-test | \
    kubectl patch resourcequota plan-quota -n env-plan-test --type strategic --patch-file -
error: unable to read patch file: open -: no such file or directory    ← kubectl v1.37 不讀 stdin
```

- 失敗 stderr 為 `unable to read patch file...`，不含 `"not found"` → `apply_namespace()` 的 fallback 條件（`returncode != 0 and "not found" in stderr`）不成立，走 else 分支只記錄失敗指令，仍標 `executed: true`、exit 0。
- **修正建議**：(a) payload 改以 `--patch='<json>'` 內聯或暫擋檔案傳遞；(b) fallback 條件放寬（任何 patch 失敗都 fallback 到 apply，或比對 `NotFound`／`not found`／`unable to read`）；(c) 指令 returncode≠0 時 exit code 應非 0，避免 CI／cron 誤判成功。

### 2.4 fallback 路徑手動驗證（確認渲染產物可用）

```
$ kubectl patch resourcequota plan-quota -n env-plan-test --type strategic --patch-file=payload-gpu.json
Error from server (NotFound): resourcequotas "plan-quota" not found   ← server 訊息含 "not found"，fallback 條件可吻合
$ kubectl apply -f rq-gpu.yaml        → resourcequota/plan-quota created
$ kubectl apply -f lr-gpu.yaml        → limitrange/plan-limits created
$ kubectl patch ... --patch-file=payload-gpu.json（第二次）
resourcequota/plan-quota patched (no change)                          ← 冪等，正確
```

### 2.5 缺陷 B 實測（降級殘留鍵）

```
$ kubectl patch resourcequota plan-quota -n env-plan-test --type strategic --patch-file=payload-mini.json
resourcequota/plan-quota patched
$ kubectl get resourcequota plan-quota -n env-plan-test -o jsonpath='{.spec.hard}'
{ "limits.cpu": "2", "limits.memory": "4Gi", ..., "services.nodeports": "0",
  "requests.nvidia.com/gpu": "1" }        ← shared-mini 不該有 GPU 鍵，strategic-merge 殘留
```

- 影響：方案降級後舊資源鍵不消失（GPU 鍵對非 GPU 租戶無實質危害，但語義錯誤；若未来有「下修數值」需求，合并語義亦可能不如預期）。
- **修正建議**：降級／變更方案時改用 `kubectl replace`（完整 manifest 覆蓋）或先 delete 再 apply；strategic-merge 僅適合「新增鍵」場景。

### 2.6 配額實質過濾驗證

```
$ kubectl apply -f rq-mini.yaml（shared-mini quota）→ created
$ kubectl apply -f probe-pod.yaml（requests/limits memory 100Gi）
Error from server (Forbidden): pods "quota-probe" is forbidden: exceeded quota: plan-quota,
requested: limits.memory=100Gi,requests.memory=100Gi, used: 0,
limited: limits.memory=4Gi,requests.memory=2Gi        ← 與 plans.yaml shared-mini 完全吻合
```

### 2.7 清理證據

```
$ kubectl delete ns env-plan-test --wait=false → deleted
$ kubectl wait --for=delete ns/env-plan-test → condition met
$ kubectl get ns env-plan-test → NotFound
$ rm -f <scratch 暫擋檔>（payload/manifest/probe yaml）→ done
```

## 三、未解決事項（移交）

1. **缺陷 A（execute stdin）與缺陷 B（strategic-merge 殘留鍵）未修**：本包範圍只寫文件、不改程式碼；兩缺陷都在 `plan_controller.py` 的 `apply_namespace()`／`patch_command()`，修正建議見 §2.3／§2.5。修完後需補「真叢集 execute」測試（本包已驗證手動路徑可行）。
2. **`--discover` 前綴問題延续**（WORKPKG-CJ 未解決事項 4）：本 cluster 無 `t-*` ns，`--discover` 預設前綴找不到任何目標且**靜默無警告**；建議至少印一行「發現 0 個 namespace」。前綴（`t-` vs `tenant-`）仍待 owner 定案。
3. **降級現用量檢查**（ops §6.4）仍未實作：本包實測確認降級 patch 會成功但殘留舊鍵（缺陷 B），且未檢查現用量是否超過新配額——與 WORKPKG-CJ 移交事項 3 相同，属下一輪。
4. **配額數值仍為【推定】**：本包只驗證「渲染→套用→過濾」機制正確，數值合理性待 3.10 成本模型與 benchmark。
5. **ns 命名 discrepancies**：任務目標寫 `t-ek-test`、背景指示 `env-plan-test`，本包依後者執行；若 owner 要測 `t-` 前綴 discover 路徑，需另建 `t-*` ns 重跑（本包已確認 discover 邏輯本身作動，只是無匹配目標）。