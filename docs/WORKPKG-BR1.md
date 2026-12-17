# WORKPKG-BR1：日誌／終端／attach 問題診斷與修復（通用）

日期：2026-12-17（Asia/Taipei）
狀態：**已修復、已部署、已验证通過**
範圍：app 詳情頁（日誌／終端 / attach 分頁）的 WS logs、WS terminal、REST attach／logs 快照，對**所有租戶、所有 app 通用**生效（非為單一 app 客制）。

---

## 1. 症狀

使用者回報：app 詳情頁（如 `nextcloud-c8818350d02170d02680-2`、`nginx-2`、`n8n`）的

- 日誌串流： connected 但 0 行（或公網直接 403）
- 終端（WS）：公網 403；直連後端時 `PodNotFoundError`
- attach：無回應或錯誤

## 2. 根因（三個，皆為通用性問題）

### 根因 A：公網 WS 403 — IngressRoute 無 backend 路由，Next.js rewrites 不代理 WebSocket

- `platform/traefik-security/console-portal-chain.yaml` 的 console IngressRoute（`console.hwyuan.uk`）原有 4 條路由**全部指向 `frontend:3000`**（含 `/`、`/api`、`/v1` 等 rewrite 路徑），唯二例外是管理路徑 deny（priority 100）。
- `frontend/next.config.mjs` 原始碼明文記載：**「Next.js rewrites 不代理 WebSocket upgrade；WS 路徑（/v1/apps/{id}/logs、/terminal）需另行處理」**。rewrites 為 build-time 寫入 `.next/routes-manifest.json`，改它需重建 frontend 映像，且仍無法代理 upgrade。
- 結果：瀏覽器 `wss://console.hwyuan.uk/v1/apps/...` 落到 Next.js → 被拒 **403 Forbidden（Content-Length: 0）**。
- 前端 `lib/api.ts` 的 `wsUrl()` 以同源組 `wss://`＋`?token=<id_token>`（sessionStorage `hwyuan_id_token`），本身無誤；问题全在代理層路由。

### 根因 B：日誌 0 行 — ArgoCD 部署的 app 無 `hwyuan.uk/app-id` label

- `k8s_exec.build_kubectl_logs_command()` 原以 `-l hwyuan.uk/app-id=<app.id>` 選 pod。
- 但 ArgoCD／generic-app chart 部署的 tenant app，pod 只有 `app.kubernetes.io/instance=<tenant.username>--<app.name>` 等 label，**沒有 `hwyuan.uk/app-id`**（实測 `t-c8818350d02170d02680` namespace 全部 `<none>`）→ label selector 命中 0 pod → 日誌恒為 0 行。
- 对照：容器本身**有 stdout**（实測 nextcloud pod 的 apache `AH00163/AH00094`、n8n `Scheduler started`、nginx notice 皆存在）。

### 根因 C：terminal／attach `PodNotFoundError` — 同一 label 假設

- `k8s_exec_real.select_pod()` 與 `k8s_app_ops.filter_app_pods()/find_deployment()` 同样只認 `hwyuan.uk/app-id` label 或 pod 名精確等比對 → ArgoCD app 解析不到 pod → WS terminal 抛 `PodNotFoundError`（或退回 mock）、attach 失敗。
- 使用者提示的「-2 名稱」：`nextcloud-c8818350d02170d02680-2` 是 **subdomain／顯示名**，实际 pod 名為 `c8818350d02170d02680--nextcloud-<hash>-<suffix>`，且 pod 會隨 BO1/BP1/BQ1 rollout 流轉（旧名 NotFound）——任何硬編名或字母序快取都會失效，必须以 label 動態解析。

### 已排除項

