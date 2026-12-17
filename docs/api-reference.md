# hwyuan-portal API 參考手冊（api-reference）

> 產生方式：於 `backend/` 以虛擬環境執行 `app.openapi()`（`app.main:app`）即時Dump OpenAPI 3.1 spec，再以腳本整理。
> 來源：`hwyuan-portal/backend`（FastAPI，`app/main.py`）；快照檔 `hwyuan-portal/backend/openapi.json`（2026-12-16 由工作包 FW 重新 dump）。
> 規模：**56 個路徑、71 個操作**（本檔收錄全部操作）。
> API 標題：`hwyuan-portal-api`，版本 `0.1.0`。
> 注意：`backend/openapi.json` 已與即時 `app.openapi()` 完全一致（56 路徑／71 操作，含工作包 CO 的 DNS 2 路徑與 admin 節點 3 路徑）。

## 慣例

- **Base URL**：開發環境 `http://localhost:8000`（`uvicorn app.main:app --port 8000`）；正式環境以部署網域為準。範例統一使用 `$BASE`。
- **認證**：安全方案為 `HTTPBearer`（`Authorization: Bearer *** Cognito 核發）。
  - 表中 **Auth=Y** 表示該操作要求 JWT；**Auth=‑** 表示公開（`/health`、catalog、tenant 公開查詢、subdomain 檢查、DNS zones 查詢、billing webhook 等）。
- **路徑風格**：自訂動作採 Google 風格冒號語法，例如 `/v1/apps/{app_id}:preview`、`/v1/stacks:convert`、`/v1/builds/{job_id}:cancel`、`/v1/admin/nodes/{node_id}:drain`。
- 文件與範例中**不得出現任何真實金鑰**；`$TOKEN` 均為佔位符。

## 端點總表（依標籤分組）

| # | 群組 | 路徑數 | 操作數 |
|---|---|---|---|
| 1 | Health（健康檢查） | 1 | 1 |
| 2 | Tenants（租戶） | 3 | 3 |
| 3 | Catalog（應用目錄） | 3 | 3 |
| 4 | Apps（應用管理） | 3 | 7 |
| 5 | Stacks（堆疊／Compose） | 8 | 10 |
| 6 | Domains（自訂網域） | 3 | 4 |
| 7 | Subdomains（子網域檢查） | 1 | 1 |
| 8 | DNS（Route 53 記錄管理） | 2 | 4 |
| 9 | Builds（建置工作） | 3 | 4 |
| 10 | Streams（日誌／事件串流） | 2 | 2 |
| 11 | Events（事件） | 2 | 2 |
| 12 | Usage（用量統計） | 1 | 1 |
| 13 | Quotas（配額） | 2 | 2 |
| 14 | Registries（映像倉庫） | 2 | 3 |
| 15 | Registry Credentials（倉庫憑證） | 1 | 3 |
| 16 | Account（帳號驗證） | 4 | 4 |
| 17 | Billing（計費：儲值／結帳／退費／Webhook） | 5 | 5 |
| 18 | Abuse（濫用防護） | 4 | 4 |
| 19 | Admin（管理員） | 7 | 8 |
| | **總計** | **56** | **71** |

---

## Health（健康檢查）

| Method | Path | 說明 | Auth | 參數 | 請求本體 | 狀態碼 |
|---|---|---|---|---|---|---|
| `GET` | `/health` | Health | - | ‑ | ‑ | 200 |

## Tenants（租戶）

| Method | Path | 說明 | Auth | 參數 | 請求本體 | 狀態碼 |
|---|---|---|---|---|---|---|
| `POST` | `/v1/tenants` | Register Tenant | Y | ‑ | `TenantCreate` | 201,422 |
| `GET` | `/v1/tenants/me` | Get My Tenant | Y | ‑ | ‑ | 200 |
| `GET` | `/v1/tenants/{username}` | Get Tenant | - | username:p | ‑ | 200,422 |

## Catalog（應用目錄）

| Method | Path | 說明 | Auth | 參數 | 請求本體 | 狀態碼 |
|---|---|---|---|---|---|---|
| `GET` | `/v1/catalog/search` | Catalog Search | - | q:q, limit:q, use_cache:q | ‑ | 200,422 |
| `GET` | `/v1/catalog/templates` | List Templates | - | q:q, category:q, plan:q | ‑ | 200,422 |
| `GET` | `/v1/catalog/templates/{template_id}` | Get Template | - | template_id:p | ‑ | 200,422 |

## Apps（應用管理）

| Method | Path | 說明 | Auth | 參數 | 請求本體 | 狀態碼 |
|---|---|---|---|---|---|---|
| `GET` | `/v1/apps` | List Apps | Y | ‑ | ‑ | 200 |
| `POST` | `/v1/apps` | Create App | Y | ‑ | `AppCreate` | 201,422 |
| `POST` | `/v1/apps/{app_id}:preview` | Preview App | Y | app_id:p | `PreviewRequest` | 200,422 |
| `PATCH` | `/v1/apps/{app_id}:preview` | Preview App | Y | app_id:p | `PreviewRequest` | 200,422 |
| `GET` | `/v1/apps/{app_id}` | Get App | Y | app_id:p | ‑ | 200,422 |
| `PATCH` | `/v1/apps/{app_id}` | Update App | Y | app_id:p | `AppUpdate` | 200,422 |
| `DELETE` | `/v1/apps/{app_id}` | Delete App | Y | app_id:p | ‑ | 204,422 |

## Stacks（堆疊／Compose）

| Method | Path | 說明 | Auth | 參數 | 請求本體 | 狀態碼 |
|---|---|---|---|---|---|---|
| `GET` | `/v1/stacks` | List Stacks | Y | ‑ | ‑ | 200 |
| `POST` | `/v1/stacks` | Create Stack | Y | ‑ | `StackCreate` | 201,422 |
| `GET` | `/v1/stacks/{stack_id}` | Get Stack | Y | stack_id:p | ‑ | 200,422 |
| `DELETE` | `/v1/stacks/{stack_id}` | Delete Stack | Y | stack_id:p, confirm_persistent_volumes:q | ‑ | 200,422 |
| `PATCH` | `/v1/stacks/{stack_id}:update` | Update Stack | Y | stack_id:p | `StackUpdate` | 200,422 |
| `POST` | `/v1/stacks/{stack_id}:diff` | Diff Stack | Y | stack_id:p | `StackUpdate` | 200,422 |
| `GET` | `/v1/stacks/{stack_id}/compose.yaml` | Export Compose | Y | stack_id:p | ‑ | 200,422 |
| `POST` | `/v1/stacks:convert` | Convert Compose | Y | ‑ | `application/json` | 200,422 |
| `POST` | `/v1/stacks:validate` | Validate Compose | Y | ‑ | `application/json` | 200,422 |
| `POST` | `/v1/stacks:convert-advanced` | Convert Compose Advanced | Y | ‑ | `application/json` | 200,422 |

## Domains（自訂網域）

| Method | Path | 說明 | Auth | 參數 | 請求本體 | 狀態碼 |
|---|---|---|---|---|---|---|
| `POST` | `/v1/apps/{app_id}/domains` | Add Domain | Y | app_id:p | `DomainCreate` | 201,422 |
| `GET` | `/v1/apps/{app_id}/domains` | List Domains | Y | app_id:p | ‑ | 200,422 |
| `POST` | `/v1/apps/{app_id}/domains/{domain_id}:verify` | Verify Domain | Y | app_id:p, domain_id:p | ‑ | 200,422 |
| `DELETE` | `/v1/apps/{app_id}/domains/{domain_id}` | Delete Domain | Y | app_id:p, domain_id:p | ‑ | 204,422 |

## Subdomains（子網域檢查）

| Method | Path | 說明 | Auth | 參數 | 請求本體 | 狀態碼 |
|---|---|---|---|---|---|---|
| `GET` | `/v1/subdomains/check/{label}` | Check Label | - | label:p | ‑ | 200,422 |

## DNS（Route 53 記錄管理）

| Method | Path | 說明 | Auth | 參數 | 請求本體 | 狀態碼 |
|---|---|---|---|---|---|---|
| `GET` | `/v1/dns/zones` | List Zones | - | ‑ | ‑ | 200 |
| `GET` | `/v1/dns/records` | List Records | Y | zone:q | ‑ | 200,422 |
| `POST` | `/v1/dns/records` | Upsert Record | Y | ‑ | `RecordIn` | 201,422 |
| `DELETE` | `/v1/dns/records` | Delete Record | Y | zone:q, name:q, type:q | ‑ | 200,422 |

## Builds（建置工作）

| Method | Path | 說明 | Auth | 參數 | 請求本體 | 狀態碼 |
|---|---|---|---|---|---|---|
| `GET` | `/v1/builds` | List Builds | Y | ‑ | ‑ | 200 |
| `POST` | `/v1/builds` | Create Build | Y | ‑ | `BuildCreate` | 201,422 |
| `GET` | `/v1/builds/{job_id}` | Get Build | Y | job_id:p | ‑ | 200,422 |
| `POST` | `/v1/builds/{job_id}:cancel` | Cancel Build | Y | job_id:p | ‑ | 200,422 |

## Streams（日誌／事件串流）

| Method | Path | 說明 | Auth | 參數 | 請求本體 | 狀態碼 |
|---|---|---|---|---|---|---|
| `GET` | `/v1/apps/{app_id}/logs` | App Logs Snapshot | Y | app_id:p, tail:q, since:q, container:q | ‑ | 200,422 |
| `POST` | `/v1/apps/{app_id}/attach` | App Attach | Y | app_id:p, container:q, command:q | ‑ | 422,501 |

## Events（事件）

| Method | Path | 說明 | Auth | 參數 | 請求本體 | 狀態碼 |
|---|---|---|---|---|---|---|
| `GET` | `/v1/events/stream` | Stream Events | Y | ‑ | ‑ | 200 |
| `GET` | `/v1/admin/events/stream` | Stream Admin Events | Y | ‑ | ‑ | 200 |

## Usage（用量統計）

| Method | Path | 說明 | Auth | 參數 | 請求本體 | 狀態碼 |
|---|---|---|---|---|---|---|
| `GET` | `/v1/usage/summary` | Usage Summary | Y | app_id:q | ‑ | 200,422 |

## Quotas（配額）

| Method | Path | 說明 | Auth | 參數 | 請求本體 | 狀態碼 |
|---|---|---|---|---|---|---|
| `GET` | `/v1/quotas/limits` | Get Limits | Y | ‑ | ‑ | 200 |
| `POST` | `/v1/quotas/check` | Check Quota | Y | ‑ | `QuotaCheckRequest` | 200,422 |

## Registries（映像倉庫）

| Method | Path | 說明 | Auth | 參數 | 請求本體 | 狀態碼 |
|---|---|---|---|---|---|---|
| `GET` | `/v1/registries` | List Registries | Y | ‑ | ‑ | 200 |
| `POST` | `/v1/registries` | Create Registry | Y | ‑ | `RegistryCreate` | 201,422 |
| `DELETE` | `/v1/registries/{registry_id}` | Delete Registry | Y | registry_id:p | ‑ | 204,422 |

## Registry Credentials（倉庫憑證）

| Method | Path | 說明 | Auth | 參數 | 請求本體 | 狀態碼 |
|---|---|---|---|---|---|---|
| `PUT` | `/v1/registries/{registry_id}/credentials` | Put Credentials | Y | registry_id:p | `RegistryCredentialPut` | 200,422 |
| `GET` | `/v1/registries/{registry_id}/credentials` | Get Credentials | Y | registry_id:p | ‑ | 200,422 |
| `DELETE` | `/v1/registries/{registry_id}/credentials` | Delete Credentials | Y | registry_id:p | ‑ | 200,422 |

## Account（帳號驗證）

| Method | Path | 說明 | Auth | 參數 | 請求本體 | 狀態碼 |
|---|---|---|---|---|---|---|
| `DELETE` | `/v1/tenants/me` | Request Account Deletion | Y | ‑ | ‑ | 200 |
| `GET` | `/v1/export` | Export My Data | Y | ‑ | ‑ | 200 |
| `POST` | `/v1/account/verification/phone/start` | Phone Start | Y | ‑ | `PhoneStartRequest` | 200,422 |
| `POST` | `/v1/account/verification/phone/verify` | Phone Verify | Y | ‑ | `PhoneVerifyRequest` | 200,422 |

## Billing（計費：儲值／結帳／退費／Webhook）

| Method | Path | 說明 | Auth | 參數 | 請求本體 | 狀態碼 |
|---|---|---|---|---|---|---|
| `GET` | `/v1/billing/balance` | Get Balance | Y | ‑ | ‑ | 200 |
| `POST` | `/v1/billing/topup` | Topup | Y | ‑ | `TopupRequest` | 200,422 |
| `POST` | `/v1/billing/checkout` | Create Checkout | Y | ‑ | `CheckoutRequest` | 200,422 |
| `POST` | `/v1/billing/webhook` | Billing Webhook | - | ‑ | `WebhookRequest` | 200,422 |
| `POST` | `/v1/billing/refund` | Refund | Y | ‑ | `RefundRequest` | 200,422 |

## Abuse（濫用防護）

| Method | Path | 說明 | Auth | 參數 | 請求本體 | 狀態碼 |
|---|---|---|---|---|---|---|
| `POST` | `/v1/abuse/reports` | Create Report | - | ‑ | `AbuseReportCreate` | 201,422 |
| `GET` | `/v1/abuse/high-risk-images` | List High Risk Images | - | ‑ | ‑ | 200 |
| `POST` | `/v1/abuse/check-image` | Check Image | - | ‑ | `CheckImageRequest` | 200,422 |
| `POST` | `/v1/abuse/alerts/check` | Check Alerts | Y | ‑ | `AlertCheckRequest` | 200,422 |

## Admin（管理員）

| Method | Path | 說明 | Auth | 參數 | 請求本體 | 狀態碼 |
|---|---|---|---|---|---|---|
| `GET` | `/v1/admin/audit-logs` | List Audit Logs | Y | limit:q | ‑ | 200,422 |
| `GET` | `/v1/admin/nodes` | List Nodes | Y | ‑ | ‑ | 200 |
| `POST` | `/v1/admin/nodes/{node_id}:cordon` | Cordon Node | Y | node_id:p | ‑ | 200,422 |
| `POST` | `/v1/admin/nodes/{node_id}:uncordon` | Uncordon Node | Y | node_id:p | ‑ | 200,422 |
| `POST` | `/v1/admin/nodes/{node_id}:drain` | Drain Node | Y | node_id:p | ‑ | 200,422 |
| `GET` | `/v1/admin/autoscaling/groups/{asg_name}` | Get Autoscaling Group | Y | asg_name:p | ‑ | 200,422 |
| `PATCH` | `/v1/admin/autoscaling/groups/{asg_name}` | Update Autoscaling Group | Y | asg_name:p | `AsgUpdate` | 200,422 |
| `POST` | `/v1/admin/rebalance` | Rebalance | Y | ‑ | `RebalanceRequest` | 200,422 |

---

## 更新本文件

1. 進入 `backend/`，啟用虛擬環境（`.venv/bin/python`）。
2. 執行 `python -c "import json; from app.main import app; json.dump(app.openapi(), open('openapi.json','w'), indent=2, ensure_ascii=False)"` 重新dump spec。
3. 比對路徑／操作數變化，更新本表。唯讀原則：若 backend 程式正在被其他工作（如 CO）使用，僅讀取、不修改。

*本文件由工作包 GS 產生（2026-12-16），基於工作包 FW 之 56 路徑／71 操作 `openapi.json` 快照。*
