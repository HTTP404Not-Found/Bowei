# 工作包 IF：2.4–2.7 後段 E2E（集群端、真 Cognito JWT；接 AF／CO）

> 執行日期：2026-12-16（Asia/Taipei）
> 承接：`docs/WORKPKG-GH.md`（缺陷與阻塞清單）、`docs/WORKPKG-HD.md`（WS Bearer 修正＋補 `COGNITO_*` env＋image v5）、`docs/WORKPKG-HV.md`（1.33 集群收尾）、`docs/WORKPKG-AF.md`（前端 WS／用量接線）、`docs/WORKPKG-CO.md`（1.33 建租戶語義、1.62 stacks `:update`／`:diff`）。
> 範圍：只讀探測集群＋經 API 建立測試資源（租戶既有、app 重用、網域／stack／build job 測試後清理或留 cancelled）；**未修改任何原始碼、deployment、manifest**；未刪除或搬移任何檔案；唯一新增檔案為本檔。測試腳本與完整輸出保存在 Hermes scratch 目錄（`if_e2e.py`、`if_e2e_run.log`，不進 repo）。全程未寫入任何金鑰或 token 值；SRP 取 token 僅存測試程序記憶體，未輸出、未落地。
> 環境：`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`；ns `hwyuan-portal`；SRP 與 HTTP／WS 測試使用 `lab/cognito-test/.venv`；`AWS_PROFILE=hwyuan`、`us-west-2`。
> 全域規則：繁體中文臺灣用字；不寫金鑰；同一步驟失敗 3 次即停手。

## 一、結論

1. ✅ **集群端真 JWT E2E 全過**：34 項檢查（2.4／2.5／2.6／2.7＋1.33／1.62 銜接＋SSE／WS／負向回歸）全部 PASS，腳本終局判定 `E2E_IF_ALL_OK`（exit 0）。GH §三.1 的「Cognito 尚未配置」阻塞已由 HD 解除，本包在集群（port-forward 127.0.0.1:18010 → `svc/backend`）以真 Cognito AccessToken 完整走過 2.4–2.7 四條通路。
2. ✅ **2.4 自訂網域狀態機（集群端）**：新增 → 201 `pending_verification`＋`verification_token`；列出 200（1 筆）；重复綁定 → 400「網域已被綁定」；非法格式（`.local`）→ 400「保留內部網域不可使用」；`:verify` → 200 `status=failed`、detail「驗證過程錯誤：DNS resolver 未設定（離線環境）」（骨架設計「不假裝成功」，符合 `docs/phase2/2.4-custom-domain.md` §4）；刪除 → 204；刪後列出 0 筆；再刪 → 404。
3. ✅ **2.5 用量合同（集群端）**：`GET /v1/usage/summary` → 200，合約欄位齊全（`tenant_id`／`period_start`／`period_end`／`totals`／`apps`／`plan_code`／`plan_base_price_cents`／`estimated_total_cents`）；零值合同成立（totals 全 0、`estimated_total_cents = base + cost = 0`）；`?app_id=` 過濾語義正確（只含該 app；不存在 id → 200 空列表）。per-app 列由 `UsageRecords` 驅動，lab 未接 1.43b 計量管線 → `apps=[]` 為合同預期（2.5 文件 §2「無資料時回傳零值」）。
4. ✅ **2.6 compose 進階（集群端）**：`:validate` 分类正確——`depends_on`（條件式）與 `ports` → `adjusted`、`healthcheck` → `noted`，`ok=true`；`:convert-advanced` → 200，`definition.services` 含進階欄位（`depends_on_condition`／`container_ports`／`healthcheck`）；含 `build:` 的 compose → `:validate` `ok=false`＋`blocked=[build]`、`:convert-advanced` → **400** 且 detail 明示「請改用 POST /v1/builds 從 Git 建置後部署（任務 2.7）」——2.6↔2.7 銜接指引在集群端生效。
5. ✅ **CO 1.62 銜接（集群端）**：`POST /v1/stacks` → 201；`PATCH :update`（改 web 映像＋新增 cache＋移除 pgdata 卷）→ 200，`definition.retained_volumes=["pgdata"]`（具名卷資料保留語義）；`POST :diff` → 200，回傳 `added`／`removed`（`["cache"]`）／`changed` 三欄。
6. ✅ **2.7 Git 建置（集群端）**：合法公共 GitHub URL（`https://github.com/hwyuan/if-demo`）→ 201 `status=queued`＋明確訊息「build runner 未設定（離線環境；job 維持 queued）」（不假裝執行）；非法 URL×4（GitLab、http、SSH 格式、本機路徑）→ 全部 400「僅支援公共 GitHub HTTPS URL」；`GET /v1/builds` 200（3 筆，含前輪測試.job）；`GET /v1/builds/{id}` 200；`:cancel` → 200 `cancelled`；重复 cancel → 409。
7. ✅ **1.33 語義（集群端，接 CO）**：同一 Cognito sub 重复注册 → 400「此 Cognito 帳號已建立租戶」（一 sub 一租戶）；`GET /v1/tenants/me` → 200（`username=hde2e`、`namespace=t-hde2e`、`quota_apps=5`）。first-login 201 建立路徑已由 HD §2.4／HV 在同一 pod 驗證，本包不重覆建租戶。
8. ✅ **AF／HD 回归（集群端）**：SSE `GET /v1/events/stream`（Bearer）→ 200、`content-type: text/event-stream; charset=utf-8`、收到 `: heartbeat` frame；WS `logs?token=<JWT>`（AF 前端 `wsUrl()` 路徑）→ 握手成功、首 frame `hello`；無 token → 401；坏 token → 401；`console.hwyuan.uk` → 200。HD 修正（WS Bearer＋`?token=`）在集群 image v5 上持續有效。
9. ℹ️ **配額共享競爭（并行包现象）**：租戶 apps 已達配額 5/5（含 HD `hde2eapp`、HV `hve2eapp`、IA `ia-interactive`、本包前輪 `if-e2e-app`×2），`POST /v1/apps` → 403「已達應用數量配額」。本包改為**重用**既有 `if-e2e-app`，未刪除其他工作包的測試資源。
10. ℹ️ **測試使用者密碼已再輪替**：SRP 前以 `admin-set-user-password --permanent` 重設 `test@example.com` 密碼（隨機產生、未留存、未寫入任何檔案）；與 GH §三.4／HD／HV 一致，屬可重複流程（pool MFA OFF）。

