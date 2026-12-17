# hwyuan-portal API 使用指南

> **狀態（2026-12-16，工作包 FW 更新）**：`hwyuan-portal/backend/openapi.json` 已依後端 `app.openapi()` 重新 dump，現為 **56 路徑／71 操作**（原 28 路徑／36 操作，之後新增 28 條路徑與 1 個既有路徑上的新操作）。
> 既有章節保留原 28 路徑的說明與 curl 範例；**其餘 28 條新路徑的 curl 範例**集中在下方「新增路由一覽」與「新增路由 curl 範例」。
> 註：**[api-reference.md](api-reference.md)** 目前仍停在 51 路徑／64 操作，尚未含工作包 CO 新增的 DNS 2 條路徑與 admin 節點 3 條路徑，待後續工作包同步；路徑數請以 `hwyuan-portal/backend/openapi.json` 最新 dump 為準。本次更新紀錄見 [WORKPKG-FW.md](WORKPKG-FW.md)（前一版見 [WORKPKG-DV.md](WORKPKG-DV.md)）。

## 新增路由一覽（相對舊版 28 路徑）

下列 28 條路徑為現行後端新增、舊 `openapi.json` 沒有（另加 1 個既有路徑上的新操作 `DELETE /v1/tenants/me`）；各條的 curl 範例見下方「新增路由 curl 範例」。參數、請求本體與狀態碼細節以最新 `backend/openapi.json` 為準（api-reference.md 尚缺 DNS 與節點操作兩組）：

| 群組 | 新路徑 |
|---|---|
| Domains（自訂網域） | `GET/POST /v1/apps/{app_id}/domains`、`DELETE /v1/apps/{app_id}/domains/{domain_id}`、`POST /v1/apps/{app_id}/domains/{domain_id}:verify` |
| Builds（建置工作） | `GET/POST /v1/builds`、`GET /v1/builds/{job_id}`、`POST /v1/builds/{job_id}:cancel` |
| Streams（日誌／attach） | `POST /v1/apps/{app_id}/attach`、`GET /v1/apps/{app_id}/logs` |
| Usage（用量統計） | `GET /v1/usage/summary` |
| Quotas（配額） | `POST /v1/quotas/check`、`GET /v1/quotas/limits` |
| Stacks 新增 | `POST /v1/stacks:convert-advanced`、`POST /v1/stacks:validate` |
| Registry Credentials（倉庫憑證） | `GET/PUT/DELETE /v1/registries/{registry_id}/credentials` |
| Account（帳號驗證） | `POST /v1/account/verification/phone/start`、`POST /v1/account/verification/phone/verify`、`GET /v1/export`、`DELETE /v1/tenants/me`（既有路徑上新增的「帳號刪除」操作） |
| Billing 新增 | `POST /v1/billing/checkout`、`POST /v1/billing/refund`、`POST /v1/billing/webhook` |
| Abuse 新增 | `POST /v1/abuse/alerts/check`、`POST /v1/abuse/check-image`、`GET /v1/abuse/high-risk-images` |
| DNS（Route 53，工作包 CO） | `GET /v1/dns/zones`、`GET/POST/DELETE /v1/dns/records` |
| Admin 節點維護（工作包 CO） | `POST /v1/admin/nodes/{node_id}:cordon`、`POST /v1/admin/nodes/{node_id}:drain`、`POST /v1/admin/nodes/{node_id}:uncordon` |

---

## 慣例

- **Base URL**：開發環境為 `http://localhost:8000`（`uvicorn app.main:app --port 8000`），正式環境以部署網域為準。以下範例統一使用 `$BASE` 變數。
- **認證**：安全方案為 `HTTPBearer`（`Authorization: Bearer *** 由 Cognito 核發）。
  - 需 auth：操作本身標記 `security: [{HTTPBearer: []}]`。
  - 公開：未標記 security（`/health`、catalog、tenant 查詢、subdomain 檢查等）。
- **路徑風格**：自訂動作採 Google 風格冒號語法，例如 `/v1/apps/{app_id}:preview`、`/v1/stacks/{stack_id}:update`。
- 範例中的 `$TOKEN` 為佔位符，**請勿填入任何真實金鑰於程式碼或文件中**。

```bash
export BASE=http://localhost:8000
export TOKEN=***   # Cognito JWT
```

---

## Health（健康檢查，公開）

| Method | Path | 簡述 | Auth |
|---|---|---|---|
| GET | `/health` | 服務健康檢查（回傳 `HealthOut`） | 否 |

```bash
curl -s "$BASE/health"
```

---

## Tenants（租戶）

| Method | Path | 簡述 | Auth |
|---|---|---|---|
| POST | `/v1/tenants` | 首次登入建立租戶：驗證 username、建立租戶/namespace/quota | 是 |
| GET | `/v1/tenants/me` | 取得我自己（當前 JWT 對應）的租戶資料 | 是 |
| GET | `/v1/tenants/{username}` | 依 username 取得指定租戶資料 | 否 |

請求本體 `TenantCreate`：`username`（必填，字串）、`cognito_sub`（選填）。

> 注：`DELETE /v1/tenants/me`（帳號刪除）為後新增操作，見上方「新增路由一覽」與 api-reference.md。

```bash
# 建立租戶
curl -s -X POST "$BASE/v1/tenants" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"username": "alice", "cognito_sub": "abc-123"}'

