# 工作包 RF2：後端 API live 實測（2026-12-17）

- **日期**：2026-12-17（Asia/Taipei，實測時間約 00:30–00:46 CST）
- **範圍**：叢集 ns `hwyuan-portal` 之 backend（ECR image `hwyuan-portal-backend@sha256:aa9c…`，pod `backend-79d9d5fc77-cz7wm` 1/1 Running）── 以真呼叫逐端點驗證 HTTP code 與關鍵回應欄位，並完整走一遍租戶建立→建立應用→狀態→日誌→PATCH→刪除流程。
- **規則遵守**：未改任何程式碼、未改叢集設定；token／密碼只存於程序記憶體變數，未寫入任何檔案或本文件；所有測試資料已清理（見 §5）。

## 一、存取路徑

1. **K8s API**：`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`（server `https://127.0.0.1:16443`）。原 SSM tunnel 程序活著但未監聽，以 `lab/ssm-k8s-tunnel.sh restart` 修復後 `kubectl get nodes` → **5 nodes Ready** ✅。
2. **後端直連**：`kubectl -n hwyuan-portal port-forward svc/backend 18000:8000`（ClusterIP 10.43.183.247:8000）→ 實測基準 `http://127.0.0.1:18000`。
3. **公網路徑**：`https://console.hwyuan.uk/api/healthz` → **404**（前端未代理 `/api/healthz` 路徑；本報告一律以 port-forward 直連為準）。
4. ns 內資源：`backend`（ClusterIP 8000）、`frontend`（NodePort 3000:30090）、deployment backend/frontend 各 1/1 Available；另有 `ecr-secret-refresh` CronJob（Completed）。

## 二、驗證方式（auth）

- 後端為 FastAPI，`APP_ENV=production`，JWT 走**真實 Cognito**：RS256 驗簽（issuer `https://cognito-idp.us-west-2.amazonaws.com/us-west-2_XAPWZNwj1`、audience/client `43imsqu445q9202lagpnidgnu1`、JWKS 遠端取Key），`Authorization: Bearer <AccessToken>`。
- 取 token 路径：沿用 `lab/cognito-test/` 既有 SRP 流程（`ALLOW_USER_SRP_AUTH`；client 未開 USER_PASSWORD_AUTH）── 先 `admin-set-user-password` 設隨機密碼（僅存記憶體），再 `pycognito` SRP authenticate 取 AccessToken。
- 兩個身分：租戶使用者 `test@example.com`（sub `28e123b0-…`）；operator 為 pool 內既有 `operators` 群組成員（sub `38f18390-…`，WORKPKG-IJ 遗留測試帳號）。
- 無 token → 401「缺少bearer token」；偽造 token → 401「未授權」（泛型拒绝，不外洩驗簽細節）。

## 三、端點實測結果

