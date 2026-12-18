# WORKPKG-DD1 — app「app」deploy_stalled `pods:[]` 與 terminal `PodNotFoundError` 調查（2026-12-18）

> 包名：DD1（使用者口頭指派）。問題：tenant `c8818350d02170d02680` 的 app「app」
> （app-id `c7d630e5bed54237944ce44b8f01bd7f`，2026-12-17 19:54–19:55 UTC，即 12-18 03:54–03:55 CST）
> 出現 `app.deploy_stalled {pods: []}` 與兩次 `app.terminal.attach` 失敗
> （`PodNotFoundError: …候選 1 個`）。姊妹包 DC1 處理 19:42–19:44 的 `app.image_unavailable`，不重疊。
> 鐵律：本檔不含任何金鑰／token／密碼值；調查全程唯讀，未刪任何用戶資源。

## 結論（TL;DR）

兩個症狀同一根因：**VAP `tenant-image-source` 拒絕 tenant 自建映像的 pod 建立**——
映像 repo 路徑 `tenants/t-<id>/`（來自 `Tenant.namespace`）與政策期望的
`tenants/<id>/`（來自 ns label `platform.hwyuan.uk/tenant`＝username，無 `t-` 前綴）不一致
→ ReplicaSet 持續 `ReplicaFailure=True/FailedCreate` → **app 的 pod 從未出現**。

- `deploy_stalled` 的 `pods: []` 是**忠實的**（不是查詢 bug、不是時序問題）：app pod 真的不存在。
- terminal `PodNotFoundError`（404）**分類正確**：CW1 的 `PodNotReadyError`→409 只覆蓋
  「pod 存在但非 Running」；本 case 是「符合應用的 pod 0 個」，404 是對的。
  真正問題是舊訊息「候選 1 個」算的是 **namespace 全部 pod**（當時是其他應用 nginx 的
  CrashLoop pod），誤導成「應用有 pod 只是非 Running」——已修（見下）。
- **不是容量問題**：KVM 滿是 CW1 的 ubuntu/gitea case（Pending/FailedScheduling）；
  本 case 的 pod 連建立都被准入擋下，根本沒走到排程。

## 時間線重建（audit DB ＋ 集群實測）

事件時間為 UTC（＋8 = CST）：

| 時刻（UTC） | 事件 | 證據 |
|---|---|---|
| 19:54:31 | `app.create {name: app, plan: shared-mini}` | audit DB |
| 19:54:33 | Deployment `c8818350d02170d02680--app` 建立 | `creationTimestamp` |
| 19:54:48 | `app.deploy_stalled {sync:Synced, health:Progressing, pods:[]}` | audit DB |
| 19:55:17／19 | 兩次 `app.terminal.attach` → `PodNotFoundError（候選 1 個）` | audit DB |

- 事件發生時線上 backend **已是 cw1-20261218**（digest `sha256:872f1129…`）：同 DB 裡
  19:41:34Z 已有 gitea 的 `PodNotReadyError`（pod 存在但 Pending）記錄，證明 CW1 的 409 分流在作用。
- 當時 namespace 內唯一 pod：`c8818350d02170d02680--nginx-6f8876d754-sxgtn`
  （CrashLoopBackOff、19 restarts）→ 被舊訊息算成「候選 1 個」。
- 現況（03:56 CST 調查時）：deploy 0/1、RS `--app-7d54d76bdc` DESIRED 1/CURRENT 0、
  **沒有任何 app pod**；同 tenant 的 hw1 app 同因 FailedCreate（19:47:50Z 也是 `pods:[]`）。

## 根因鏈（證據逐條）

1. **RS 事件原文**（×8，pod 後綴 4xhqw/wbb2s/t8vh2/95ww2/7qd7m/zkz59/jg864/vzsph）：
   `Error creating: pods "c8818350d02170d02680--app-7d54d76bdc-4xhqw" is forbidden:
   ValidatingAdmissionPolicy 'tenant-image-source' with binding 'tenant-image-source'
   denied request: 映像必須來自平台快取或自己租戶的 repo，且以 digest 參照`
2. **VAP 表達式**（`kubectl get vap tenant-image-source -o yaml`，failurePolicy Fail）：
   允許 `^<ecrHost>/(docker-hub|ghcr|quay|…)/[^@]+@sha256:<64hex>$`（平台快取）或
   `^<ecrHost>/tenants/<tenant>/[^@]+@sha256:<64hex>$`；`<tenant>` 取
   `namespaceObject.metadata.labels['platform.hwyuan.uk/tenant']`＝`c8818350d02170d02680`（username）。
3. **實際映像**：`<ecrHost>/tenants/t-c8818350d02170d02680/app@sha256:2b62b88e…`
   ——build 路徑用 `Tenant.namespace`（`buildkit_executor._db_namespace_resolver` →
   `build_runner.image_repo_path`＝`{registry}/tenants/{tenant_namespace}/{image}`），
   而 `Tenant.namespace = f"t-{username}"`（`services/tenants.py:40`）。
4. `t-` 前綴不一致 → 第二個 regex 不匹配 → Deny → pod 從未建立 →
   `pods:[]`（忠實）＋ terminal `PodNotFoundError`（404，分類正確但訊息誤導）。
