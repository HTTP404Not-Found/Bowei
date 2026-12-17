# 工作包 KC：1.33 新租戶建立流程 E2E（建 tenant → ns/配額 → 首登）

> 執行日期：2026-12-16（Asia/Taipei）
> 承接：`docs/WORKPKG-CO.md`（1.33 後端落點）、`docs/WORKPKG-HD.md`／`docs/WORKPKG-HV.md`（真 JWT E2E 先例）。
> 範圍：**本包未修改任何 repo 原始碼**（純 E2E 驗證＋新增本檔）；可建測試租戶 → 已建。未刪除或搬移任何檔案；未寫入任何金鑰、token 或密碼值（Cognito 測試使用者密碼隨機產生、僅存程序記憶體、未落地）。
> 環境：`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`；ns `hwyuan-portal`；backend image `sha256:d71682ff…3ac3d76`（HD v5，與 HV 同期）；Cognito 池 `us-west-2_XAPWZNwj1`、client `43imsqu445q9202lagpnidgnu1`；`lab/cognito-test/.venv`（pycognito／boto3／httpx）。
> 測試腳本：Hermes scratch `kc_local_e2e.py`、`kc_cluster_e2e.py`、`kc_tenant_values.yaml`（不進 repo）。
> 全域規則：繁體中文臺灣用字；不寫金鑰；同一步驟失敗 3 次即停手。

## 一、結論

1. ✅ **本機端 E2E（真 uvicorn＋httpx，sqlite 暫存 DB）：23/23 全過**。完整走 1.33 DoD：`POST /v1/tenants` → namespace／配額／錢包就緒 → 首登 `GET /v1/tenants/me` → 負向案例（非法名稱×3、重複 username、重複 cognito_sub、無 credential）。含**無方案 fallback 路徑**（5/2000/2048）與**有方案路徑**（ORM seed `Plan(code=shared-mini)` 後配額取自方案 9/4000/8192、`plan_id` 綁定）。
2. ✅ **叢集端 E2E（真 Cognito JWT，port-forward 127.0.0.1:18134）：20/20 全過**。用**全新** Cognito 測試使用者 `kc-e2e@example.com`（別於 HD／HV 的 `test@example.com`）走完整首登流程：建租戶前 `GET /me` → 404「租戶尚未建立」→ `POST /v1/tenants`（username `kcflowuser`）→ **201**（namespace `t-kcflowuser`、trust_level `new`、配額 5/2000/2048 fallback）→ 首登 `GET /me` → **200**（id／username／namespace 一致）→ 錢包（balance 0）、`/v1/quotas/limits`（default shared-mini）、`/v1/usage/summary`、`/v1/apps`（空清單）全 200 → 負向：同 sub 重复建租戶 400「此 Cognito 帳號已建立租戶」、無 token 401、坏 token 401。
3. ✅ **cluster 端 ns／配額就緒（tenant chart 部署）已補驗**：API 建租戶只寫 DB 欄位（`namespace="t-<username>"`＋配額數字），**K8s 實際資源由 tenant chart 產出**（與 HN／KB 模式一致）。以 helm release `kc-flowuser`（`tenant-0.1.0` REV2）部署後實測：
   - ns `t-kcflowuser`：Active，labels `platform.hwyuan.uk/tenant=kcflowuser`、`tier=shared`、PSA enforce/audit/warn=privileged（〈介面定義 10〉）。
   - `resourcequota/tenant-quota`：`requests.cpu: 0/2`、`requests.memory: 0/2Gi` —— **與租戶配額一致**（quota_cpu 2000m→2 核、quota_memory_mb 2048→2Gi）；另含 storage 5Gi／pvc 10／pods 20／limits 4 核 4Gi。
   - `limitrange/tenant-defaults`、NP `tenant-baseline`、Calico GNP `t-kcflowuser-deny`（apiGroup `crd.projectcalico.org/v1`，canal）皆建立成功。