| # | Method | Path | HTTP | 關鍵回應欄位 | 結論 |
|---|---|---|---|---|---|
| 1 | GET | `/health` | **200** | `{"status":"ok"}` | ✅ 健康檢查可用（注意：本後端健康端點為 `/health`） |
| 2 | GET | `/healthz` | 404 | `{"detail":"Not Found"}` | ⚠️ 不存在（任務書所列 `/healthz` 非本後端路由） |
| 3 | GET | `/api` | 404 | 同上 | ⚠️ 無 `/api` 前綴（路由直接掛 `/v1/*`） |
| 4 | GET | `/v1/apps`（無 token） | **401** | `缺少bearer token` | ✅ 未驗證攔截正常 |
| 5 | GET | `/v1/apps`（偽造 token） | **401** | `未授權` | ✅ 驗簽失敗拒绝、無細節外洩 |
| 6 | POST | `/v1/tenants` | **201** | `id`、`username=rf2live`、`namespace=t-rf2live`、`trust_level=new` | ✅ 首次登入建租戶成功 |
| 7 | GET | `/v1/tenants/me` | **200** | `id`、`username` | ✅（任務書之「/v1/me」功能即此端點） |
| 8 | GET | `/v1/me` | 404 | Not Found | ⚠️ 不存在 |
| 9 | GET | `/v1/tenants/{username}` | **200** | 租戶公開資料 | ✅ 免驗證可查 |
| 10 | GET | `/v1/apps` | **200** | `[]` | ✅ 列表（空） |
| 11 | POST | `/v1/apps` | **201** | `id=c9c7…`、`status=creating`、`subdomain=rf2test-rf2live.apps.hwyuan.uk` | ✅ 建立應用成功（image `nginx:alpine`、os linux） |
| 12 | GET | `/v1/apps/{id}` | **200** | `status=creating`、`replicas=1` | ✅ 單筆查詢 |
| 13 | GET | `/v1/apps/{id}/logs` | **200** | `count=5`、`lines[]`（mock log backend） | ✅ 日誌快照可用 |
| 14 | GET | `/v1/apps/{id}/metrics` | **200** | `app_id`、`status`、`window_start` | ✅ metrics 可用 |
| 15 | POST | `/v1/apps/{id}:restart` | **200** | `restart_count=1`、`status=creating` | ✅ 重啟計數＋audit＋事件 |
| 16 | POST | `/v1/apps/{id}:run-job` | **201** | `id`、`status=queued` | ✅ job 委派記錄建立 |
| 17 | PATCH | `/v1/apps/{id}` | **200** | `replicas` 1→**2** | ✅ 更新生效 |
| 18 | POST | `/v1/apps/{id}/domains` | **201** | `domain=rf2test.example.com`、`status=pending_verification`、`verification_token` | ✅ 自訂網域掛上（注意：無獨立 `/v1/domains`，掛在 app 下） |
| 19 | GET | `/v1/apps/{id}/domains` | **200** | 1 筆 | ✅ |
| 20 | DELETE | `/v1/apps/{id}/domains/{domain_id}` | **204** | — | ✅ |
| 21 | GET | `/v1/domains` | 404 | Not Found | ⚠️ 無獨立路由（見 #18） |
| 22 | GET | `/v1/registries` | **200** | `[]` | ✅ |
| 23 | POST | `/v1/registries`（缺欄位 body） | **422** | `registry_host`、`secret_ref` required | ✅ schema 驗證正常擋錯 |
| 24 | POST | `/v1/registries`（正確 body） | **201** | `id`、`name=rf2reg`、`registry_host` | ✅（secret 只存 ref，不落明文） |
| 25 | DELETE | `/v1/registries/{id}` | **204** | — | ✅ 删除後列表回 `[]` |
| 26 | GET | `/v1/usage` | 404 | Not Found | ⚠️ 僅有 `/v1/usage/summary` |
| 27 | GET | `/v1/usage/summary` | **200** | `period_start/end`、`totals{cpu_core_hours,…,cost_cents:0}` | ✅ |
| 28 | POST | `/v1/abuse/reports` | **201** | `id`、`status=open` | ✅ 檢舉建立 |
| 29 | GET | `/v1/billing/balance` | **200** | `balance_cents=0`、`low_balance_alert_cents=1000` | ✅ |
| 30 | GET | `/v1/catalog/templates` | **200** | `count=36`（nginx/apache/…） | ✅ |
| 31 | GET | `/v1/quotas/limits` | **200** | `plan_id=shared-mini`、`image_max_size_mb=512` | ✅ 配額隨方案 |
| 32 | GET | `/v1/stacks` | **200** | `[]` | ✅ |
| 33 | GET | `/v1/builds` | **200** | `[]` | ✅ |
| 34 | GET | `/v1/dns/zones` | **200** | `zones=[apps.hwyuan.uk, tcp…, node…]` | ✅ |
| 35 | GET | `/v1/admin/nodes`（租戶 token） | **403** | `需要營運者權限` | ✅ operator 守衛生效 |
| 36 | GET | `/v1/admin/nodes`（無 token） | **401** | — | ✅ |
| 37 | GET | `/v1/admin/nodes`（operator token） | **200** | `[]`（nodes 表尚空） | ✅ admin 端點可用 |
| 38 | GET | `/v1/admin/audit-logs`（租戶） | **403** | — | ✅ 守衛生效 |
| 39 | GET | `/v1/admin/audit-logs`（operator） | **200** | `[]` | ✅ |
| 40 | POST | `/v1/admin/rebalance`（租戶） | **403** | — | ✅ 守衛生效 |
| 41 | POST | `/v1/admin/rebalance`（operator，`action=plan`） | **200** | `action=planned`、`audit_log_id`、`moves=[]` | ✅ plan 模式純 DB 建議（未碰叢集；`PORTAL_CLUSTER_BACKEND` 未設→預設 mock） |
| 42 | GET | `/v1/admin/autoscaling/groups/{不存在}` | **404** | `ASG 不存在` | ✅ 404 語義正確 |
| 43 | DELETE | `/v1/apps/{id}` | **204** | — | ✅ 軟刪（`deleted_at`） |
| 44 | GET | `/v1/apps/{id}`（删除後） | **404** | `應用不存在` | ✅ 軟刪後不可見 |
| 45 | DELETE | `/v1/tenants/me` | **200** | `tenant_id`、`namespace`、`ecr_prefix`、`secrets=[]` | ✅ 帳號清理請求（語意為回清理任務清單、`deleted=false` 不真刪） |