## 二、證據

### 2.1 環境與對象

| 項目 | 值 |
|---|---|
| backend pod | `backend-54d9cdb57c-vqm4v` Running 1/1（startTime 2026-12-16T08:23:21Z，與 HV §2.1 同一 pod） |
| backend image | `…hwyuan-portal-backend@sha256:d71682fff4ed…3ac3d76`（HD v5，含 WS Bearer 修正＋`COPY data`） |
| deployment env | `APP_ENV=production`、`DATABASE_URL=sqlite:////tmp/dev.db`、`COGNITO_ISSUER`、`COGNITO_JWKS_URI`、`COGNITO_CLIENT_ID`（值非密鑰，見 `lab/COGNITO-TEST.md` §6） |
| `/openapi.json` 路徑數 | **56**（GH 當時 51；其間 CO 等包新增 dns 等路由） |
| Cognito 租戶池 | `us-west-2_XAPWZNwj1`（`hwyuan-tenants`）；client `43imsqu445q9202lagpnidgnu1`；測試使用者 `test@example.com`（sub `28e123b0-…`） |
| SRP 結果 | OK；`TokenType=Bearer`；token 僅存記憶體 |
| 探測路徑 | `kubectl port-forward -n hwyuan-portal svc/backend 18010:8000`（**測試後已關閉**；18000 為其他并行包使用中，未触碰） |

### 2.2 E2E 結果（`if_e2e.py`，34 項全 PASS，`E2E_IF_ALL_OK`）

| # | 請求（帶真 Cognito AccessToken，除另有註記） | 實測結果 |
|---|---|---|
| 1 | `POST /v1/tenants`（username `ife2e`） | **400**「此 Cognito 帳號已建立租戶」（sub 已綁 `hde2e`） |
| 2 | `GET /v1/tenants/me` | **200** `hde2e`／`t-hde2e`／`quota_apps=5` |
| 3 | `GET /v1/apps`（重用既有 app） | 200；配額已滿（5/5）→ 重用 `if-e2e-app` `211c6bfa…` |
| 4 | 2.4 `POST /v1/apps/{id}/domains`（`if-e2e.example.com`） | **201** `pending_verification`＋`verification_token` |
| 5 | 2.4 `GET …/domains` | 200（1 筆） |
| 6 | 2.4 重复新增同網域 | **400**「網域已被綁定：if-e2e.example.com」 |
| 7 | 2.4 新增 `bad.local` | **400**「保留內部網域不可使用」 |
| 8 | 2.4 `POST …/domains/{id}:verify` | 200 `status=failed`「DNS resolver 未設定（離線環境）」 |
| 9 | 2.4 `DELETE …/domains/{id}` | **204**；再列 0 筆；再刪 **404** |
| 10 | 2.5 `GET /v1/usage/summary` | 200；合約 8 欄齊全；totals 全 0；`est=base+cost=0` |
| 11 | 2.5 `?app_id=<id>` ／ `?app_id=no-such-app` | 200；apps 只含該 app（本輪無計量記錄 → 空）／200 空 |
| 12 | 2.6 `POST /v1/stacks:validate`（healthcheck＋條件式 depends_on＋ports） | 200 `ok=true`；`depends_on=adjusted`、`ports=adjusted`、`healthcheck=noted` |
| 13 | 2.6 `POST /v1/stacks:convert-advanced`（同上） | 200；`definition.services`=2，含進階欄位 |
| 14 | 2.6 `:validate`（含 `build:`） | 200 `ok=false`；`blocked=[build]` |
| 15 | 2.6 `:convert-advanced`（含 `build:`） | **400**「…請改用 POST /v1/builds 從 Git 建置後部署（任務 2.7）」 |
| 16 | CO 1.62 `POST /v1/stacks`（web＋db＋pgdata 卷） | **201** |
| 17 | CO 1.62 `PATCH /v1/stacks/{id}:update` | 200；`retained_volumes=["pgdata"]` |
| 18 | CO 1.62 `POST /v1/stacks/{id}:diff` | 200；`added=[]`、`removed=["cache"]`、`changed` 欄存在 |
| 19 | 2.7 `POST /v1/builds`（`https://github.com/hwyuan/if-demo`） | **201** `queued`＋「build runner 未設定（離線環境）」 |
| 20 | 2.7 非法 URL×4（gitlab／http／ssh／本機路徑） | 全部 **400**「僅支援公共 GitHub HTTPS URL…」 |
| 21 | 2.7 `GET /v1/builds` ／ `GET /v1/builds/{id}` | 200（3 筆）／200 |
| 22 | 2.7 `POST …/{id}:cancel` ／ 重复 cancel | 200 `cancelled`／**409** |
| 23 | SSE `GET /v1/events/stream` | **200**；`text/event-stream; charset=utf-8`；首 frame `: heartbeat` |
| 24 | WS `logs?token=<JWT>`（AF `wsUrl()` 路徑） | 握手成功；首 frame `hello` |
| 25 | `GET /v1/usage/summary` 無 token | **401** |
| 26 | `GET /v1/builds` 坏 token | **401** |
| 27 | `GET https://console.hwyuan.uk/`（AF 前端） | **200** |

