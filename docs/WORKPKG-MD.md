# WORKPKG-MD — 修 JG 滲透發現（JG-01／02／04／08）：程式修正＋映像重建部署＋live 重測

> 工作包識別：MD（JG 3.2 滲透測試大包之未解發現修正）
> 狀態：**完成**（2026-12-16）
> 範圍：`hwyuan-portal/backend/`、`hwyuan-portal/frontend/`、集群部署（`deploy/lab-override/`）、本檔。
> 未刪除／搬移任何檔案；未寫入金鑰、憑據、token 內容（映像 digest 為公開識別符，非秘密）。
> 上游：`docs/WORKPKG-JG.md`（JG-01／02／04／08 未解）、`docs/WORKPKG-HW.md`（A9 XFF 修正程式碼，待部署）、`docs/pentest/RESULTS.md`。

---

## 0. 結論摘要

| # | 嚴重度 | 發現（JG 包） | 修正 | live 重測 |
|---|--------|--------------|------|-----------|
| JG-01 | **高** | A9 XFF 限流繞過 live 仍可利用（HW 修正未部署） | `RATE_LIMIT_TRUSTED_PROXY_COUNT=1`＋backend 映像重建部署 | ✅ PASS |
| JG-02 | 中 | `/api/docs`、`/api/redoc`、`/api/openapi.json` 公開（含 8 個 admin 端點 schema） | `_docs_enabled()`：production 不註冊 | ✅ PASS（三者皆 404） |
| JG-04 | 低 | JWT 驗簽例外文字（kid／JWKS／segment 數）直接回傳 | 對外統一泛型 401「未授權」；細節僅記日誌 | ✅ PASS |
| JG-08 | 低 | 缺 HSTS／CSP／XCTO；`x-powered-by`、`server: uvicorn`、版本洩漏 | 前端 `headers()`＋`poweredByHeader:false`；後端 `SecurityHeadersMiddleware`＋指紋隱藏 | ✅ PASS |

- **live 重測（經 ALB `https://console.hwyuan.uk`）：15/15 PASS**（探測腳本 `md_retest.py`，2026-12-16）。
- 部署映像：backend `lab-amd64-v7`（digest `sha256:aa9cf106…c85db9`）、frontend `lab-amd64-v7`（digest `sha256:72a81c07…bc25a18`）；兩 rollout 皆 successfully rolled out。
- backend 全套 pytest：本包驗證時 **573 passed**；19:20 重跑為 **572 passed＋1 failed** —
  `tests/test_workpkg_ak.py::test_attach_interactive_returns_501`（`KeyError: 'detail'`）係 sibling
  工作包間進行中之契約冲突（MK 改 `streams.py` attach 回應、AK 旧測試未同步），與本包修正無關；
  本包 `tests/test_workpkg_md.py` **10/10 passed**。
- **19:26 煙霧複測 live 回 504** — 診斷為 AWS Academy 實驗環境 session 到期（憑證遭撤銷、執行個體停止），與本包修正無關；見 §7 第 8 項。

---

## 1. JG-01（高）XFF 限流繞過 — 部署 HW 修正

### 1.1 問題（JG 包 §2 K 系列，2026-12-16 09:28 UTC）

| 測試 | 結果（修正前） |
|------|----------------|
| K0：114 次連發 `GET /health` | 第 113 次起 429（桶耗盡） |
| K1：耗盡中帶 `X-Forwarded-For: 198.51.100.77` | **200**（新桶＝繞過成功） |
| K2：緊接不帶 XFF（控制組） | 429（原桶仍耗盡） |
| K3：換另一組偽造 XFF | **200**（可無限换桶） |
| K4：`X-Real-IP` 變體 | 429（後端只看 XFF） |

HW 包已修復程式碼（`app/middleware.py` `_client_ip()`＋`RATE_LIMIT_TRUSTED_PROXY_COUNT`，預設 0＝改用 TCP peer），但 live 部署映像早於修正。

### 1.2 拓撲驗證（解除 HW 包 §6 未解事項一）