# 取得自己的租戶
curl -s "$BASE/v1/tenants/me" -H "Authorization: Bearer $TOKEN"

# 公開查詢某租戶
curl -s "$BASE/v1/tenants/alice"
```

---

## Apps（應用）

| Method | Path | 簡述 | Auth |
|---|---|---|---|
| GET | `/v1/apps` | 列出應用 | 是 |
| POST | `/v1/apps` | 建立應用（`AppCreate`：`name`、`image` 必填，另有 `os`、`mode`、`run_options`、`replicas`、`cpu_millicores`、`memory_mb`、`persistent`） | 是 |
| GET | `/v1/apps/{app_id}` | 取得單一應用 | 是 |
| PATCH | `/v1/apps/{app_id}` | 更新應用（`AppUpdate`：均可選填） | 是 |
| DELETE | `/v1/apps/{app_id}` | 刪除應用 | 是 |
| POST | `/v1/apps/{app_id}:preview` | 變更預覽：cost delta + quota 檢查（`PreviewRequest`） | 是 |
| PATCH | `/v1/apps/{app_id}:preview` | 同上，以 PATCH 語意提供預覽 | 是 |

> 注：apps 路徑下另有 domains（自訂網域）、attach（終端連接）、logs（日誌快照）等新操作，見上方「新增路由一覽」與 api-reference.md。

```bash
# 建立應用
curl -s -X POST "$BASE/v1/apps" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"name": "web", "image": "nginx:latest", "replicas": 1, "memory_mb": 256}'

# 列出 + 預覽擴容
curl -s "$BASE/v1/apps" -H "Authorization: Bearer $TOKEN"
curl -s -X POST "$BASE/v1/apps/$APP_ID:preview" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"replicas": 2, "cpu_millicores": 500}'
```

---

## Catalog（目錄搜尋，公開）

| Method | Path | 簡述 | Auth |
|---|---|---|---|
| GET | `/v1/catalog/search` | Docker Hub 映像倉庫搜尋（走快取搜尋服務）；query：`q`、`limit`、`use_cache` | 否 |
| GET | `/v1/catalog/templates` | 列出（可過濾）精選模板；query：`q`、`category`、`plan` | 否 |
| GET | `/v1/catalog/templates/{template_id}` | 依 id 取得單一模板，找不到回 404 | 否 |

```bash
curl -s "$BASE/v1/catalog/search?q=nginx&limit=5"
curl -s "$BASE/v1/catalog/templates?category=web&plan=free"
curl -s "$BASE/v1/catalog/templates/tpl-wordpress"
```

---

## Registries（映像倉庫）

| Method | Path | 簡述 | Auth |
|---|---|---|---|
| GET | `/v1/registries` | 列出倉庫 | 是 |
| POST | `/v1/registries` | 建立倉庫（`RegistryCreate`：`name`、`registry_host`、`secret_ref` 必填） | 是 |
| DELETE | `/v1/registries/{registry_id}` | 刪除倉庫 | 是 |

> 注：`GET/PUT/DELETE /v1/registries/{registry_id}/credentials`（倉庫憑證管理）為後新增操作，見上方「新增路由一覽」與 api-reference.md。

```bash
curl -s -X POST "$BASE/v1/registries" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"name": "ghcr", "registry_host": "ghcr.io", "secret_ref": "k8s-secret-name"}'

curl -s "$BASE/v1/registries" -H "Authorization: Bearer $TOKEN"
```

---

## Billing（計費）

| Method | Path | 簡述 | Auth |
|---|---|---|---|
| GET | `/v1/billing/balance` | 取得餘額（`BalanceOut`） | 是 |
| POST | `/v1/billing/topup` | 儲值（stub：實際儲值由付款供應商處理；`TopupRequest`：`amount_cents` 必填） | 是 |

> 注：`POST /v1/billing/checkout`（結帳）、`POST /v1/billing/refund`（退費）、`POST /v1/billing/webhook`（供應商回呼，公開）為後新增操作，見上方「新增路由一覽」與 api-reference.md。

```bash
curl -s "$BASE/v1/billing/balance" -H "Authorization: Bearer $TOKEN"

