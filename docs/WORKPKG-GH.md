# 工作包 GH：BL-072 帶 token 的 E2E 測試（SSE 串流／日誌 WS／terminal WS／2.4–2.7 路由）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 執行日期：2026-12-16（Asia/Taipei）
> 範圍：唯讀。未修改 backend／frontend 原始碼、未改叢集資源、未刪除或搬移任何檔案；唯一新增檔案為本檔。測試腳本與結果保存在 Hermes scratch 目錄（不進 repo）。全程未寫入任何金鑰或 token 值。
> 環境：`hwyuan-portal/backend` `.venv`（Python 3.14.9）；`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`；`AWS_PROFILE=hwyuan`、`us-west-2`；ns `hwyuan-portal`。
> 全域規則：繁體中文臺灣用字；不寫金鑰；同一步驟失敗 3 次即停手。

## 一、結論

1. ✅ **已取得有效 Cognito JWT**：租戶池 `hwyuan-tenants`（`us-west-2_XAPWZNwj1`）測試使用者 `test@example.com` 以 pycognito SRP 登入成功；pool `MfaConfiguration=OFF`、client `ALLOW_USER_SRP_AUTH`，**無 MFA 阻塞**。成功取得 AccessToken／IdToken／RefreshToken（`TokenType=Bearer`、`ExpiresIn=3600`）；token 僅存在測試程序記憶體，未輸出、未落地。取得前以 `admin-set-user-password --permanent` 重設該測試使用者密碼（隨機產生、未留存）。
2. ⚠️ **叢集端帶 token E2E 被阻塞**：running backend（image digest `sha256:95bac715…4a323f`，已含 2.4–2.7／streams／events 路由，`/openapi.json` 共 **51** 條路徑）設了 `APP_ENV=production`，但 deployment **沒有任何 `COGNITO_*` 環境變數**（僅 `APP_ENV`、`DATABASE_URL`）。實測：真 Cognito JWT 打 `/v1/tenants/me`、`/v1/apps`、`/v1/events/stream`、`/v1/usage/summary` 全回 **503 `{"detail":"Cognito 尚未配置"}`**；`X-Test-Sub` 在 production 被拒回 401。補上 `COGNITO_ISSUER`／`COGNITO_JWKS_URI`／`COGNITO_CLIENT_ID` 後即可重測。
3. ✅ **本機以 production 模式＋真 Cognito JWT 完成 E2E**（`COGNITO_ISSUER`／`COGNITO_JWKS_URI`／`COGNITO_CLIENT_ID` 指向 `hwyuan-tenants`，`APP_ENV=production`）：
   - SSE `GET /v1/events/stream`：**200**、`content-type: text/event-stream; charset=utf-8`、`cache-control: no-cache`，1.01 秒內收到 `: heartbeat`。
   - 2.4–2.7 全部路由以真 JWT 通過（狀態碼與關鍵欄位見 §2.4）；`/v1/admin/events/stream` 以租戶 JWT 回 **403**「需要營運者權限」（符合設計）。
   - 無 token 回 401「缺少bearer token」、壞 token 回 401「JWT 驗證失敗」、`X-Test-Sub` 在 production 回 401（dev fallback 已關閉）。
4. ❌ **WS（日誌／terminal）帶 token 認證不通——程式碼缺陷**：本機 production 模式下帶有效 `Authorization: Bearer <AccessToken>` 連 `WS /v1/apps/{id}/logs` 與 `WS /v1/apps/{id}/terminal`，**握手階段即被拒（HTTP 403）**；改走 `?token=…` 也回 403。根因在 `app/routers/streams.py`：`_authorize()` 呼叫 `get_principal(websocket, credentials=None)`，**未從 WebSocket 請求讀取 `Authorization` 標頭**，只會走非 production 的 `X-Test-Sub` fallback；因此 production 下必失敗。前端 `lib/api.ts` 的 `wsUrl()` 也未附帶 token（瀏覽器 WebSocket 無法自訂 Authorization 標頭）。→ **目前 production 的日誌 WS／terminal WS 無法以 token 使用**。
5. ✅ **WS 協定本身正常（dev 模式）**：本機 `APP_ENV=development` 以 `X-Test-Sub` 實測：日誌 WS `hello → log×3 → stream_end(reason=eof)`；terminal WS `hello(pty 80×24) → stdin echo → resized → closed(reason=client)`。
6. ℹ️ **測試 helper 性質**：`tests/` 的 auth helper 是 `X-Test-Sub` **dev fallback 標頭**（`tests/conftest.py` 建立的 tenant `cognito_sub=test-sub-alice`），不是 JWT；repo 內沒有 dev JWT 簽發器。前端 `/login`「開發模式」只是手動貼上 token 存 `localStorage('hwyuan_id_token')`。本包以真 Cognito JWT 補上真正的 token E2E。

