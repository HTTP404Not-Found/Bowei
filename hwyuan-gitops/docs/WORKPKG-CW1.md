# WORKPKG-CW1：ubuntu app Degraded 根因確認＋4 項平台修正＋「保持終端」設計

日期：2026-12-18（Asia/Taipei）
範圍：hwyuan-portal backend＋frontend、hwyuan-gitops chart（generic-app）、platform/portal manifests

## 1. 根因確認（推翻原推斷）

原推斷：ubuntu:22.04 常駐部署 → `/bin/bash` 無 TTY 立刻 exit 0 → CrashLoopBackOff → 10 分鐘 Degraded。

**實測（ns `t-c8818350d02170d02680`，2026-12-18 02:14 CST）：不是 CrashLoopBackOff，是 Pending／FailedScheduling。**

- Pod `c8818350d02170d02680--ubuntu-5f5f86f8f6-6mw8g`：phase=Pending，`PodScheduled=False`。
- Events：`FailedScheduling: 0/6 nodes are available: 1 node(s) had untolerated taint(s), 2 Insufficient cpu, 3 node(s) didn't match Pod's node affinity/selector`；另有 `NotTriggerScaleUp`×61 與 Kyverno `PolicyViolation: shared-pool-mutate-cel/ fail: mutation is not applied`。
- 節點矩陣：6 節點 allocatable cpu 皆 2；`kvm=true` 只有 `ip-172-31-10-44`（cpu request 1165m/58%）與 `ip-172-31-6-23`（1675m/83%）；ubuntu 的 nodeSelector 要求 kata＋kvm＋shared pool，僅這 2 節點符合且 CPU 已高度占用。
- Deployment `c8818350d02170d02680--ubuntu`：建立 `2026-12-17T17:58:33Z`，`progressDeadlineSeconds: 600` → `Progressing=False ProgressDeadlineExceeded` @ `18:08:34Z`。**「10 分鐘 Degraded」＝progress deadline 到期**，與容器崩潰無關（容器根本沒被排程過）。
- 容器無 command/args/env（印證推斷 4 的 command/env 缺口），但 exit 0 崩潰鏈未發生。

結論：Degraded 真因＝**排程失敗（KVM/kata 節點不足）**；「無 EXPOSE 補 80 但沒人聽」在本次未觸發（pod 未 Running）。

## 2. 修正內容

### 2a. command/args/env 傳遞（`backend/app/services/argocd_kubectl.py`）
- `_helm_parameters` 新增 helm array 參數：`command[i]`、`args[i]`、`env[i].name`／`env[i].value`（chart `values.schema.json` 支援，`_helpers.tpl` 已渲染）。
- 使用者在 docker run 解析出的 command/args/env 現在會實際套用到 chart。

### 2b. 「保持終端」設計（前端＋後端＋chart）
前端（`frontend/app/deploy/DeployWizard.tsx`、`frontend/lib/api.ts`）：
- 模式合併：只剩「常駐服務」（service）與「一次性工作」（job）；「互動式」從 UI 移除。
- 新增開關「**保持終端（等同 docker run -it）**」：僅 service 模式顯示。
- 映像 inspect 若 entrypoint/cmd 首元素是 shell（sh/bash/dash/zsh/ash/busybox/powershell/pwsh/cmd）→ **自動打開開關**＋步驟 1 出現提示（`looksLikeShellImage`）。
- 開關打開時：副本固定 1（＋/− 按鈕停用）、自動擴縮 checkbox 停用且不送、不補 80 埠。
- `run_options` 新增 `stdin`／`tty`（service＋開關打開時送 true）。

後端：
- `schemas.py`：`RunOptions` 新增 `stdin`／`tty`／`args`。
- `argocd_kubectl.py`：`keep_terminal = (mode == "interactive" or run_options.stdin or run_options.tty)` → 送 chart `stdin=true`＋`tty=true`（chart values 21–22 行獨立設定；`mode: interactive` 等價映射）；`replicas=1`；不補 80；不送 autoscaling。
- `routers/streams.py`：attach 授權由「只允許 mode=interactive」放寬為「interactive **或** stdin/tty」；400 訊息同步更新。