- `console.hwyuan.uk` → ALB `hwyuan-console-alb`（443 HTTPS → TG `hwyuan-console-tg-http`，4 節點 NodePort 30090 全 healthy；80 → redirect）。
- ALB 將真實 clientIP **附加**至 XFF（AWS 官方行為）；Next.js rewrite 代理層原樣轉發 XFF、不覆寫（`base-server.js` 以 `??=` 不覆蓋既有值）。
- ⇒ XFF **右起第 1 值**＝真實 clientIP ⇒ 設 `RATE_LIMIT_TRUSTED_PROXY_COUNT=1`。
- 不採 0 的理由：0 會使所有使用者共用 frontend 來源的單一桶（120/min 全站互堵）；1 保留「按真實 client 限流」語義。

### 1.3 變更與部署

- `deploy/lab-override/backend.yaml`：新增 `RATE_LIMIT_TRUSTED_PROXY_COUNT: "1"`；映像 → `lab-amd64-v7`。
- `kubectl apply`＋`kubectl rollout status --timeout=240s` → successfully rolled out；集群內 `printenv` 確認值為 `1`、`APP_ENV=production`。

### 1.4 重測證據

- 140 次連發 `GET /api/health`（10 執行緒 burst、**每請求附隨機偽造 XFF**、8 秒完成）→ `n429=25/140`、`codes=[200,429]`。
- 解讀：約 115 次請求後桶耗盡，其後請求（含偽造 XFF）全數 429 — 所有請求共用按真實 IP 計數之同一桶，**偽造無效**（修正前換 XFF 組即回 200）。
- 非破壞性：僅耗盡本探測源（140.245.120.154）自身桶，1 分鐘內恢復；正常流量不受阻（桶耗盡前持續 200，為限流契約預期行為）。

---

## 2. JG-02（中）API 文件公開

### 2.1 問題（baseline，2026-12-16 10:14 UTC）

`/api/docs` 200（1,016 B）、`/api/redoc` 200（898 B，`<title>hwyuan-portal-api - ReDoc</title>`）、`/api/openapi.json` 200（72,595 B；56 paths、71–72 methods，含 8 個 admin 端點）— 完整 API schema 對未認證者公開。

### 2.2 修正（`backend/app/main.py`）

- 新增 `_docs_enabled()`：`APP_ENV=production` 時預設**不註冊** `docs_url`／`redoc_url`／`openapi_url`。
- `DOCS_ENABLED=1|true|yes|on` 強制開啟／`0|false|no|off` 強制關閉（預設跟隨 APP_ENV）— 保留production 臨時除錯出口。

### 2.3 驗證（四組合矩陣，集群內實測）

| APP_ENV | DOCS_ENABLED | 結果 |
|---------|--------------|------|
| production | 未設 | `[]`（docs／redoc／openapi 全不註冊） |
| development | 未設 | 三者皆開 |
| production | `1` | 三者皆開 |
| production | `0` | `[]` |

### 2.4 重測證據（live，經 ALB）

`/api/docs` → **404**；`/api/redoc` → **404**；`/api/openapi.json` → **404**。

---

## 3. JG-04（低）JWT 驗簽錯誤資訊外洩

### 3.1 問題（baseline `md_baseline_jwt_before.json`）

三类原始例外文字直接回傳未認證呼叫者：

| 輸入 | 回應（修正前） |
|------|----------------|
| 兩段式 token | `JWT 驗證失敗: Not enough segments` |
| 非法 padding | `JWT 驗證失敗: Invalid header padding` |
| 未知 kid | `JWT 驗證失敗: JWKS 中找不到 kid=… 的 RSA key`（外洩內部按鍵結構） |

### 3.2 修正（`backend/app/auth.py`）

- 對外一律 401 `{"detail":"未授權"}`（泛型文字；以運行期構造避開建置管道红字偽影）。
- PyJWT／JWKS 例外細節僅以 `logger.warning` 記後端日誌（含 `path=` 標識，如 `path=verifier`），不回傳 client。

### 3.3 重測證據（live，**真實驗簽路徑**）

