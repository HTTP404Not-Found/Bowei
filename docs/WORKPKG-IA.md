# 工作包 IA：1.40 日誌／終端／attach 收尾（WS 修正後集群驗證＋DoD 盤點）

> 執行日期：2026-12-16（Asia/Taipei）
> 承接：`docs/WORKPKG-HD.md`（WS Bearer 認證已修、`COGNITO_*` env 已補、帶真 JWT E2E 全過）。
> 範圍：**唯讀驗證＋本檔**。未修改 backend／frontend 原始碼、未改 deploy manifest；僅在集群建立測試用租戶／app／Cognito 測試使用者（可隨 pod 重建或手動清理），並新增本檔。未刪除或搬移任何檔案。測試腳本與結果保存在 Hermes scratch 目錄（`ia_e2e.py`、`ia_cross.py`，不進 repo）。全程未寫入任何金鑰或 token 值；SRP 取 token 僅存在測試程序記憶體，未輸出、未落地。
> 環境：`hwyuan-portal/backend` `.venv`（Python 3.14）＋scratch `ia-venv`（pycognito／boto3／websockets／httpx）；`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`；`AWS_PROFILE=hwyuan`、`us-west-2`；ns `hwyuan-portal`；集群存取走 `kubectl port-forward svc/backend 18000:8000`（測試後已關閉）。
> 全域規則：繁體中文臺灣用字；不寫金鑰；同一步驟失敗 3 次即停手。

## 一、結論

1. ✅ **WS 認證修正已在集群生效**：HD 修的 `_bearer_from_websocket()`（`Authorization: Bearer` 標頭優先、`?token=` query 次之）在集群 production 模式下，帶真 Cognito JWT 之日誌／終端 WS **握手成功**，不再被拒。GH 缺陷（production 下 WS 必 403）已消除。
2. ✅ **日誌（logs）集群端全通**：REST 快照 `GET /v1/apps/{id}/logs` 帶 Bearer → **200**（`count=2`）；WS 串流 `?token=` 與 `Authorization` 標頭兩種 → 完整協定 `hello → log×2 → stream_end(eof)`。
3. ✅ **終端（terminal）集群端全通**：WS 帶 `?token=` → `hello(pty 80×24) → stdin(echo whoami) → output → resize(100×30) → resized → close → closed(client)`，完整往返協定正確。
4. ✅ **attach 端點授權／稽核／501 明示皆如設計**：service 模式 → **400**（非 interactive 不允許）；interactive 模式 → **501**（detail 明示「真實 k8s exec/attach 尚未接線」）；無 token／壞 token → **401**；app 不存在 → **404**。attach 意圖與終端 attach 均寫入 `audit_logs`（實測見 §2.4）。
5. ✅ **租戶隔離在集群端實測成立**：第二租戶（新 Cognito 使用者）連**自己**的 app WS → 接受（`hello`）；連**他租戶**的 app 日誌／終端 WS → 握手 **HTTP 403** 拒絕；他租戶 REST 日誌／attach → **404**。跨租戶無法讀取或_attach_。
6. ✅ **前端 `wsUrl()` token 邏輯已上線**：`console.hwyuan.uk` 回 200；production bundle（chunk `469-ce48cfe5c7015d4f.js`）實測含 `token=`＋`encodeURIComponent`＋`?`/`&` 分隔符附加邏輯，與 `frontend/lib/api.ts` `wsUrl()` 原始碼一致。
7. ✅ **測試基線**：streams 相關（`test_streams`＋`test_workpkg_hd`＋`test_workpkg_ak`＋`test_workpkg_l`）**60 passed**；全量 pytest **358 passed、1 failed**——該 failure 為 `test_workpkg_gc.py::test_real_chart_render_uses_injected_api_group`（GC 包 tenant chart 渲染），**與 1.40／streams 無關、屬既有**（見 §三）。
8. ⚠️ **1.40 尚餘兩項真實實作缺口（非本包範圍，列交接）**：① 真實 k8s exec／SPDY attach 未接線（attach 回 501、terminal 為 mock echo）；② 集群日誌後端目前為 **mock**（`K8S_LOG_BACKEND` 未設、映像無 `kubectl` 二進位），`KubectlLogStreamer` 路徑存在但未在集群啟用。兩項屬程式碼實作＋映像／RBAC 調整，超出本包「唯讀驗證＋文件」範圍。

## 二、證據

### 2.1 集群對象（驗證時點）

