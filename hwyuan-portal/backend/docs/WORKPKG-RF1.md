# WORKPKG-RF1：後端全量回歸＋端點盤點

- 日期：2026-12-17
- 範圍：`/home/ubuntu/hwyuan/hwyuan-portal/backend`（唯讀盤點，未改任何程式碼）
- 環境：Python 3.14（.venv）、pytest、FastAPI TestClient

## 一、結論

1. **全量 pytest 通過**：641 passed、0 failed、0 skipped、1 warning（httpx/starlette 棄用警告，不影響結果），耗時 39.80s。
2. **開機檢查通過**：`.venv/bin/python -c "import app.main"` 成功（IMPORT OK），未啟動長駐伺服器。
3. **端點盤點**：live OpenAPI 共 **89 個端點**（73 條唯一路徑）。**88 條有測試直接覆蓋、1 條無測試**（`GET /v1/tenants/{username}`）。
4. **發現文件落後**：倉庫根目錄的 `openapi.json` 僅含 56 條路徑，比 live app 少 17 條（admin cost-guard/retention/legal-holds/abuse-reports、apps metrics/restart/run-job、docker-run/parse、tenants/me/audit-logs 等），屬過期快照，建議後續重新生成（本工作包不改檔）。

## 二、證據

### 2.1 pytest 全量回歸

```
$ .venv/bin/python -m pytest -q
641 passed, 1 warning in 39.80s
```

警告內容：`StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead`（來自 fastapi/testclient.py，僅棄用提示）。

### 2.2 開機檢查

```
$ .venv/bin/python -c "import app.main; print('IMPORT OK')"
IMPORT OK
```

### 2.3 路由盤點方法

- 路由來源：`app.main.app.openapi()`（live spec，非 committed openapi.json）。
- 覆蓋判定：掃描 `tests/test_*.py` 所有字串字面量中的 URL（含 f-string `{...}` 模板形式），以完整路徑正則精確比對（參數段不得吞 `/`；`/v1/tenants/me` 等 literal 路由不冒充 `{username}` 路由）。
- 結果：**89/89 端點中 88 條有測試、1 條無測試**。

### 2.4 無測試端點

| 方法 | 路徑 | 說明 |
|---|---|---|
| GET | `/v1/tenants/{username}` | Get Tenant |

註：`GET /v1/tenants/{username}`（app/routers/tenants.py:42）無任何測試以具体 username 呼叫；測試僅涵蓋 `/v1/tenants/me`。

### 2.5 端點×測試對照表（88 條有測試）