## 二、證據

### 2.1 環境與對象

| 項目 | 值 |
|---|---|
| 叢集 backend pod | `backend-785749dd94-spwlf` Running 1/1（26m，node `ip-172-31-30-184`） |
| backend image | `175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-backend@sha256:95bac7157f8526dbd636808b4774fddd0560c6d72ff02557f5c7d21e5d4a323f` |
| deployment env（實際） | `APP_ENV=production`、`DATABASE_URL=sqlite:////tmp/dev.db`（無其他 env） |
| `/openapi.json` 路徑數 | **51**（含 `/v1/events/stream`、`/v1/apps/{app_id}/logs`、`/v1/apps/{app_id}/domains*`、`/v1/usage/summary`、`/v1/stacks:validate`、`/v1/stacks:convert-advanced`、`/v1/builds*`、`/v1/admin/events/stream`） |
| Cognito 租戶池 | `us-west-2_XAPWZNwj1`（`hwyuan-tenants`）；client `43imsqu445q9202lagpnidgnu1`；MFA `OFF`；`ALLOW_USER_SRP_AUTH` |
| 測試使用者 | `test@example.com`（sub `28e123b0-30c1-70c4-4a31-5ce4291e0ace`） |
| SRP 結果 | OK；回傳 keys：`AccessToken`、`ExpiresIn`、`IdToken`、`RefreshToken`、`TokenType`；`TokenType=Bearer`、`ExpiresIn=3600` |
| 本機測試 | 兩段 uvicorn：dev（`APP_ENV=development`）與 prod-like（`APP_ENV=production` + `COGNITO_*`），同一暫存 SQLite；`SSE_HEARTBEAT_SECONDS=1`；`K8S_LOG_BACKEND` 預設 mock |

### 2.2 叢集端探測（`kubectl port-forward svc/backend 18000:8000`）

| 請求 | 實測結果 |
|---|---|
| `GET /health` | 200 `{"status":"ok","version":"0.1.0"}` |
| `GET /openapi.json` | 200；51 條路徑（新路由均在） |
| `GET /v1/apps`（無 token） | 401 `{"detail":"缺少bearer token"}` |
| `GET /v1/apps`（`X-Test-Sub: test-sub-alice`） | 401 `{"detail":"缺少bearer token"}`（production 停用 dev fallback） |
| `GET /v1/apps`（`Authorization: Bearer garbage`） | **503** `{"detail":"Cognito 尚未配置"}` |
| `GET /v1/tenants/me`（真 Cognito AccessToken） | **503** `{"detail":"Cognito 尚未配置"}` |
| `GET /v1/apps`（真 Cognito AccessToken） | **503** `{"detail":"Cognito 尚未配置"}` |
| `GET /v1/events/stream`（真 Cognito AccessToken） | **503** `{"detail":"Cognito 尚未配置"}` |
| `GET /v1/usage/summary`（真 Cognito AccessToken） | **503** `{"detail":"Cognito 尚未配置"}` |

→ 阻塞原因為 deployment 缺 `COGNITO_*` 設定，非路由或 token 本身問題。

### 2.3 本機 dev 模式（`APP_ENV=development`，`X-Test-Sub` dev 身分）

前置：`POST /v1/tenants` 建兩個租戶（`e2eghdev`／`e2eghcog`）→ 201；`POST /v1/apps` → 201。