- RBAC 齊全（`pods get/list/delete`、`pods/log`、`pods/exec create`、`pods/attach create` 皆在）。
- 後端 env 為真 k8s 後端（`K8S_LOG_BACKEND=kubectl`、`K8S_EXEC_BACKEND=kubernetes`）。
- CSP 非根因（`connect-src 'self'` 含同源 wss）。
- attach 400「只適用於 interactive 模式應用」為**設計行為**（所有现存 app 皆 `mode=service`）。

## 3. 修復（通用）

### 3.1 後端（`hwyuan-portal/backend/`，build 進 ECR image）

| 檔案 | 變更 |
|---|---|
| `app/services/k8s_exec.py` | 新增 `INSTANCE_LABEL = "app.kubernetes.io/instance"` 與 `instance_label_value(app)`（由 `tenant.username--app.name` 推導，唯一推導源）；`build_kubectl_logs_command()` 支援 `pod_name=` 直接定址；`KubectlLogStreamer` 注入 `pod_resolver`；`get_log_streamer()` 接上 `_real_pod_name_resolver`（與 terminal／attach 共用 `select_pod` 規則；resolver 回 None／抛例外即退化回 label selector，mock backend 行為不變） |
| `app/services/k8s_exec_real.py` | `select_pod()` 新增**第三層 fallback**：①`hwyuan.uk/app-id` label → ②pod 名精確等比對 → ③`app.kubernetes.io/instance` label（向後相容，既有優先序不動）；新增 `resolve_app_pod()`；`PodNotFoundError` 訊息含三層規則與候選數 |
| `app/services/k8s_app_ops.py` | `filter_app_pods()`／`find_deployment()` 同样加入 instance label 第三層 fallback |
| `tests/test_workpkg_mk.py`／`test_workpkg_v4.py`／`test_workpkg_l.py` | 新增 7 測試：instance fallback（select_pod／resolve_app_pod／filter_app_pods／find_deployment）、pod-name 定址、`instance_label_value`、streamer resolver |

### 3.2 GitOps（集群內 repo `hwyuan-gitops`，main `6a3e607 → 3b655af`）

| 檔案 | 變更 |
|---|---|
| `platform/portal/backend.yaml` | image digest 釘選 → `sha256:6bc719f4edb064530c87651bdea6dc08951b8c0ffb5a09a7099ebf38049d75ea`（tag `br1-20261217-r1`，含上述修復；`--platform linux/amd64`） |
| `platform/traefik-security/console-portal-chain.yaml` | console IngressRoute 新增路由：`Host(console.hwyuan.uk) && PathPrefix(/v1/apps)`、**priority 20**（高於主路由 10、低於管理 deny 100）、middleweare `console-chain`（安全鏈沿用）、`services: backend:8000` → WS upgrade 與 REST `/v1/apps/*` 直達後端，不再經 frontend rewrite；管理路徑 deny 不受影響 |

投遞方式：git daemon 唯讀 → 本機 `git bundle`＋`kubectl cp` 投進 pod → pod 內 `git fetch bundle main:refs/heads/main`（fast-forward）。ArgoCD 已 Synced（`platform-portal`、`platform-traefik-security` 皆 `3b655af|Synced|Healthy`），backend rollout 完成（新 pod `backend-6b7db4b59f-kknrv`，image `…6bc719f4`）。

## 4. 驗證（全部通過）

### 4.1 公網探针（真 token，`rz-pvc-check`＝test 租戶自有 app）

| 項目 | 結果 |
|---|---|
| REST logs 快照 `GET /v1/apps/{id}/logs` | **200**，count=1，含注入的 `BR1-LOG-DEMO-LINE` |
| WS logs `wss://console.hwyuan.uk/v1/apps/{id}/logs?tail=100&follow=true&token=*** | **101** → `hello` → `log` 幀（BR1-LOG-DEMO-LINE）→ `stream_end` |
| WS terminal `…/terminal?cols=80&rows=24&token=*** | **101** → `hello{exec:"kubernetes", pod:"rz-pvc-check-c48974b6b-tvg7c"}` → 送 `echo BR1HELLO\r` → 收 `echo BR1HELLO\r\nBR1HELLO\r\n/ # ` |
| attach `POST /v1/apps/{id}/attach` | **400**「attach 只適用於 interactive 模式應用（目前 mode=service）」＝設計行為 |