4. ✅ **既有測試基線無破壞**：`backend/.venv/bin/python -m pytest -q` → **437 passed**（1 warning；本包未改程式碼，數字為當前 HEAD 全量）。
5. ℹ️ **配額來源語意確認**：`create_tenant` 查 `Plan.code=="shared-mini"`；查無時 fallback 5/2000/2048（`app/services/tenants.py:37-46`）。**lifespan 只 `create_all`、不 seed 方案**（`app/main.py`），故叢集與本機 E2E 均走 fallback 路徑；有方案路徑以 ORM 手動 seed 驗證（本機端測項 8）。`/v1/quotas/limits` 則 independently 以 `plans.yaml` 的 `shared-mini` 為預設（`app/services/quotas.py:22` `DEFAULT_PLAN_ID`），不受 DB 未 seed 影響。

## 二、證據

### 2.1 本機端 E2E（`kc_local_e2e.py`，23/23 passed）

| # | 測項 | 結果 |
|---|---|---|
| 1 | `GET /health` | 200 `{"status":"ok","version":"0.1.0"}` |
| 2 | 建租戶前 `GET /v1/tenants/me`（X-Test-Sub dev fallback） | 404「租戶尚未建立」✅負向 |
| 3–5 | 非法名稱 `ab`／`has-dash`／`UPPER` → 400（detail 含對應原因） | ✅×3 |
| 6 | `POST /v1/tenants`（username `kce2euser`） | **201**；`namespace=t-kce2euser`、`trust_level=new` |
| 7 | 無方案 fallback 配額 | `quota_apps/cpu/memory_mb = 5/2000/2048` ✅ |
| 8 | 首登 `GET /v1/tenants/me` | **200**；id／username／namespace 與建立回應一致 |
| 9 | `GET /v1/billing/balance` | 200，`balance_cents=0`（錢包已初始化） |
| 10 | `GET /v1/quotas/limits` | 200，`plan_id=shared-mini`、`image_max_size_mb=512`、`volume_max_size_gib=5`、`requests_storage_gib=1` |
| 11 | `GET /v1/usage/summary`／`GET /v1/apps` | 200／200（空清單 `[]`） |
| 12 | 重複 username（他人 sub）→ 400「用戶名稱已被使用」 | ✅ |
| 13 | 同 sub 再建（不同 username）→ 400「此 Cognito 帳號已建立租戶」 | ✅ |
| 14 | 無 credential → 401「缺少bearer token」 | ✅ |
| 15 | ORM seed `Plan(shared-mini, 9/4000/8192)` 後新 sub 建租戶 | **201**；配額 `9/4000/8192` 取自方案；DB `tenants.plan_id` 已綁定 ✅ |
| 16 | DB 層：`tenants` 2 列（namespace `t-kce2euser`／`t-kcplanuser`）、`wallet` 2 列 balance=0 | ✅ |

### 2.2 叢集端 E2E（`kc_cluster_e2e.py`，20/20 passed）

前置：`admin-create-user kc-e2e@example.com`（臨時密碼）→ `admin-set-user-password --permanent`（隨機永久密碼，值未顯示、未記錄）→ SRP `authenticate_user` → AccessToken（僅記憶體）。

| # | 請求（真 Cognito AccessToken，除另有註記） | 結果 |
|---|---|---|
| 1 | 建租戶前 `GET /v1/tenants/me` | 404「租戶尚未建立」✅ |
| 2–4 | 非法名稱×3 → 400 | ✅×3 |
| 5 | **`POST /v1/tenants`（username `kcflowuser`）** | **201**：`id=8c90f161…`、`namespace=t-kcflowuser`、`trust_level=new`、`quota 5/2000/2048`、`created_at=2026-12-16T09:40:52Z` |
| 6 | 首登 `GET /v1/tenants/me` | **200**；id／username／namespace 與 #5 一致 |
| 7 | `GET /v1/billing/balance` | 200，`balance_cents=0` |
| 8 | `GET /v1/quotas/limits` | 200，`plan_id=shared-mini`（default fallback，同本機） |
| 9 | `GET /v1/usage/summary`／`GET /v1/apps` | 200／200（`[]`） |
| 10 | 同 sub 再建租戶 | 400「此 Cognito 帳號已建立租戶」✅負向 |
| 11 | 無 token／坏 token | 401「缺少bearer token」／401「JWT 驗證失敗: Not enough segments」✅負向 |

SUMMARY：**CLUSTER-E2E: 20/20 passed**（port-forward 測試後已關閉）。