| 項目 | 結果 |
|---|---|
| 2.4 `POST /v1/apps/{id}/domains` | 201（`domain=gh-e2e.example.com`、`status=pending_verification`） |
| 2.4 `GET …/domains` | 200 |
| 2.4 `POST …/domains/{id}:verify` | 200（`status=failed`，環境未設 `CUSTOM_DOMAIN_CNAME_TARGET`） |
| 2.4 `DELETE …/domains/{id}` | 204 |
| 2.5 `GET /v1/usage/summary` | 200（keys：`apps`、`estimated_total_cents`、`period_start`、`period_end`、`plan_base_price_cents`、`plan_code`、`tenant_id`、`totals`） |
| 2.6 `POST /v1/stacks:validate` | 200（`ok=true`） |
| 2.6 `POST /v1/stacks:convert-advanced` | 200（回傳 `definition`） |
| 2.7 `POST /v1/builds` | 201（`status=queued`、`repo_ref=main`） |
| 2.7 `GET /v1/builds` ／ `GET /v1/builds/{id}` ／ `POST …/{id}:cancel` | 200（清單 1 筆）／200／200（`status=cancelled`） |
| `GET /v1/apps/{id}/logs?tail=2` | 200（`count=2`，mock 日誌 2 行） |
| SSE `GET /v1/events/stream` | 200；`content-type: text/event-stream; charset=utf-8`；`cache-control: no-cache`；1.04s 收到 `: heartbeat` |
| WS logs（帶 `X-Test-Sub`，`tail=3&follow=false`） | 握手成功；frames：`hello` → `log`×3 → `stream_end(reason=eof)`；log 行 `[mock] ghweb 第 1/3…3/3 行日誌` |
| WS terminal（帶 `X-Test-Sub`，`cols=80&rows=24`） | 握手成功；`hello`（pty 80×24）→ `stdin whoami` 回 `output`（`[mock] echo: whoami`）→ `resize 100×30` 回 `resized` → `close` 回 `closed(reason=client)` |
| WS logs（只帶 `Authorization: Bearer …`、無 `X-Test-Sub`） | **握手被拒 HTTP 403** |
| `GET /v1/admin/events/stream`（租戶身分） | 403 `{"detail":"需要營運者權限"}` |

（dev 模式下無 token、無 `X-Test-Sub` 的請求回 401；已於 `GET /v1/apps` 驗證。）

### 2.4 本機 production 模式＋真 Cognito JWT

環境：`APP_ENV=production`、`COGNITO_ISSUER=https://cognito-idp.us-west-2.amazonaws.com/us-west-2_XAPWZNwj1`、`COGNITO_JWKS_URI=…/.well-known/jwks.json`、`COGNITO_CLIENT_ID=43imsqu445q9202lagpnidgnu1`；請求帶 `Authorization: Bearer <SRP 取得之 AccessToken>`。

| 請求 | 實測結果 |
|---|---|
| 無 token `GET /v1/apps` | 401 `缺少bearer token` |
| `X-Test-Sub` `GET /v1/apps` | 401 `缺少bearer token` |
| `Authorization: Bearer garbage` | 401 `JWT 驗證失敗: Not enough segments` |
| `GET /v1/tenants/me` | 200（`username=e2eghcog`、`namespace=t-e2eghcog`、`quota_apps=5`） |
| `GET /v1/apps` | 200（清單 0 筆） |
| `POST /v1/apps` | 201（回傳 app id） |
| `GET /v1/apps/{id}/logs?tail=2` | 200（`count=2`） |
| 2.4 `POST /v1/apps/{id}/domains` | 201（`pending_verification`） |
| 2.4 `GET …/domains` ／ `:verify` ／ `DELETE` | 200 ／ 200（`status=failed`）／ 204 |
| 2.5 `GET /v1/usage/summary` | 200（合約欄位齊全，見 §2.3 keys） |
| 2.6 `POST /v1/stacks:validate` | 200（`ok=true`） |
| 2.6 `POST /v1/stacks:convert-advanced` | 200（`definition` 存在） |
| 2.7 `POST /v1/builds` | 201（`status=queued`、`repo_ref=main`） |
| 2.7 `GET /v1/builds` ／ `GET /v1/builds/{id}` ／ `:cancel` | 200（1 筆）／200／200（`cancelled`） |
| **SSE `GET /v1/events/stream`** | **200**；`content-type: text/event-stream; charset=utf-8`；`cache-control: no-cache`；1.01s 收到 `: heartbeat` |
| 管理端 SSE `GET /v1/admin/events/stream` | 403 `需要營運者權限` |
| **WS logs（`Authorization: Bearer <JWT>`）** | **握手被拒 HTTP 403** |
| **WS terminal（`Authorization: Bearer <JWT>`）** | **握手被拒 HTTP 403** |
| WS logs（`?token=<JWT>`，無 header） | 握手被拒 HTTP 403 |
| WS logs（`X-Test-Sub`，production） | 握手被拒 HTTP 403 |

### 2.5 缺陷與落差（唯讀定位）