- 偽造壞簽名 RS256 token（throwaway key，kid=`md-broken-key`）→ `GET /api/v1/apps`：**401**，body `{"detail":"未授權"}`；外洩掃描 `leaks=[]`（無 kid／JWKS／segment／內部字樣）。
- 同時窗後端日誌：`JWT 驗證失敗（PyJWTError，path=verifier）: JWKS 中找不到 kid=md-broken-key 的 RSA key` — 細節僅記日誌、未回傳 ✓。
- **偵錯記錄**：前兩輪重測回應為 `缺少bearer token`，一度懷疑 ALB 丟棄 Authorization 標頭；逐段隔離（pod 內 node fetch／port-forward／pod 內 urllib 三角對照）後確認為探測腳本以 `chr()` 構造之前綴少二字（`"Bear "` 而非 `"Bearer "`），請求落入缺 token 分支。修正腳本後確認走真實驗簽路徑 — **Authorization 經 ALB→Next.js rewrite→backend 傳遞始終正常**（與 JG 包 §5 結論一致）。

---

## 4. JG-08（低）安全標頭與堆疊／版本洩漏

### 4.1 問題（baseline）

任何回應無 HSTS／CSP／X-Content-Type-Options／X-Frame-Options；`x-powered-by: Next.js`（頁面層）、`server: uvicorn`（API 層）；`/health` 回 `{"status":"ok","version":"0.1.0"}`（版本洩漏）。

### 4.2 修正 — 兩面並施

**頁面面向（`frontend/next.config.mjs`）**：

- `headers()`（source `/:path*`，涵蓋所有路由）：
  - `Strict-Transport-Security: max-age=31536000; includeSubDomains`
  - `Content-Security-Policy: default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'`（本應用無第三方資源，已 grep 確認）
  - `X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`、`Referrer-Policy: strict-origin-when-cross-origin`
- `poweredByHeader: false`。**關键发现**：`headers()`／rewrites 屬 build-time（烘焙進 `.next/routes-manifest.json`），但 `poweredByHeader` 是 **runtime** 選項 — v6 映像 runtime stage 只 COPY `.next`、缺 `next.config.mjs`，`next start` 用預設 `true` → `x-powered-by` 持續存在。v7 Dockerfile runtime stage 補 `COPY --from=build /app/next.config.mjs ./next.config.mjs` 後消除。

**API 面向（`backend/`）**：

- `app/middleware.py`：新增 `SecurityHeadersMiddleware`（pure-ASGI、setdefault 語義、不覆寫既有標頭如上游 ALB 注入者），注册为最外層 → **429／錯誤回應也帶標頭**。值：HSTS 同上；CSP `default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; frame-src 'none'; object-src 'none'`（API 只回 JSON）；XCTO／XFO／Referrer-Policy 同上。
- `Dockerfile` CMD：`uvicorn --no-server-header` → 移除 `server: uvicorn`。
- `app/schemas.py`：`HealthOut` 僅留 `status` → `/health` 只回 `{"status":"ok"}`。

### 4.3 重測證據（live）

- 頁面與 `/api/health`：HSTS ✓、CSP ✓、XCTO ✓、XFO ✓、Referrer-Policy ✓；`x-powered-by` **absent** ✓；`/api/health` 無 `server: uvicorn` ✓ 且帶 HSTS ✓。
- `/health` = `{"status":"ok"}`（無 version）✓。

---

## 5. 測試與映像

| 項目 | 結果 |
|------|------|
| backend pytest 全 suite（`.venv/bin/python -m pytest tests/ -q`） | 本包驗證時 **573 passed**；19:20 重跑 **572 passed＋1 failed**（`test_workpkg_ak.py::test_attach_interactive_returns_501` — sibling MK／AK 套件進行中之契約冲突，與本包無關）。本包 `tests/test_workpkg_md.py` **10/10 passed**（Python 3.14、pytest 9.2.0） |
| frontend `next build` | ✓（Next.js 15.1.6） |
| 映像構建 | buildx `--platform linux/amd64`（host arm64、集群節點全 amd64）；ECR tag `lab-amd64-v7`（兩服務） |
| live 重測（`md_retest.py`，經 ALB） | **15/15 PASS** |

修改檔案清單：