### 2.3 cluster 端 ns／配額（helm `kc-flowuser`，tenant-0.1.0）

```text
$ helm upgrade --install kc-flowuser ./hwyuan-charts/charts/tenant -f kc_tenant_values.yaml
STATUS: deployed  REVISION: 2   # REV1 因 --set 巢狀 key 語法失敗（見 §三.2），改 values 檔成功
$ kubectl get ns t-kcflowuser --show-labels
platform.hwyuan.uk/tenant=kcflowuser, tier=shared, PSA enforce/audit/warn=privileged
$ kubectl get resourcequota,limitrange -n t-kcflowuser
resourcequota/tenant-quota   requests.cpu: 0/2, requests.memory: 0/2Gi, requests.storage: 0/5Gi,
                             limits.cpu: 0/4, limits.memory: 0/4Gi, pvc 0/10, pods 0/20
limitrange/tenant-defaults
$ kubectl get globalnetworkpolicy -n t-kcflowuser
t-kcflowuser-deny   # apiGroup crd.projectcalico.org/v1（canal）
$ kubectl get networkpolicy -n t-kcflowuser
tenant-baseline
```

ResourceQuota 數值由租戶配額注入（`requests.cpu: "2"` = quota_cpu 2000 millicores；`requests.memory: 2048Mi` = quota_memory_mb 2048），符合 chart 註解「方案配額數值由 portal-api 注入（1.53）」的語意（此處以 values 檔模擬注入）。

### 2.4 重現方式（摘要）

```text
# 本機端（无需 Cognito／叢集）
cd hwyuan-portal/backend && .venv/bin/python <scratch>/kc_local_e2e.py
# 叢集端（真 JWT；會建全新 Cognito 測試使用者＋port-forward，測試後關閉）
KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml \
  lab/cognito-test/.venv/bin/python <scratch>/kc_cluster_e2e.py
# cluster ns／配額
helm upgrade --install kc-flowuser ./hwyuan-charts/charts/tenant -f <scratch>/kc_tenant_values.yaml
```

## 三、未解決事項

1. **API 建租戶與 K8s ns 建立未自動接線**：`POST /v1/tenants` 只寫 DB（`namespace` 欄位＋配額數字），不會觸發 tenant chart 部署；cluster 端 ns／配額目前靠 helm 手動或 gitops 流程（本包以 release `kc-flowuser` 補驗）。**1.33 DoD「namespace 與配額就緒」在 API 層達成（DB 欄位＋配額數值），K8s 實際資源建立屬部署鏈（portal-api 呼叫 tenant chart 或 Argo CD ApplicationSet）尚未串接**——建议列為后续工作包。
2. **helm `--set` 巢狀 key 陷阱**：`--set resourceQuota.hard.requests.cpu=2` 會被解析成巢狀 map 導致 server-side apply 拒收（REV1 失敗）；須用 values 檔或引號 key（`--set 'resourceQuota.hard."requests.cpu"=2'`）。已改用 `kc_tenant_values.yaml`。
3. **方案未 seed 進 DB**：lifespan 只 `create_all`；`Plan` 表在叢集／本機均為空 → 新租戶一律走 fallback 配額（恰與 shared-mini 同值 5/2000/2048，語意一致但 `plan_id=NULL`）。CO 已記錄此現狀；若要 `plan_id` 實際綁定，需 seed 流程（migration 或 startup hook），屬另一工作包。
4. **sqlite `/tmp/dev.db` 為 pod 暫存**（HV §三.4 同源）：`kcflowuser` 租戶資料在 pod 重建時會丢失；正式環境需 RDS PostgreSQL。
5. **前端 UI 首登链路未測**：本包為 API＋cluster 資源層 E2E；`console.hwyuan.uk` 瀏覽器端 login→建租戶→dashboard 的完整 UI 流程不在範圍（HV §三.5 同源）。
6. **測試殘留資源（未刪除，依規則不搬移）**：Cognito 使用者 `kc-e2e@example.com`（sub `b8d143e0…`）、DB 租戶 `kcflowuser`（pod 內 sqlite）、helm release `kc-flowuser`（ns `t-kcflowuser`＋quota／limitrange／NP／GNP）保留作為持續證據；如需清理屬 owner 決定。