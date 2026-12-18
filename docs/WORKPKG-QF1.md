# WORKPKG-QF1｜修復 n8nio 狀態＋restart 流程＋kata sandbox 網絡殘留（2026-12-18）

## 背景／症狀
- 租戶 ns `t-c8818350d02170d02680` 的 `n8nio` deployment（replicas 1）出现三个 RS：
  - `…--n8nio-69bd446bbf`（舊）：pod `qh4hp` 卡 **Terminating**（之前 6 次重啟，CrashLoop 真因係 kata sandbox `a created network with unattached endpoints is already registered`，exit 128）
  - `…--n8nio-5df89cbfb4`、`…--n8nio-6b9f8d867`（兩個新 RS，各 1 個 Pending pod `t9824`／`v2clz`）
- 用戶按兩次「重啟」（`restartedAt` 相隔 24 秒：05:14:43Z／05:15:07Z）→ 兩個新 RS 同時 replicas=1；三台 KVM 節點（10-44／5-33／6-23）CPU request 全部飽和（≥84%）→ 新 pod 全部 Pending → rollout 卡死。
- 用戶按「重啟」時 backend 走 `rollout-restart` → 等 `rollout status` 逾時 → 事件記「重啟失敗」＋raw `kubectl 結束碼 1：error: timed out waiting for the condition`。

## 做咗乜

### 1. 清 n8nio 狀態（集群操作，已完成並驗證）
- `kubectl -n t-c8818350d02170d02680 delete pod …--n8nio-69bd446bbf-qh4hp --force --grace-period=0` → 成功（pod 無 finalizers、deletionTimestamp 已過數分鐘仍 Running，屬 API/kubelet 層卡死）。force delete 釋放 10-44 的 500m CPU request。
- `kubectl delete rs …--n8nio-6b9f8d867`（保留最新 `5df89cbfb4`；其 Pending pod `v2clz` 一并消失）。
- 結果：`t9824` **Running 1/1 @ip-172-31-10-44**、deployment `Available=True`、`terminatingReplicas=0`、ArgoCD Synced+Healthy、n8n editor 可正常操作（用戶側驗證）。舊 RS `69bd446bbf` 留作歷史（0/0/0）。
- **后续**：用戶其後自行删除咗 n8nio 應用（ns 現況：app3／gitea／my-stack-app／my-stack-redis／ubuntu3/4/5，全部係用戶新創造作）。

### 2. kata 網絡殘留勘察（ip-172-31-10-44，SSM 唯讀，**無亂動節點**）
- `/run/vc/sbs/` 空；`/run/kata-containers/` 只有 `shared` → 目錄層面無明顯 stale state。
- 行程層面：3 個 running kata sandbox（qemu 各 1）。其中 `8a581f038b24e31be2a4b82eaa5610794d814ce8a3eed2fe56f5d2573bb8a557` 確認屬已 force delete 的 `qh4hp`（pod uid `52532ce1-…`）。
- **孤兒 sandbox 確認**：kubelet 事件持续刷 `FailedKillPod pod/…-qh4hp … KillPodSandboxError: rpc error: code = DeadlineExceeded`（force delete 後 30+ 分鐘仍係咁）→ kubelet 想清但清唔到（shim 無回應），qemu 行程仲佔住節點資源。呢種殘留正係「network with unattached endpoints is already registered」CrashLoop 的根源同類。
- **建議（待用戶裁決，未執行）**：喺 10-44 清孤兒 sandbox：
  1. `ctr -a /run/k3s/containerd/containerd.sock -n k8s.io task ls | grep 8a581f03` 確認 task；
  2. `ctr … task kill -s SIGKILL 8a581f03…` ＋ `ctr … task rm 8a581f03…`；
  3. 若 shim 都卡死：先 kill 該 shim pid，再清 `/run/kata/8a581f03…` 目錄；
  4. 唔好 restart containerd（會波及同節點其他 pod：ubuntu5 等）。
  - 风险评估：`8a581f03` 已双重确认属死 pod（API object 已删＋kubelet FailedKillPod 事件指向同一 uid），清理不会影响其他 pod；但 QB1 正在进行、用户活跃操作紧，故留待用户批准。