curl -s -X POST "$BASE/v1/billing/topup" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"amount_cents": 5000}'
```

---

## Abuse（濫用檢舉，公開）

| Method | Path | 簡述 | Auth |
|---|---|---|---|
| POST | `/v1/abuse/reports` | 提交檢舉（`AbuseReportCreate`：`reason` 必填、`target_app_id` 可為 null） | 否 |

> 注：`POST /v1/abuse/alerts/check`、`POST /v1/abuse/check-image`、`GET /v1/abuse/high-risk-images` 為後新增操作，見上方「新增路由一覽」與 api-reference.md。

```bash
curl -s -X POST "$BASE/v1/abuse/reports" \
  -H "Content-Type: application/json" \
  -d '{"target_app_id": "app-123", "reason": "crypto mining"}'
```

---

## Stacks（堆疊／compose）

| Method | Path | 簡述 | Auth |
|---|---|---|---|
| GET | `/v1/stacks` | 列出堆疊 | 是 |
| POST | `/v1/stacks` | 建立堆疊（`StackCreate`：`name`、`services` 必填，`volumes` 選填） | 是 |
| GET | `/v1/stacks/{stack_id}` | 取得單一堆疊 | 是 |
| DELETE | `/v1/stacks/{stack_id}` | 刪除堆疊；query：`confirm_persistent_volumes`（含持久化 volume 時需確認） | 是 |
| GET | `/v1/stacks/{stack_id}/compose.yaml` | 匯出 compose.yaml | 是 |
| POST | `/v1/stacks/{stack_id}:diff` | 比較變更差異（本體為 `StackUpdate`） | 是 |
| PATCH | `/v1/stacks/{stack_id}:update` | 更新堆疊（`StackUpdate`：`services`、`volumes`） | 是 |
| POST | `/v1/stacks:convert` | 將 docker-compose 風格 JSON 轉為 stack 定義（任意 object 本體） | 是 |

> 注：`POST /v1/stacks:convert-advanced`、`POST /v1/stacks:validate` 為後新增操作，見上方「新增路由一覽」與 api-reference.md。

```bash
# 建立堆疊
curl -s -X POST "$BASE/v1/stacks" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"name": "webapp", "services": [{"name": "web", "image": "nginx:latest"}]}'

# 轉換 compose
curl -s -X POST "$BASE/v1/stacks:convert" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"services": {"web": {"image": "nginx:latest", "ports": ["80:80"]}}}'

# 匯出與刪除
curl -s "$BASE/v1/stacks/$STACK_ID/compose.yaml" -H "Authorization: Bearer $TOKEN"
curl -s -X DELETE "$BASE/v1/stacks/$STACK_ID?confirm_persistent_volumes=true" \
  -H "Authorization: Bearer $TOKEN"