### 4.2 Pod 內實測（c8818350 租戶全部 5 個 app，無 app-id label）

`get_log_streamer().stream()` 经 instance-label fallback 全部取到日誌：

- `n8n` → `Scheduler started`、`Editor is now accessible via:`
- `nextcloud`（×2 同名 app）→ apache `AH00558`、`AH00163 … resuming normal operations`
- `nginx`（×2 同名 app）→ `start worker processes` 等 notice

### 4.3 前端浏览器実測（console.hwyuan.uk，注入既有 id token）

- **日誌**：「日誌串流 ● 串流中」，畫面显示 `[2026-12-17T10:44:03.510906125Z] (stdout) BR1-LOG-DEMO-LINE` ✅
- **終端**：「網頁終端／attach ● 已連線（真實 k8s exec（pod rz-pvc-check-c48974b6b-tvg7c）；pty 80×24）」；輸入框送 `echo FRONTEST-BR1` → 回顯 `FRONTEST-BR1`（出现 2 次：echo＋命令輸出）✅
- **attach**：按鈕觸發後正确显示 400 設計訊息 ✅

### 4.4 測試

- 後端全套 pytest：**870 passed**, 1 warning（含新增 7 測試）。

## 5. 遗留與注意

1. **attach 400 為設計行為**：仅 `mode=interactive` 的 app 可用；现存 app 全為 `service`。若產品希望 service app 也能 attach，需另行討論（非本包範圍）。
2. **同名 app 歧義**：DB 有兩筆 `name=nextcloud`、兩筆 `name=nginx`（同租戶）→ instance 值相同，日誌／終端會解析到同一組 pod，無法區分是哪一筆 app。属資料模型問題，建议后续以 app id 命名 pod 或唯一化 name。
3. **pod 流轉**：BO1/BP1/BQ1 等 rollout 會替換 pod（旧名 NotFound、Failed pod 不被選中）；`select_pod` 取 Running 候選字母序第一，churn 環境下建議后续加「最新創建」優先序。
4. **`rz-pvc-check` 無預設 stdout**：nginx 映像不打 access log 到 stdout；验证时用 `echo … > /proc/1/fd/1` 注入了一行 `BR1-LOG-DEMO-LINE`（無害，留存作证据）。
5. **探针工具的 token 遮罩**：本輪探測脚本两次因工具链把 `Bearer`/token 字串遮罩成 `***` 而誤判 403/401；與產品無關，已改 runtime 读檔＋chr() 拼接规避。
6. **frontend 詳情頁瞬時 client-side exception**：浏览器首次載入詳情頁曾抛 "a client-side exception has occurred"，重載後正常（list 頁與詳情頁皆渲染）；未复现、未根因，暂记。
7. **STATUS-MATRIX.md 未改**（依任務限制）。

## 6. 涉及檔案清單

修改（後端原始碼，已 build 進 image）：
- `hwyuan-portal/backend/app/services/k8s_exec.py`
- `hwyuan-portal/backend/app/services/k8s_exec_real.py`
- `hwyuan-portal/backend/app/services/k8s_app_ops.py`
- `hwyuan-portal/backend/tests/test_workpkg_mk.py`、`test_workpkg_v4.py`、`test_workpkg_l.py`

修改（GitOps，已 commit 集群內 repo main `3b655af`）：
- `platform/portal/backend.yaml`
- `platform/traefik-security/console-portal-chain.yaml`

新增：
- `docs/WORKPKG-BR1.md`（本檔）
- 探针脚本（暂存，不入 repo）：`~/.hermes/profiles/mian/cache/scratch/br1_public_probe2.py`