chart（`hwyuan-gitops/charts/generic-app`）：
- `templates/hpa.yaml` 第 2 行收緊：`{{- if and .Values.autoscaling.enabled (eq .Values.mode "service") (not .Values.stdin) (not .Values.tty) }}` — 修掉「interactive/keep-tty 也產生 HPA → HPA 蓋掉固定 1 副本」的問題（helm template 驗證：stdin=true＋autoscaling.enabled=true → 无 HPA；mode=service＋autoscaling → HPA 正常）。
- `deployment.yaml`／`_helpers.tpl` 原本已支援 stdin/tty/command/args/env，無需改。

### 2c. deploy_stalled audit 帶 pod 實際狀態
- `k8s_app_ops.py`：新增純函式 `pod_diagnostics(pods, app)`（phase／waiting reason＋message／lastState exit code＋reason／restarts／排程失敗訊息）；`AppOps` Protocol／`MockAppOps`（回空）／`KubectlAppOps` 各加 `app_pod_diagnostics`。
- `jobs/app_deploy_sync.py`：新增 `_pod_diagnostics(app)`（lazy import；`implements_real_ops=False` 或任何例外回空列表，不中斷狀態回寫）；`_note_stalled` 的 audit detail 現在帶 pod 診斷（CrashLoopBackOff／exit code／restarts／Pending reason 等）。
- `pod_diagnostics` 修正：exit code 改讀 `lastState.terminated`（CrashLoop 場景結束碼記在 lastState，当前 state 是 waiting）。

### 2d. terminal 錯誤訊息分流
- `k8s_exec_real.py`：
  - `PodInfo` 新增 `waiting_reason`（`_list_pods` 從 container_statuses 抽取）。
  - 新增 `match_app_pods(pods, app)`（不限 phase；app-id label → name → instance label 三層匹配）。
  - 新增 `PodNotReadyError`：pod 存在但非 Running → 帶各 pod 的 phase＋waiting reason 摘要（Pending＝在等排程/資源；CrashLoopBackOff＝容器反复 crashes）。
  - `open_session`：無任何候選 pod → `PodNotFoundError`（404）；有候選但無 Running → `PodNotReadyError`。
- `routers/streams.py`：attach 端點 `PodNotReadyError` → **409**（不再是 PodNotFound 404）；terminal websocket 既有邏輯會把錯誤訊息回前端。

## 3. 測試

- 新增 `backend/tests/test_workpkg_cw1.py`（helm parameters command/args/env/stdin/tty/replicas/不補80/不送autoscaling、pod_diagnostics 各場景、PodNotReadyError 分流、match_app_pods、KubectlAppOps/MockAppOps diagnostics）。
- 更新 `tests/test_docker_run.py`、`tests/test_apps.py`：run_options 期望值補 stdin/tty/args 新欄位。
- **後端全量：981 passed**（`.venv/bin/python -m pytest tests/`）。
- 前端：`npx tsc --noEmit` 通過；`npm run build` 通過。
- chart：helm template 驗證（stdin/tty/command/env 渲染、HPA 抑制與正常两种路徑）。

## 4. 部署

- backend image `cw1-20261218`（digest `sha256:872f1129...`）已 buildx linux/amd64 build＋push ECR。
- **部署路徑教訓**：`hwyuan-portal` ns 的 backend/frontend deploy 由 ArgoCD app `platform-portal`（repo `hwyuan-gitops`，path `platform/portal`，**selfHeal: true**）管理 — 直接 `kubectl set image` 會被 ArgoCD 退回 Git 狀態。正确做法：改 `platform/portal/backend.yaml` 的 image digest → commit push → ArgoCD sync。
- frontend：`scripts/build-frontend.sh`（buildx amd64 → ECR push → kubectl set image digest → rollout → / smoke）。注意 frontend deploy 是否同受 ArgoCD 管理（本次 frontend deploy 0/1，image `ch1-20261217` 為他人推送，未在本包重推）。

## 5. 遗留／已知限制

- ubuntu app 本身仍無法排程（集群 KVM 節點資源不足）— 屬集群容量問題，非本包程式可解；deploy_stalled audit 現在會把 FailedScheduling 詳情寫進狀態。
- Kyverno `shared-pool-mutate-cel` mutation 未套用（PolicyViolation）— 待查是否影響 nodeSelector/toleration 注入。
- 前端 `lib/api.ts` 的 `ApiApp.mode` union 仍含 `'interactive'`（後端 AppMode enum 保留，向後相容）。
- `streams.py` module docstring 仍寫「只允許 interactive」，未同步（行為已放寬為 interactive 或 stdin/tty）。