### 3. restart 流程修正（代碼，已部署）
- **根因（兩個新 RS 點嚟）**：restart 代碼無自己建 RS——`trigger_restart` 行 `kubectl rollout restart deployment/<name>`（bump `restartedAt` annotation），每次呼叫只產生一個新 RS。兩個新 RS 係因為用戶**按咗兩次**「重啟」（相隔 24s，有 `restartedAt` 時間戳為證）。叠加機制：replicas=1＋RollingUpdate（maxSurge 25%→1、maxUnavailable 25%→0）→ 新 RS 的 pod Pending 唔-ready 時舊 RS 永遠唔可以縮 0；第二次 restart 再叠一個 surge RS → 三個 pod 争稀缺 CPU → 死锁。**同类_pattern 而家又喺 `my-stack-redis` 重現**（兩個 RS 各 1 pod、98 秒內兩次 ScalingReplicaSet）。
- **代碼修正**：
  - `app/services/k8s_app_ops.py`：新增 `RestartTimeoutError(AppOpsError)`；`await_restart()` 的 `rollout status` 逾時（`timed out waiting for the condition`）同 delete-pod 重建逾時 → 改擲 `RestartTimeoutError`（中文訊息「重啟等待逾時（Ns）：pod 尚未就緒（可能等待節點資源…）」）；其他失敗（UID 没換、無 Running pod）维持 `AppOpsError`。
  - `app/routers/apps.py` `_restart_worker`：新增 `except RestartTimeoutError` 分支 → 記 `app.restart_pending` audit（detail 含 state=pending＋中文 message）＋SSE 事件 `app.restart_pending`（payload state=pending），**唔再記 `app.restart_failed`＋raw kubectl error**；`last_restart_result` 写 `{ok:false, pending:true, reason:…}`。
  - `frontend/lib/event-message.ts`：新增標籤 `'app.restart_pending': '重啟中（等待節點資源）'`。（前端未獨立部署；`eventDetailText()` 本身會顯示 detail 的 `message`，故 pending 事件即使無新標籤都 shows 中文訊息。）
- **测试**：`tests/test_workpkg_v4.py` 新增 `test_restart_rollout_status_timeout_reports_pending`（FakeKubectl 模拟 rollout status 逾時 → 断言 `RestartTimeoutError`）；`tests/test_workpkg_ch1.py` 新增 `test_restart_worker_timeout_records_pending_not_failed`（worker 逾時 → audit/事件係 `app.restart_pending`、無 `app.restart_failed`）。全套 **1157 passed**。
- **遗留建议（后续工作包）**：restart 端点应加并发 guard（例如 deployment rollout 未完成／已有 pending restart 时直接回「重啟中」而唔再 bump template），从源头防止双击叠 RS。

### 4. 部署（已完成並驗證）
- Build：`docker buildx build --platform linux/amd64 -t …/hwyuan-portal-backend:qf1-20261218 --push .` → digest `sha256:428669cafe8dfb7a7748ee5985857ea3f300223379901d3c688bbb882da9d641`。
- GitOps：`platform/portal/backend.yaml` image digest 更新 → commit `d18b68b`（`QF1: backend qf1-20261218 — …`）push 到 main。
- ArgoCD（automated sync＋selfHeal）：digest 同步 → `kubectl rollout status deploy/backend` successfully rolled out → 新 pod `backend-5cdbc49f66-4hpw5` Running 1/1（0 重啟，無 ImagePullBackOff）。
- 煙霧測試：`kubectl exec deploy/backend -- python3 …/health` → **200 {"status":"ok"}**。

## 改咗邊啲檔
| 檔案 | 改動 |
|---|---|
| `hwyuan-portal/backend/app/services/k8s_app_ops.py` | ＋`RestartTimeoutError`；`await_restart` 逾時改擲新例外 |
| `hwyuan-portal/backend/app/routers/apps.py` | `_restart_worker` ＋`RestartTimeoutError` → `app.restart_pending` 分支 |
| `hwyuan-portal/backend/tests/test_workpkg_v4.py` | ＋逾時→RestartTimeoutError 測試 |
| `hwyuan-portal/backend/tests/test_workpkg_ch1.py` | ＋worker 逾時→restart_pending 測試 |
| `hwyuan-portal/frontend/lib/event-message.ts` | ＋`app.restart_pending` 中文標籤 |
| `hwyuan-gitops/platform/portal/backend.yaml` | image digest → `428669ca…`（commit `d18b68b`） |

## 驗證 Checklist
- [x] n8nio：force 刪 Terminating pod、刪重複 RS → 1 pod Running、Available=True（其後用戶自行删除應用）
- [x] kata：確認孤兒 sandbox `8a581f03`（qemu 仍跑、kubelet FailedKillPod DeadlineExceeded）→ 已报告建议、未動節點
- [x] restart 逾時 → `app.restart_pending`「重啟中／等待節點資源」，唔再報「重啟失敗」＋raw error
- [x] 兩個 RS 根因查清：用戶按兩次＋rolling update 叠加，代碼無自建 RS
- [x] 後端 `qf1-20261218` 部署：ArgoCD synced、rollout OK、/health 200
- [x] 測試：1157 passed（含 2 個新 QF1 測試）

## 遗留事项
1. **10-44 孤兒 kata sandbox `8a581f03`**：qemu 行程仍佔資源、kubelet 清唔到（FailedKillPod DeadlineExceeded 循环）→ 建议按上面步骤清理（待批准）。
2. **KVM 池 CPU 饱和**：用户新建的 gitea／my-stack-app／my-stack-redis 全部 Pending（3 Insufficient cpu）——同 n8nio 原本 Pending 同一根因；需加節點或調低 request（QB1／容量工作包範圍）。
3. **restart 端點并发 guard**：防止双击叠 RS（`my-stack-redis` 已重現同类 pattern）→ 建议后续工作包处理。