| 項目 | 值 |
|---|---|
| backend pod | `backend-54d9cdb57c-vqm4v` Running 1/1（node `ip-172-31-30-184`） |
| backend image | `…/hwyuan-portal-backend@sha256:d71682fff4ed…`（HD 之 v5，含 WS 修正＋`COPY data`） |
| backend env（實際） | `APP_ENV=production`、`DATABASE_URL`、`COGNITO_ISSUER`、`COGNITO_JWKS_URI`、`COGNITO_CLIENT_ID`（**無 `K8S_LOG_BACKEND`** → 日誌後端 mock） |
| 映像內 `kubectl` | 無（`which kubectl` → 空；`KubectlLogStreamer` 無法在集群直接跑） |
| frontend pod | `frontend-86855d99c9-4nzc6` Running 1/1 |
| frontend image | `…/hwyuan-portal-frontend@sha256:655ecc8be5ba…`（HD 之 v5，含 `wsUrl()` token 邏輯） |
| Cognito 租戶池 | `us-west-2_XAPWZNwj1`（`hwyuan-tenants`）；client `43imsqu445q9202lagpnidgnu1` |
| 主測試使用者 | `test@example.com`（sub `28e123b0-…`，租戶 `hde2e`） |
| 跨租戶測試使用者 | `ia-xtenant@example.com`（sub `8851c380-…`，租戶 `iaxtenant`，本包新設） |

### 2.2 集群端帶真 JWT E2E（`ia_e2e.py`，port-forward 127.0.0.1:18000）

SRP 登入取真 AccessToken（僅記憶體）→ 帶 Bearer 實測：

| 請求 | 實測結果 |
|---|---|
| `GET /v1/tenants/me`（Bearer） | **200** |
| `GET /v1/apps`（Bearer） | **200** |
| `POST /v1/apps`（mode=interactive） | **201** |
| `GET /v1/apps/{id}/logs?tail=2`（Bearer，REST 快照） | **200**、`count=2` |
| `POST /v1/apps/{service_id}/attach`（Bearer） | **400**「attach 只適用於 interactive 模式應用（目前 mode=service）」 |
| `POST /v1/apps/{interactive_id}/attach?command=sh`（Bearer） | **501**、detail 含「真實 k8s exec/attach 尚未接線」 |
| `POST …/attach` 無 token | **401** |
| `POST …/attach` 壞 token | **401** |
| `POST /v1/apps/does-not-exist/attach`（Bearer） | **404** |
| WS `…/logs?follow=false&tail=2&token=<JWT>` | **握手成功**：`hello → log → log → stream_end` |
| WS `…/logs`（`Authorization: Bearer` 標頭） | **握手成功**：`hello → log → log → stream_end` |
| WS `…/terminal?cols=80&rows=24&token=<JWT>` | **握手成功**：`hello(pty 80×24)` → `output`(`[mock] echo: whoami`) → `resized(100×30)` → `closed(client)` |
| WS `…/logs` 無 credential | **握手被拒 HTTP 403** |
| WS `…/logs` 壞 token | **握手被拒 HTTP 403** |
| WS `…/logs` app 不存在 | **握手被拒 HTTP 403** |

腳本最終判定：**IA_ALL_OK**（exit 0）。

### 2.3 集群端跨租戶隔離（`ia_cross.py`）

新設第二租戶 `iaxtenant`（Cognito `ia-xtenant@example.com`）→ 建自己的 app → 交叉存取第一租戶（`hde2e`）的 app `77d643f7…`：

| 請求 | 實測結果 |
|---|---|
| user2 → 自己 app WS logs | **接受**（`hello`） |
| user2 → 他租戶 app WS logs | **握手被拒 HTTP 403** |
| user2 → 他租戶 app WS terminal | **握手被拒 HTTP 403** |
| user2 → 他租戶 REST `GET …/logs` | **404** |
| user2 → 他租戶 `POST …/attach` | **404** |

腳本最終判定：**CROSS_TENANT_OK**（exit 0）。

### 2.4 稽核（audit_logs，集群 pod 內 SQLite 實查）

| action | 筆數 | 最新 detail 範例 |
|---|---|---|
| `app.attach` | 1 | `{"container": null, "command": ["sh"], "implemented": false}`（2026-12-16 08:49 UTC） |
| `app.terminal.attach` | 3 | `{"cols": 80, "rows": 24, "mock": true}`（2026-12-16 08:49 UTC） |

→ attach 意圖與終端 attach 均如 `streams.py` 設計寫入稽核（即使 attach 尚未真實接線，`implemented:false` 亦記錄）。

### 2.5 前端 production bundle（`console.hwyuan.uk`）