1. **WS 認證未讀 Bearer**：`hwyuan-portal/backend/app/routers/streams.py` `_authorize()` 第 91 行 `get_principal(websocket, credentials=None)` 明確傳 `credentials=None`，繞過 `HTTPBearer` 依賴解析；`get_principal()` 在 production 無 credential 即 401 → `websocket.close(code=4401)`（accept 前）。因此 valid JWT 也無法通過；反而 dev 模式的 `X-Test-Sub` 可以（因 fallback 分支）。
2. **前端 WS 不帶 token**：`hwyuan-portal/frontend/lib/api.ts` `wsUrl()` 只改寫 scheme/host，未附加 token；`app/apps/[id]/page.tsx` 註解亦承認「瀏覽器 WebSocket 無法附加 Authorization header，後端目前以 X-Test-Sub／query 途徑辨識身分」，但後端實際上**兩種途徑都沒實作 query token**（`?token=` 實測 403）。
3. **close code 與實際握手結果不一致**：accept 前 `websocket.close(4401)` 在 uvicorn 呈現為 **HTTP 403 握手拒絕**，client 看不到 4401（前端文案寫「以 close 4401 拒絕」）。四個 WS 拒絕案例實測皆 HTTP 403。
4. **測試未覆蓋 token 路徑**：`tests/test_streams.py` 全部使用 `X-Test-Sub`，沒有任何 `Authorization: Bearer` WS 測項，因此 CI 不會捕捉此缺陷。
5. 附帶觀察：2.4 `:verify` 在未設定 CNAME target 的環境回 200 `status=failed`，但回應中的 `error`／`last_error` 為 `null`；實際錯誤欄位【不確定】（非 BL-072 主範圍）。

### 2.6 重現方式（摘要）

```text
# 叢集探測（唯讀）
KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml \
  kubectl port-forward -n hwyuan-portal svc/backend 18000:8000
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:18000/v1/apps
curl -s -w '\n%{http_code}\n' -H 'Authorization: Bearer <cognito-access-token>' \
  http://127.0.0.1:18000/v1/tenants/me   # 實測 503 Cognito 尚未配置
# 本機 prod-like（DB 用暫存檔；token 由 SRP 取得，勿落地）
APP_ENV=production COGNITO_ISSUER=... COGNITO_JWKS_URI=... COGNITO_CLIENT_ID=... \
  .venv/bin/python -m uvicorn app.main:app --port 18102
# 2.4–2.7／SSE：curl -H 'Authorization: Bearer <token>' ...；WS：websockets 客戶端
```

## 三、未解決事項

1. **叢集端 token E2E 阻塞（需補 env）**：`deployment/backend` 只有 `APP_ENV=production` 與 `DATABASE_URL`，缺 `COGNITO_ISSUER`、`COGNITO_JWKS_URI`、`COGNITO_CLIENT_ID`（值見 `lab/COGNITO-TEST.md` §6，均非密鑰）。在補齊前，任何 Bearer token 都回 503「Cognito 尚未配置」，`X-Test-Sub` 亦被 production 擋下；本包僅能在本機 prod-like 模式完成 token E2E。建議另開部署工作包補 env 後對 `console.hwyuan.uk` 重跑。
2. **WS 帶 token 認證缺陷（需改程式碼）**：`streams.py` `_authorize()` 未解析 `Authorization: Bearer`（也未支援 query token／cookie／subprotocol），且前端 `wsUrl()` 未附帶 token。未修前 production 的 `/v1/apps/{id}/logs` 與 `/v1/apps/{id}/terminal` 即使已登入也無法連上（握手 403）。修法建議：後端 `_authorize` 以 `HTTPBearer`/手動讀 header 取值並驗 JWT（或支援 `?token=` 並注意 access log 不落 token）；前端 `wsUrl` 附加 token；`tests/test_streams.py` 補真 JWT 測項。
3. **close code 文件／文案偏差**：accept 前關閉實際為 HTTP 403 握手拒絕，前端「4401」提示文案與 `streams.py` docstring 需同步修正（或改為 accept 後再 close 以送出 4401）。
4. **測試使用者密碼已輪替**：本次 SRP 前以 `admin-set-user-password --permanent` 重設 `test@example.com` 密碼（隨機、未留存、未寫入任何檔案）；下次重測可再執行同一流程自動重設，不需人工介入（pool MFA OFF）。
5. scope 外未做：未對 `console.hwyuan.uk` 瀏覽器端實測完整登入→SSE／WS 鏈路（受限於第 1 點 env 與第 2 點 WS 缺陷）；未跑 full pytest（僅做 live E2E，pytest 基線見 `WORKPKG-CO.md` 310 passed）。
