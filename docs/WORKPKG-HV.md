# 工作包 HV：1.33 叢集端真 JWT E2E 收尾（補 COGNITO_* env 後重跑）

> 執行日期：2026-12-16（Asia/Taipei）
> 範圍：可改 cluster；本包**未修改任何 deployment env**（COGNITO_* 已由 HD 補齊，見 §1.1），僅重跑 E2E 並新增本檔。未刪除或搬移任何檔案；未寫入任何金鑰或 token 值。
> 環境：`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`；ns `hwyuan-portal`；SRP 與 HTTP 測試使用 `lab/cognito-test/.venv`（pycognito／boto3／requests／websockets）；測試腳本存 Hermes scratch（不進 repo）。
> 全域規則：繁體中文臺灣用字；不寫金鑰；同一步驟失敗 3 次即停手。

## 一、結論

1. ✅ **COGNITO_* env 已由 HD 補齊，本包無需雙改**：接手時 `kubectl get deploy backend -n hwyuan-portal -o yaml` 已含 `COGNITO_ISSUER`／`COGNITO_JWKS_URI`／`COGNITO_CLIENT_ID`（值同 `lab/COGNITO-TEST.md` §6，非密鑰），連同既有 `APP_ENV=production`、`DATABASE_URL=sqlite:////tmp/dev.db`。backend pod 於 2026-12-16T08:23:21Z 重建完成（deployment generation 8），rollout status = successfully rolled out。WORKPKG-HD.md 尚未落地（文檔未寫），但 env 變更已生效。
2. ✅ **叢集端真 JWT E2E 重跑：8/8 全過**（GH §三.1 的阻塞已解除）：
   - `GET /v1/tenants/me`（真 Cognito AccessToken）→ **200**（驗收目標達成；租戶 `hde2e`、namespace `t-hde2e`、quota_apps=5）。
   - `GET /v1/apps` → 200；`POST /v1/apps`（name `hve2eapp`、image `nginx:alpine`）→ 201。
   - **SSE `GET /v1/events/stream` → 200**，`content-type: text/event-stream; charset=utf-8`，約 20.6 秒收到 `: heartbeat`（叢集心跳間隔比 GH 本機測試的 `SSE_HEARTBEAT_SECONDS=1` 長，屬正常預設）。
   - `GET /v1/usage/summary` → 200。
   - 負向控制：無 token → 401「缺少bearer token」；壞 token → 401「JWT 驗證失敗: Not enough segments」。
3. ✅ **GH 發現的 WS 帶 token 缺陷（GH §三.2）在新 image 已修復**：目前部署 image digest `sha256:d71682ff…3ac3d76`（GH 測試時為 `sha256:95bac715…4a323f`）。叢集端實測 `WS /v1/apps/{id}/logs?tail=1&follow=false` 帶 `Authorization: Bearer <AccessToken>` **握手成功**，收到 `{"type":"hello","app_id":"…"}`。GH 所述「production WS 必 403」不再成立。
4. ℹ️ **租戶為 HD 先前 E2E 所建**：`GET /v1/tenants/me` 直接 200（`hde2e`，created_at 2026-12-16T08:24:10Z，早於本包執行），故未走 first-login `POST /v1/tenants` 分支；本包另建 app `hve2eapp` 用於 SSE／WS 測試。
5. ℹ️ **測試使用者密碼已再輪替**：SRP 前以 `admin-set-user-password --permanent` 重設 `test@example.com` 密碼（隨機產生、未留存、未寫入任何檔案）；與 GH §三.4 一致，屬可重複流程。

## 二、證據

### 2.1 叢集狀態（接手時即已就緒，本包未改）

| 項目 | 值 |
|---|---|
| backend deployment env | `APP_ENV=production`、`DATABASE_URL=sqlite:////tmp/dev.db`、`COGNITO_ISSUER=https://cognito-idp.us-west-2.amazonaws.com/us-west-2_XAPWZNwj1`、`COGNITO_JWKS_URI=…/.well-known/jwks.json`、`COGNITO_CLIENT_ID=43imsqu445q9202lagpnidgnu1` |
| backend image | `…hwyuan-portal-backend@sha256:d71682fff4ed11804a72e3519a3c161eaceb988a75cb7e7fa31fb33c53ac3d76` |
| backend pod | `backend-54d9cdb57c-vqm4v` Running 1/1，startTime 2026-12-16T08:23:21Z |
| rollout | `deployment "backend" successfully rolled out`；generation 8 |
| 探測路徑 | `kubectl port-forward -n hwyuan-portal svc/backend 18000:8000`（測試後已關閉） |