**統計**：45 項探測，**0 個 5xx**；4xx 全部為預期行為（401×3、403×3、404×6、422×1）。任務書點名-but 不存在的路徑：`/healthz`、`/api`、`/v1/me`、`/v1/domains`、`/v1/usage`（根）── 對應功能分別由 `/health`、無前綴 `/v1/*`、`/v1/tenants/me`、`/v1/apps/{id}/domains`、`/v1/usage/summary` 提供。

## 四、完整流程走查（寫入鏈）

```
SRP 取 token
  → POST /v1/tenants            201（租戶 rf2live，namespace t-rf2live，錢包初始化）
  → POST /v1/apps               201（rf2test，status=creating，配子網域）
  → GET  /v1/apps/{id}          200（status=creating）
  → GET  /v1/apps/{id}/logs     200（count=5，mock backend）
  → GET  /v1/apps/{id}/metrics  200
  → POST /v1/apps/{id}:restart  200（restart_count=1）
  → POST /v1/apps/{id}:run-job  201（queued）
  → PATCH /v1/apps/{id}         200（replicas 1→2）
  → POST /v1/apps/{id}/domains  201 → GET 200 → DELETE 204
  → DELETE /v1/apps/{id}        204 → 再 GET 404（軟刪確認）
  → DELETE /v1/tenants/me       200（清理任務清單）
```

全鏈無中斷、無 5xx；每步寫入皆伴随 audit log 與事件（由 §5 清理前确认 audit_logs 累计 11 筆推知）。

## 五、測試資料清理

| 層 | 動作 | 結果 |
|---|---|---|
| API | app DELETE、domain DELETE、registry DELETE、帳號清理請求 | 全 204/200 ✅ |
| DB（pod 内 sqlite `/tmp/dev.db`） | 硬删測試租戶相關列：tenants、apps、wallet、audit_logs（11）、abuse_reports（1）、job_runs（1）、subdomains（1）、rebalance_states（1） | 相關表全數归零 ✅（清理前確認這些表原本即為空，未觸及他人資料） |
| Cognito | 兩個測試帳號密碼均為程序內隨機產生、未記錄；未新建/删除任何帳號、未改群組成員 | 無残留憑據 ✅ |

## 六、結論

- **通過**：後端主要功能（租户、應用全生命週程含 restart/run-job/metrics/logs/domains、registries、usage、abuse、billing、catalog、quotas、stacks、builds、dns、admin nodes/rebalance/audit-logs）在 live 環境全部可用，驗證、授权（租戶 vs operator）、配額、軟刪、schema 檢核語義均正確；無 5xx。
- **備註**：
  1. logs/metrics/rebalance 等涉及叢集動作的端點目前為 **mock backend**（`K8S_LOG_BACKEND`／`PORTAL_CLUSTER_BACKEND` 未設），不實際操作節點；真 k8s 路徑待環境變數配置後另行驗證。
  2. `/healthz`、`/api`、`/v1/me`、`/v1/domains` 非本後端路由（404），文件／前端串接時應以 §三 之實際路徑為準。
  3. `console.hwyuan.uk/api/*` 路徑未代理到後端（404），本測全程走 port-forward 直連。
  4. Rate limit（120/min/IP）未觸發；本測約 50 次呼叫。