| 方法 | 路徑 | 摘要 | 測試檔 |
|---|---|---|---|
| GET | `/health` | Health | test_health.py, test_workpkg_md.py, test_workpkg_nz.py |
| POST | `/v1/abuse/alerts/check` | Check Alerts | test_workpkg_z.py |
| POST | `/v1/abuse/check-image` | Check Image | test_workpkg_z.py |
| GET | `/v1/abuse/high-risk-images` | List High Risk Images | test_workpkg_z.py |
| POST | `/v1/abuse/reports` | Create Report | test_health.py, test_misc.py, test_workpkg_im.py |
| POST | `/v1/account/verification/phone/start` | Phone Start | test_workpkg_im.py, test_workpkg_z.py |
| POST | `/v1/account/verification/phone/verify` | Phone Verify | test_workpkg_im.py, test_workpkg_z.py |
| GET | `/v1/admin/abuse-reports` | List Abuse Reports | test_workpkg_nz.py |
| POST | `/v1/admin/abuse-reports/{report_id}:resolve` | Resolve Abuse Report | test_workpkg_nz.py |
| GET | `/v1/admin/audit-logs` | List Audit Logs | test_health.py, test_misc.py |
| GET | `/v1/admin/audit-logs/export` | Export Audit Logs | test_retention.py |
| GET | `/v1/admin/autoscaling/groups/{asg_name}` | Get Autoscaling Group | test_admin_ops.py |
| PATCH | `/v1/admin/autoscaling/groups/{asg_name}` | Update Autoscaling Group | test_admin_ops.py |
| GET | `/v1/admin/cost-guard` | Get Guard | test_costguard_api.py |
| POST | `/v1/admin/cost-guard/check` | Run Check | test_costguard_api.py |
| POST | `/v1/admin/cost-guard/{tenant_id}/resume` | Resume Guard | test_costguard_api.py |
| GET | `/v1/admin/events/stream` | Stream Admin Events | test_events.py |
| GET | `/v1/admin/legal-holds` | List Legal Holds | test_retention.py |
| POST | `/v1/admin/legal-holds` | Create Legal Hold | test_retention.py |
| DELETE | `/v1/admin/legal-holds/{hold_id}` | Release Legal Hold | test_retention.py |
| GET | `/v1/admin/nodes` | List Nodes | test_admin_ops.py, test_workpkg_co.py |
| POST | `/v1/admin/nodes/{node_id}:cordon` | Cordon Node | test_workpkg_co.py, test_workpkg_mf.py |
| POST | `/v1/admin/nodes/{node_id}:drain` | Drain Node | test_workpkg_co.py, test_workpkg_mf.py |
| POST | `/v1/admin/nodes/{node_id}:uncordon` | Uncordon Node | test_workpkg_co.py, test_workpkg_mf.py |
| POST | `/v1/admin/rebalance` | Rebalance | test_admin_ops.py, test_workpkg_co.py, test_workpkg_mf.py |
| GET | `/v1/admin/retention` | Get Retention | test_retention.py |
| POST | `/v1/admin/retention/policies` | Create Or Update Policy | test_retention.py |
| PATCH | `/v1/admin/retention/policies/{category}` | Patch Policy | test_retention.py |
| POST | `/v1/admin/retention/purge` | Trigger Purge | test_retention.py |
| GET | `/v1/apps` | List Apps | test_account.py, test_apps.py, test_docker_run.py, test_domains_wpv.py, test_health.py, test_preview.py, test_streams.py, test_usage_wpv.py, test_workpkg_ak.py, test_workpkg_co.py, test_workpkg_hd.py, test_workpkg_iz.py, test_workpkg_md.py, test_workpkg_mj.py, test_workpkg_mk.py, test_workpkg_ml.py, test_workpkg_nz.py, test_workpkg_z.py |
| POST | `/v1/apps` | Create App | test_account.py, test_apps.py, test_docker_run.py, test_domains_wpv.py, test_health.py, test_preview.py, test_streams.py, test_usage_wpv.py, test_workpkg_ak.py, test_workpkg_co.py, test_workpkg_hd.py, test_workpkg_iz.py, test_workpkg_md.py, test_workpkg_mj.py, test_workpkg_mk.py, test_workpkg_ml.py, test_workpkg_nz.py, test_workpkg_z.py |
| DELETE | `/v1/apps/{app_id}` | Delete App | test_apps.py, test_preview.py, test_workpkg_ak.py, test_workpkg_co.py, test_workpkg_mj.py, test_workpkg_ml.py |
| GET | `/v1/apps/{app_id}` | Get App | test_apps.py, test_preview.py, test_workpkg_ak.py, test_workpkg_co.py, test_workpkg_mj.py, test_workpkg_ml.py |
| PATCH | `/v1/apps/{app_id}` | Update App | test_apps.py, test_preview.py, test_workpkg_ak.py, test_workpkg_co.py, test_workpkg_mj.py, test_workpkg_ml.py |
| POST | `/v1/apps/{app_id}/attach` | App Attach | test_workpkg_ak.py, test_workpkg_mk.py |
| GET | `/v1/apps/{app_id}/domains` | List Domains | test_domains_wpv.py, test_workpkg_nz.py |
| POST | `/v1/apps/{app_id}/domains` | Add Domain | test_domains_wpv.py, test_workpkg_nz.py |
| DELETE | `/v1/apps/{app_id}/domains/{domain_id}` | Delete Domain | test_domains_wpv.py |
| POST | `/v1/apps/{app_id}/domains/{domain_id}:verify` | Verify Domain | test_domains_wpv.py |
| GET | `/v1/apps/{app_id}/logs` | App Logs Snapshot | test_streams.py, test_workpkg_ak.py, test_workpkg_hd.py |
| GET | `/v1/apps/{app_id}/metrics` | App Metrics | test_workpkg_mj.py |
| PATCH | `/v1/apps/{app_id}:preview` | Preview App | test_preview.py |
| POST | `/v1/apps/{app_id}:preview` | Preview App | test_preview.py |
| POST | `/v1/apps/{app_id}:restart` | Restart App | test_workpkg_mj.py |
| POST | `/v1/apps/{app_id}:run-job` | Run Job | test_workpkg_mj.py |
| GET | `/v1/billing/balance` | Get Balance | test_health.py, test_misc.py |
| POST | `/v1/billing/checkout` | Create Checkout | test_workpkg_z.py |
| POST | `/v1/billing/refund` | Refund | test_workpkg_z.py |
| POST | `/v1/billing/topup` | Topup | test_misc.py |
| POST | `/v1/billing/webhook` | Billing Webhook | test_workpkg_z.py |
| GET | `/v1/builds` | List Builds | test_builds_wpv.py, test_compose_advanced_wpv.py, test_workpkg_nz.py |
| POST | `/v1/builds` | Create Build | test_builds_wpv.py, test_compose_advanced_wpv.py, test_workpkg_nz.py |
| GET | `/v1/builds/{job_id}` | Get Build | test_builds_wpv.py |
| POST | `/v1/builds/{job_id}:cancel` | Cancel Build | test_builds_wpv.py |
| GET | `/v1/catalog/search` | Catalog Search | test_catalog_router.py, test_health.py, test_workpkg_ak.py |
| GET | `/v1/catalog/templates` | List Templates | test_catalog_router.py |
| GET | `/v1/catalog/templates/{template_id}` | Get Template | test_catalog_router.py |
| DELETE | `/v1/dns/records` | Delete Record | test_workpkg_co.py |
| GET | `/v1/dns/records` | List Records | test_workpkg_co.py |
| POST | `/v1/dns/records` | Upsert Record | test_workpkg_co.py |
| GET | `/v1/dns/zones` | List Zones | test_workpkg_co.py |
| POST | `/v1/docker-run/parse` | Parse Docker Run | test_docker_run.py |
| GET | `/v1/events/stream` | Stream Events | test_events.py |
| GET | `/v1/export` | Export My Data | test_account.py |
| POST | `/v1/quotas/check` | Check Quota | test_workpkg_z.py |
| GET | `/v1/quotas/limits` | Get Limits | test_workpkg_z.py |
| GET | `/v1/registries` | List Registries | test_health.py, test_misc.py, test_workpkg_l.py |
| POST | `/v1/registries` | Create Registry | test_health.py, test_misc.py, test_workpkg_l.py |
| DELETE | `/v1/registries/{registry_id}` | Delete Registry | test_misc.py |
| DELETE | `/v1/registries/{registry_id}/credentials` | Delete Credentials | test_workpkg_l.py |
| GET | `/v1/registries/{registry_id}/credentials` | Get Credentials | test_workpkg_l.py |
| PUT | `/v1/registries/{registry_id}/credentials` | Put Credentials | test_workpkg_l.py |
| GET | `/v1/stacks` | List Stacks | test_stacks.py, test_workpkg_co.py, test_workpkg_nz.py |
| POST | `/v1/stacks` | Create Stack | test_stacks.py, test_workpkg_co.py, test_workpkg_nz.py |
| DELETE | `/v1/stacks/{stack_id}` | Delete Stack | test_stacks.py |
| GET | `/v1/stacks/{stack_id}` | Get Stack | test_stacks.py |
| GET | `/v1/stacks/{stack_id}/compose.yaml` | Export Compose | test_stacks.py, test_workpkg_nz.py |
| POST | `/v1/stacks/{stack_id}:diff` | Diff Stack | test_stacks.py, test_workpkg_nz.py |
| PATCH | `/v1/stacks/{stack_id}:update` | Update Stack | test_stacks.py, test_workpkg_co.py |
| POST | `/v1/stacks:convert` | Convert Compose | test_stacks.py |
| POST | `/v1/stacks:convert-advanced` | Convert Compose Advanced | test_compose_advanced_wpv.py |
| POST | `/v1/stacks:validate` | Validate Compose | test_compose_advanced_wpv.py |
| GET | `/v1/subdomains/check/{label}` | Check Label | test_health.py, test_subdomains.py |
| POST | `/v1/tenants` | Register Tenant | test_health.py, test_tenants.py, test_workpkg_co.py, test_workpkg_l.py |
| DELETE | `/v1/tenants/me` | Request Account Deletion | test_account.py, test_tenants.py, test_workpkg_l.py |
| GET | `/v1/tenants/me` | Get My Tenant | test_account.py, test_tenants.py, test_workpkg_l.py |
| GET | `/v1/tenants/me/audit-logs` | My Audit Logs | test_account.py, test_retention.py |
| GET | `/v1/usage/summary` | Usage Summary | test_usage_wpv.py |