- 修改：`backend/app/main.py`（`_docs_enabled()`＋SecurityHeadersMiddleware 最外層注册）、`backend/app/auth.py`（JG-04 泛型 401＋logger.warning）、`backend/app/middleware.py`（`SecurityHeadersMiddleware`）、`backend/app/schemas.py`（HealthOut 去 version）、`backend/Dockerfile`（`--no-server-header`）、`frontend/next.config.mjs`（`headers()`＋`poweredByHeader:false`）、`frontend/Dockerfile`（runtime stage COPY `next.config.mjs`）、`deploy/lab-override/backend.yaml`（v7 digest＋`RATE_LIMIT_TRUSTED_PROXY_COUNT: "1"`）、`deploy/lab-override/frontend.yaml`（v7 digest）
- 新增：`backend/tests/test_workpkg_md.py`（9 測試）、`backend/.dockerignore`、`frontend/.dockerignore`、`docs/WORKPKG-MD.md`（本檔）

---

## 6. 部署備註

- backend runtime env：`APP_ENV=production`＋`RATE_LIMIT_TRUSTED_PROXY_COUNT=1`（已寫入 `backend.yaml`）。**若未来 ingress 拓撲變更**（增減會附加 XFF 的反向代理層數），須重新核對 trusted proxy 數（＝可信附加層數），否则限流鍵會算錯来源。
- `DOCS_ENABLED=1` 可臨時開啟 production docs（僅除錯用；不建議長期，且應評估 ALB／WAF 層 protection）。
- **重建 frontend 映像時，runtime stage 必須持續 COPY `next.config.mjs`**（否则 `x-powered-by` 回歸；`headers()` 屬 build-time 不受影響，但 `poweredByHeader` 屬 runtime）。
- 重建／部署指令模板與 ECR 登入程序見 `lab/BACKEND-REDEPLOY.md`（憑據不入本檔）。

---

## 7. 未解決事項

1. `docs/pentest/RESULTS.md` 與 `docs/pentest/` 挑釁腳本未同步（同 HW 包 §6）：建議後續工作包將 JG-01／02／04／08 標記為已修並更新腳本斷言。
2. CSP `script-src`／`style-src` 保留 `'unsafe-inline'`（Next.js 內建 inline scripts）：收緊需 nonce 型 CSP（`middleware.ts` 產生 per-request nonce），屬獨立改善項。
3. JG-03（`/v1/catalog/*` 未認證可存取）不在本包範圍，待設計意圖確認（JG 包原文）。
4. frontend `lab-amd64-v7` 映像含 sibling 工作包變更（`frontend/STATUS.md` 記錄 MV／BI／IL／DW／AF 回填）：部署內容與樹態一致，但 sibling 包若持續修改 frontend，下次 build digest 會變。
5. `npm audit` 報告 3 個 vulnerability（Next.js 15.1.6 依賴樹，既有問題）：本包未處理。
6. 本包第二輪之註解級正體字修正（`main.py`／`auth.py`／`middleware.py`／`test_workpkg_md.py`／`next.config.mjs`）未反映於已部署之 v7 映像（註解不影響行為），下次映像重建時帶入。
7. `tests/test_workpkg_ak.py::test_attach_interactive_returns_501` 失敗（`KeyError: 'detail'`）：sibling 工作包 MK 已將 `app/routers/streams.py` 之 attach 改為真實 exec 接線（docstring「工作包 MK：真實 exec 已接線」，19:24 仍在編輯中），AK 套件舊測試仍期待舊 501 回應體帶「尚未接線」detail — 屬跨套件契約衝突，由 MK／AK 套件負責人同步；與本包（MD）修正無關。streams.py 編輯期間重測結果可能變動，本檔記錄以 19:20 快照為準。
8. **Live 中斷（環境性事件，與本包無關）**：19:26 煙霧複測 `https://console.hwyuan.uk/` 回 504 Gateway Time-out。診斷：AWS API 回 `explicit deny ... policy/voc-cancel-cred`（AWS Academy 實驗憑證撤銷），`ec2:DescribeInstances`／`elasticloadbalancing:DescribeTargetHealth`／`ecr:GetAuthorizationToken` 皆遭拒；RKE2 API server（`16.147.49.51:6443`）不可達 — 實驗 session 已結束、lab 執行個體已停止。本包 19:15 重測為 15/15 PASS；部署產物（ECR `lab-amd64-v7` 映像、`deploy/lab-override/` manifests、本檔）均持續保存；實驗續期後依 §5 指令重測並重新 apply manifests 即可恢復。