```

---

## Subdomains（子網域檢查，公開）

| Method | Path | 簡述 | Auth |
|---|---|---|---|
| GET | `/v1/subdomains/check/{label}` | 驗證 `<app>-<user>` 格式 label 並回報可用性 | 否 |

```bash
curl -s "$BASE/v1/subdomains/check/web-alice"
```

---

## Events（事件串流）

| Method | Path | 簡述 | Auth |
|---|---|---|---|
| GET | `/v1/events/stream` | 使用者事件串流（SSE） | 是 |
| GET | `/v1/admin/events/stream` | 管理員事件串流（SSE） | 是 |

```bash
curl -s -N "$BASE/v1/events/stream" -H "Authorization: Bearer $TOKEN"
```

---

## Admin（管理員）

以下全部需要 Bearer token，且為管理員權限。

| Method | Path | 簡述 | Auth |
|---|---|---|---|
| GET | `/v1/admin/nodes` | 列出節點（`NodeOut`） | 是 |
| GET | `/v1/admin/audit-logs` | 列出稽核日誌；query：`limit` | 是 |
| GET | `/v1/admin/autoscaling/groups/{asg_name}` | 取得 autoscaling group（`AsgOut`） | 是 |
| PATCH | `/v1/admin/autoscaling/groups/{asg_name}` | 調整 ASG 大小（`AsgUpdate`：`min_size`/`max_size`/`desired_size`，均可選填） | 是 |
| POST | `/v1/admin/rebalance` | 計算 active nodes 的 rebalance 方案並寫入稽核日誌（`RebalanceRequest`：`asg_name`、`reason`；方案僅供參考/advisory） | 是 |

```bash
curl -s "$BASE/v1/admin/nodes" -H "Authorization: Bearer $TOKEN"
curl -s "$BASE/v1/admin/audit-logs?limit=50" -H "Authorization: Bearer $TOKEN"
curl -s -X PATCH "$BASE/v1/admin/autoscaling/groups/my-asg" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"min_size": 2, "max_size": 10, "desired_size": 4}'
curl -s -X POST "$BASE/v1/admin/rebalance" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"reason": "hourly rebalance"}'
```

> 注：`POST /v1/admin/nodes/{node_id}:cordon`、`:drain`、`:uncordon`（節點維護，工作包 CO）為後新增操作，列出於上方「新增路由一覽」，範例見下方。

---

## 新增路由 curl 範例（28 條）

以下範例沿用 `$BASE`、`$TOKEN` 與路徑參數變數（`$APP_ID`、`$DOMAIN_ID`、`$JOB_ID`、`$STACK_ID`、`$REGISTRY_ID`、`$NODE_ID`），請自行以實際值替換。公開端點不帶 `Authorization` 標頭。

### Domains（自訂網域，3 條路徑／4 操作）

```bash
# 列出與新增（body: DomainCreate）
curl -s "$BASE/v1/apps/$APP_ID/domains" -H "Authorization: Bearer $TOKEN"
curl -s -X POST "$BASE/v1/apps/$APP_ID/domains" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"domain": "www.example.com"}'

# 所有權驗證與刪除
curl -s -X POST "$BASE/v1/apps/$APP_ID/domains/$DOMAIN_ID:verify" -H "Authorization: Bearer $TOKEN"
curl -s -X DELETE "$BASE/v1/apps/$APP_ID/domains/$DOMAIN_ID" -H "Authorization: Bearer $TOKEN"
```

### Builds（建置工作，3 條路徑／4 操作）

```bash
# 列出與建立（body: BuildCreate）
curl -s "$BASE/v1/builds" -H "Authorization: Bearer $TOKEN"
curl -s -X POST "$BASE/v1/builds" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"repo_url": "https://github.com/example/app", "repo_ref": "main", "context": ".", "image_name": "app"}'

# 查詢與取消
curl -s "$BASE/v1/builds/$JOB_ID" -H "Authorization: Bearer $TOKEN"
curl -s -X POST "$BASE/v1/builds/$JOB_ID:cancel" -H "Authorization: Bearer $TOKEN"
```

### Streams（attach／日誌快照，2 條路徑）

```bash
# 日誌快照：query tail（預設 100）、since（RFC3339）、container
curl -s "$BASE/v1/apps/$APP_ID/logs?tail=200&container=web" -H "Authorization: Bearer $TOKEN"

# attach：僅 INTERACTIVE 模式；骨架尚未接 k8s exec，授權通過後回 501
curl -s -X POST "$BASE/v1/apps/$APP_ID/attach?container=web&command=sh" \
  -H "Authorization: Bearer $TOKEN"
```

### Usage／Quotas（3 條路徑）

```bash
# 用量摘要（可加 ?app_id=$APP_ID）
curl -s "$BASE/v1/usage/summary" -H "Authorization: Bearer $TOKEN"

# 方案上限與配額檢查（kind: image｜volume；size：MB｜GiB）
curl -s "$BASE/v1/quotas/limits" -H "Authorization: Bearer $TOKEN"
curl -s -X POST "$BASE/v1/quotas/check" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"kind": "image", "size": 512}'
```

### Stacks 進階（2 條路徑）

```bash
# 驗證 compose（任意 object 本體，需含 services）
curl -s -X POST "$BASE/v1/stacks:validate" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"services": {"web": {"image": "nginx:latest", "ports": ["80:80"]}}}'

# 進階轉換（回傳 stack definition 與逐服務檢核結果）
curl -s -X POST "$BASE/v1/stacks:convert-advanced" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"services": {"web": {"image": "nginx:latest"}}, "volumes": {"data": {}}}'
```

### Registry Credentials（倉庫憑證，1 條路徑／3 操作）

```bash
# 寫入／輪換（明文只進 Secrets Manager；本文不寫任何真實密碼）
curl -s -X PUT "$BASE/v1/registries/$REGISTRY_ID/credentials" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d "{\"username\": \"$REGISTRY_USER\", \"password\": \"$REGISTRY_PASSWORD\"}"