### 2.6 committed openapi.json 落後明細

live 有、committed openapi.json 沒有的 17 條路徑：

```
/v1/admin/abuse-reports
/v1/admin/abuse-reports/{report_id}:resolve
/v1/admin/audit-logs/export
/v1/admin/cost-guard
/v1/admin/cost-guard/check
/v1/admin/cost-guard/{tenant_id}/resume
/v1/admin/legal-holds
/v1/admin/legal-holds/{hold_id}
/v1/admin/retention
/v1/admin/retention/policies
/v1/admin/retention/policies/{category}
/v1/admin/retention/purge
/v1/apps/{app_id}/metrics
/v1/apps/{app_id}:restart
/v1/apps/{app_id}:run-job
/v1/docker-run/parse
/v1/tenants/me/audit-logs
```

## 三、未解決／後續建議

1. `GET /v1/tenants/{username}` 無直接測試 → 建議補一個以具體 username 呼叫的測試（含 404 案例）。
2. `openapi.json`（committed）落後 live 17 條路徑 → 建議以 `app.openapi()` 重新生成並提交（本工作包為唯讀，未動）。
3. starlette/httpx 棄用警告 → 未來升級 fastapi/httpx2 時消除，非阻塞。

## 四、改動清單

- 本工作包**未修改任何程式碼**。
- 新增文件：`docs/WORKPKG-RF1.md`（本檔）。