### 2.3 重現方式（摘要）

```text
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl port-forward -n hwyuan-portal svc/backend 18010:8000   # 測試後已關閉
cd <scratch>
IF_BASE=http://127.0.0.1:18010 \
  /home/ubuntu/hwyuan/lab/cognito-test/.venv/bin/python if_e2e.py
# 腳本：SRP 登入（密码随机、不落盤）→ token 僅記憶體 → httpx／websockets 實測 34 項
```

完整輸出：scratch `if_e2e_run.log`（含 `=== RESULTS ===` JSON，每項 ok＋detail）。

## 三、未解決事項

1. **2.4 真實 DNS／憑證未接**：集群未設 DNS resolver 與 `CUSTOM_DOMAIN_CNAME_TARGET`，`:verify` 依骨架設計回 `failed`（不假裝成功）。真 TXT／CNAME 驗證需接 Route 53（CO 1.39 的 `route53.py` 目前為 in-memory client）＋ACM／核可 Let's Encrypt provisioner；憑證配額確認仍未做（2.4 文件 §6 原列缺口）。
2. **2.5 per-app 實數據未驗證**：`apps` 聚合由 `UsageRecords` 驅動，計量管線（1.43b）未接、lab 無記錄可聚合；零值合同與過濾語義已驗證，真实用量聚合需待計量管線工作包。
3. **2.6 CLI 與 OCI 套件未做**：`hwyuan compose up -f`（operators 側 Go CLI）與 Compose OCI 套件審核清單屬 2.6 文件既定缺口（§3、§4），本包只驗證 API 合同。
4. **2.7 真實建置未接線**：runner 未設定 → job 留 `queued`（骨架設計）；BuildKit in Kata 的 image-builder operator、ECR 推送 `tenants/<租戶>/`、digest 回填部署 wiring 均屬後續工作包（2.7 文件 §5）。
5. **并行包共享配額**：同一測試使用者／租戶被 GH／HD／HV／IA／IF 共用，apps 配額 5/5 已滿（`POST /v1/apps` 403）。建议并行 E2E 使用獨立 Cognito 測試使用者或提高 lab 配額，避免互相阻塞；本包以重用既有 app 规避，未清理他人資源。
6. **`?token=` 进 uvicorn access log**（HD 未解決事項 2 延伸）：本包 WS 回归沿用 `?token=` 路徑，未改 middleware／logging；正式環境需 reverse proxy 清除 WS 路徑 query log 或改短效 ticket。
7. **sqlite `/tmp/dev.db` 為 pod 本體暫存**（HD 未解決事項 4）：pod 重建即丢資料；正式環境需接 RDS PostgreSQL。
8. **operator 路徑未測**（HD 未解決事項 5）：`/v1/admin/*` 需 operator group；租戶池無 operator 使用者，本包未建。
9. scope 外未做：未對 `console.hwyuan.uk` 瀏覽器端實測完整登入→2.4–2.7 UI 鏈路（前端 API 合同已由本包集群端驗證；瀏覽器端屬 AF 後續）；未跑 pytest（基線見 HD：352 passed）。