# 只回狀態（永不回明文）與撤銷（冪等）
curl -s "$BASE/v1/registries/$REGISTRY_ID/credentials" -H "Authorization: Bearer $TOKEN"
curl -s -X DELETE "$BASE/v1/registries/$REGISTRY_ID/credentials" -H "Authorization: Bearer $TOKEN"
```

### Account（手機驗證／匯出／帳號刪除，3 條新路徑＋1 個新操作）

```bash
# 發送 OTP（骨架預設 Mock，不真送 SMS）與驗證
curl -s -X POST "$BASE/v1/account/verification/phone/start" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"phone": "+886****0000"}'
curl -s -X POST "$BASE/v1/account/verification/phone/verify" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"code": "123456"}'

# 匯出我的資料、要求刪除帳號（既有路徑上的新操作）
curl -s "$BASE/v1/export" -H "Authorization: Bearer $TOKEN"
curl -s -X DELETE "$BASE/v1/tenants/me" -H "Authorization: Bearer $TOKEN"
```

### Billing 新增（3 條路徑）

```bash
# 建立結帳
curl -s -X POST "$BASE/v1/billing/checkout" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"amount_cents": 5000}'

# 退款
curl -s -X POST "$BASE/v1/billing/refund" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"order_id": "ord_123", "amount_cents": 1000, "reason": "duplicate"}'

# 服務商回呼（公開，驗章由服務層負責）
curl -s -X POST "$BASE/v1/billing/webhook" \
  -H "Content-Type: application/json" \
  -d '{"payload": {"order_id": "ord_123", "event": "paid"}, "signature": "<provider-signature>"}'
```

### Abuse 新增（3 條路徑）

```bash
# 高風險映像清單與部署前檢查（公開）
curl -s "$BASE/v1/abuse/high-risk-images"
curl -s -X POST "$BASE/v1/abuse/check-image" \
  -H "Content-Type: application/json" -d '{"image": "example/miner:latest"}'

# 趨勢告警檢查（需登入；metric: egress｜cpu）
curl -s -X POST "$BASE/v1/abuse/alerts/check" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"metric": "cpu", "value": 92.5, "duration_minutes": 30}'
```

### DNS（Route 53，2 條路徑；變更需 operator 權限並寫 audit log）

```bash
# 委派區（公開）與記錄列表（zone 必填）
curl -s "$BASE/v1/dns/zones"
curl -s "$BASE/v1/dns/records?zone=apps.hwyuan.uk" -H "Authorization: Bearer $TOKEN"

# 新增／更新記錄
curl -s -X POST "$BASE/v1/dns/records" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"zone": "apps.hwyuan.uk", "name": "svc-1", "type": "A", "values": ["203.0.113.10"], "ttl": 300}'

# 刪除記錄
curl -s -X DELETE "$BASE/v1/dns/records?zone=apps.hwyuan.uk&name=svc-1&type=A" \
  -H "Authorization: Bearer $TOKEN"
```

### Admin 節點維護（3 條路徑，需管理員權限）

```bash
curl -s -X POST "$BASE/v1/admin/nodes/$NODE_ID:cordon" -H "Authorization: Bearer $TOKEN"
curl -s -X POST "$BASE/v1/admin/nodes/$NODE_ID:drain" -H "Authorization: Bearer $TOKEN"
curl -s -X POST "$BASE/v1/admin/nodes/$NODE_ID:uncordon" -H "Authorization: Bearer $TOKEN"
```

---

## 附註

- 舊版指南聲稱「OpenAPI 中沒有 `/account` 路由」，此敘述已過時：現行後端已有 Account 群組（`/v1/account/verification/phone/start`、`/v1/account/verification/phone/verify`、`GET /v1/export`、`DELETE /v1/tenants/me`），詳見 api-reference.md。
- 錯誤回傳統一使用 `HTTPValidationError` / `ValidationError` schema（422）。
- 權威資料來源：於 `backend/` 即時 dump `app.openapi()`。`hwyuan-portal/backend/openapi.json` 已於 2026-12-16 由工作包 FW 重新 dump（56 路徑／71 操作）；[api-reference.md](api-reference.md) 仍為 51 路徑／64 操作的中間快照，缺 DNS（2 路徑／4 操作）與 admin 節點操作（3 路徑／3 操作），待後續更新。若後端路由再有新增，請同步 dump `openapi.json` 並更新本指南。
- 更新紀錄：工作包 DV（指向 api-reference、補列 23 條新路由、繁簡校正）見 [WORKPKG-DV.md](WORKPKG-DV.md)；工作包 FW（重新 dump `openapi.json`、補齊 28 條新路由 curl 範例）見 [WORKPKG-FW.md](WORKPKG-FW.md)。