### 2.2 真 JWT E2E 結果（`hv_e2e.py`，token 僅存記憶體）

| # | 請求（帶真 Cognito AccessToken，除另有註記） | 結果 |
|---|---|---|
| 1 | `GET /health` | 200 `{"status":"ok","version":"0.1.0"}` |
| 2 | `GET /v1/tenants/me`（無 token） | 401 `缺少bearer token` ✅負向 |
| 3 | `GET /v1/tenants/me`（`Bearer zz-bad-jwt`） | 401 `JWT 驗證失敗: Not enough segments` ✅負向 |
| 4 | **`GET /v1/tenants/me`（真 JWT）** | **200**：`id=253b88af…`、`username=hde2e`、`namespace=t-hde2e`、`trust_level=new`、`quota_apps=5`、`quota_cpu=2000`、`quota_memory_mb=2048` |
| 5 | `GET /v1/apps` | 200（清單含 HD 先前的 `hde2eapp`／`nginx:latest`） |
| 6 | `POST /v1/apps`（`hve2eapp`／`nginx:alpine`） | 201（回傳 app id `7a17df49…`） |
| 7 | **SSE `GET /v1/events/stream`** | **200**；`content-type: text/event-stream; charset=utf-8`；20.6s 收到首個 `: heartbeat` |
| 8 | `GET /v1/usage/summary` | 200（`tenant_id`、`period_start=2026-12-01`、`period_end=2026-12-16T08:29:21Z` 等欄位齊全） |

SUMMARY：**8/8 passed**。SRP 中繼資訊：`admin-set-user-password: OK`、`SRP OK; TokenType=Bearer ExpiresIn=3600`。

### 2.3 WS 帶 token 複測（GH 缺陷回归）

| 請求 | 結果 |
|---|---|
| `WS /v1/apps/77d643f7…/logs?tail=1&follow=false`，header `Authorization: Bearer <AccessToken>` | **握手成功**；首帧 `{"type":"hello","app_id":"77d643f71c694008a4ffa70df1bbb12d"}` |

→ GH §2.5.1／§三.2 所述 `_authorize()` 未讀 Bearer 的缺陷，在當前 image（`d71682ff…`）已不存在。

### 2.4 重現方式（摘要）

```text
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl port-forward -n hwyuan-portal svc/backend 18000:8000 --address 127.0.0.1
# SRP 取 token（random 永久密碼重設後 SRP；token 不落地）
lab/cognito-test/.venv/bin/python <scratch>/hv_e2e.py   # 8 測項＋負向控制
# WS：websockets.connect(..., additional_headers={"Authorization": "Bearer <token>"})
```

## 三、未解決事項

1. **WORKPKG-HD.md 未落地**：env 已生效但 HD 文檔尚不存在（`docs/` 僅有 HC／HF／HH／HK／HL）；建议 HD 補寫或在下一工作包補記，避免追溯困難。
2. **SSE 心跳間隔未確認預設值**：叢集實測首個 heartbeat 於 ~20.6s，推測預設 `SSE_HEARTBEAT_SECONDS` 約 15–20s；未在 deployment 看到該 env，確切值需看 code 預設（非阻塞）。
3. **terminal WS 未複測**：本包僅回归 logs WS（hello 帧）；terminal WS 帶 token 行為未測（GH 缺陷同源 `_authorize()`，logs 既已修復，terminal 大概率同修，但未经實測）。
4. **叢集 DB 為 `sqlite:////tmp/dev.db`**：pod 重啟即丢資料（`/tmp` 非持久卷）；租戶／app 測試資料不長期保存。若需持久化屬另一部署工作包範圍。
5. **前端瀏覽器端完整鏈路未測**：login→SSE／WS 的 UI 端到端（`console.hwyuan.uk`）不在本包範圍；後端 API 層已全通。