5. **旁證**：gitea／nginx 用 mirror 映像（`docker-hub/` 前綴，走 VAP 第一分支）→ pod 建得出來
   （gitea Pending 是排程容量、nginx 是容器 crash）；只有 tenant 自建映像（git build）被拒。
   即：**所有走 git build 的 tenant app 部署都會死在同一個 VAP**。

## 已修（程式碼＋測試，離線驗證通過）

| 檔 | 改動 |
|---|---|
| `backend/app/services/k8s_app_ops.py` | 新增 `app_workload_failure_reason(app, namespace)`（Protocol＋MockAppOps＋KubectlAppOps）：讀 Deployment 的 `ReplicaFailure` condition message（含准入拒絕原文）；best-effort，查詢失敗／不存在回 `None` |
| `backend/app/jobs/app_deploy_sync.py` | 新增 `_workload_failure()`；`_note_stalled` 在 `pods` 為空時補 `detail["workload_failure"]` 鍵 → 今後的 `deploy_stalled` audit 直接帶「為什麼沒有 pod」 |
| `backend/app/services/k8s_exec_real.py` | `PodNotFoundError` 訊息：「候選 {len(pods)} 個」→「符合本應用的候選 0 個；namespace 內另外的 N 個 pod 均不符本應用」（N=0 時「namespace 內沒有任何 pod」）；錯誤型別與 404/409 分流不變 |
| `backend/tests/test_workpkg_dd1.py` | **新增** 10 個測試：ReplicaFailure 解析／None 各情境／mock 記錄／audit 帶 workload_failure／有 pods 時不問／best-effort 例外／新訊息文字／空 namespace／CW1 409 分流不變 |

**驗證**：

- `.venv/bin/python -m pytest tests/` → **1001 passed**（含新增 10 個；無回歸）。
- **live 唯讀驗證**（真集群，`KUBECONFIG=lab/kubeconfig.yaml`）：
  - `app_workload_failure_reason(app, 't-c8818350d02170d02680')` →
    `FailedCreate: pods "c8818350d02170d02680--app-7d54d76bdc-4xhqw" is forbidden:
    ValidatingAdmissionPolicy 'tenant-image-source' … denied request: 映像必須來自平台快取或自己租戶的 repo，且以 digest 參照`
  - `app_pod_diagnostics(…)` → `[]`（印證 audit `pods:[]` 忠實）。
- **未部署**：線上 backend 仍是 cw1-20261218；上述修正需 build 新映像＋gitops 更新才生效
  （與 CW1 相同的部署路徑，屬平台動作，留給 owner 決策）。

## 未修的根因（平台級決策，DD1 不擅動准入政策）

命名慣例三處不一致，需選一種對齊：

- **(a) 建議**：build 推送路徑改用 `tenants/<username>/`（改 `_db_namespace_resolver`／
  `image_repo_path` 的來源，username 而非 namespace）——與 VAP 現狀對齊、單一改動點、
  不動准入政策；代價：既有 `tenants/t-<id>/` repo 裡的映像變孤兒（可重 build）。
- (b) VAP 表達式放寬：同時接受 `tenants/<namespace 物件名>/`（＝`t-<username>`）——
  動的是安全政策，需 security review。
- (c) ns label 改成 `t-<username>`——影響所有依賴 `platform.hwyuan.uk/tenant` 的政策／查詢，風險最大。

注意：即使准入修好，此 app（requests cpu 500m）仍可能撞 KVM 容量（CW1 §1：ubuntu/gitea
Pending/FailedScheduling、2 台 KVM 節點 CPU 已 58%/83%）——那是另一層問題，需分開處理。

## 其他觀察（不處理、未刪任何東西）

- nginx pod 卡 **Terminating**（`FailedKillPod: stream terminated by RST_STREAM`／
  `DeadlineExceeded`，節點 ip-172-31-10-44）——需節點側清理（重試 kill／重開 kubelet 或節點），
  非本包範圍。
- Kyverno `shared-pool-mutate-cel` `PolicyViolation: mutation is not applied` 警告出現在
  deploy/RS 事件——未確認是否疊加阻斷因素（目前硬阻斷只有 VAP）。
- svc `c8818350d02170d02680--nextcloud`（13m）與 deploy `--app` 名稱不一致——plan
  shared-mini 對應 nextcloud 映像的殘留 svc？未確認。

## 回報（三段）

- **做了什麼**：重建 19:54–19:55 UTC 事件時間線（audit DB＋集群）；定位雙症狀共同根因
  （VAP `tenant-image-source` 拒 `tenants/t-<id>/` 自建映像 → FailedCreate → 0 pod）；
  確認 `pods:[]` 忠實、404 分類正確、CW1 409 不覆蓋此 case（設計如此）；修誤導訊息＋
  audit 補 `workload_failure`；live 唯讀驗證新 helper。
- **改了哪些檔**：`backend/app/services/k8s_app_ops.py`、`backend/app/jobs/app_deploy_sync.py`、
  `backend/app/services/k8s_exec_real.py`、`backend/tests/test_workpkg_dd1.py`（新）、本檔。
- **是否通過驗證**：pytest 全 suite 1001 passed；live 集群唯讀驗證輸出如上文（正確帶出
  VAP 拒絕原文）。程式碼修正未部署（需新 backend 映像，留 owner 決策）。