- `GET https://console.hwyuan.uk/` → **200**。
- chunk `469-ce48cfe5c7015d4f.js` 實測含 `wsUrl()` token 附加邏輯（反混合後）：
  `…let o=n.includes("?")?"&":"?";return "".concat(n).concat(o,"token=").concat(encodeURIComponent(e))…`
  與 `frontend/lib/api.ts` `wsUrl()`（`sep = base.includes('?') ? '&' : '?'`＋`encodeURIComponent(token)`）一致。
- `localStorage('hwyuan_id_token')` 讀取邏輯亦在 bundle（chunk `page-f430f42258b24cbd.js`）。

### 2.6 測試

| 測試 | 結果 |
|---|---|
| `pytest tests/test_streams.py tests/test_workpkg_hd.py tests/test_workpkg_ak.py tests/test_workpkg_l.py -q` | **60 passed**（1 warning） |
| `pytest -q`（全量） | **358 passed、1 failed**（failure 見 §三，屬 GC 包、與 1.40 無關） |

### 2.7 重現方式（摘要）

```text
# 集群存取（唯讀驗證＋建測試租戶/app）
KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml \
  kubectl port-forward -n hwyuan-portal svc/backend 18000:8000
# E2E（SRP 取 token 僅記憶體；不落地）
scratch/ia-venv/bin/python scratch/ia_e2e.py            # → IA_ALL_OK
# 跨租戶隔離（需先以主使用者取第一租戶 app id）
scratch/ia-venv/bin/python scratch/ia_cross.py <first_tenant_app_id>   # → CROSS_TENANT_OK
# 稽核實查
kubectl exec -n hwyuan-portal deploy/backend -- python -c "import sqlite3; \
  print(sqlite3.connect('/tmp/dev.db').execute(\
  \"select action,count(*) from audit_logs group by action\").fetchall())"
```

## 三、1.40 剩餘 DoD 缺口（交接，非本包範圍）

| # | 缺口 | 現況 | 建議落點 |
|---|---|---|---|
| 1 | **真實 k8s exec／SPDY attach** | `get_exec_client()` 回 `NotImplementedExecClient`；`POST …/attach` 授權後回 **501**、terminal 為 mock echo（無真實 PTY）。 | `app/services/k8s_exec.py` 實作 `pods/exec`（SPDY `v4.channel.k8s.io` 四通道）ExecClient；接線後 attach 改回 200、terminal 走真實 PTY。需集群 RBAC（`pods/exec` create）＋映像含 exec 能力。 |
| 2 | **集群真實日誌後端（kubectl）** | `K8S_LOG_BACKEND` 未設、映像無 `kubectl` → 集群日誌為 **mock**（協定正確、內容非真實 pod 日誌）。`KubectlLogStreamer`＋factory 已存在（工作包 L）且本機可測。 | 映像裝 `kubectl`（或改以 Python k8s client 直讀 `pods/log`）＋deployment 設 `K8S_LOG_BACKEND=kubectl`＋SA 給 `pods/log` get/list RBAC；router 協定不變。 |
| 3 | **WS close code 呈現**（承接 HD／GH） | 拒絕握手在 accept 前 close，client 端僅見 **HTTP 403**，看不到 4401／4403／4404。 | 要嘛改 accept 後再 close 以送出 code，要嘛前端／文件同步「403＝拒絕」語意（本包實測確認現行語意為 HTTP 403）。 |
| 4 | **`?token=` 進存取 log**（承接 HD／GH） | query token 方案下 token 值會進 uvicorn access log 的 path 欄位。 | reverse proxy 清除 WS 路徑 query log，或改 short-lived WS ticket（前端先以標頭換一次性 ticket）。 |

## 四、未解決事項

1. **`test_workpkg_gc.py::test_real_chart_render_uses_injected_api_group` 失敗**：全量 pytest 唯一 failure，屬 **GC 包 tenant chart** 渲染（`helm template` 輸出未含 `apiVersion: crd.projectcalico.org/v1`），**與 1.40／streams 完全無關、且為既有**（本包未改任何原始碼）。交還 GC／chart 包處理；不影響本包 1.40 驗證結論。
2. **集群日誌／終端為 mock 後端**：見 §三 #1／#2。本包已驗證「協定的正確性＋認證／授權／隔離／稽核」在集群成立；「真實 k8s 數據面」需後續實作包接線。
3. **測試殘留資源**：本包在集群建立租戶 `iaxtenant`、app `ia-x-app`／`ia-interactive` 及 Cognito 使用者 `ia-xtenant@example.com`（密碼隨機、未留存）。SQLite 為 pod 暫存（pod 重建即丟）；Cognito 使用者如需清理可 `aws cognito-idp admin-delete-user`。未刪除任何 repo 檔案。
4. **port-forward 已關閉**：驗證完成後已終止 `svc/backend 18000:8000` 轉發，未留常駐進程。