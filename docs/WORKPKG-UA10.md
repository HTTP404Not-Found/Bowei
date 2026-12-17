# WORKPKG-UA10（2026-12-17）：1.43c 前端營運總覽收尾

> 任務：UA10｜hwyuan-portal/frontend：1.43c——補齊四個殘缺缺口（節點用量數字真接、容器方塊依租戶著色、控制節點區靜態、ASG 表靜態）。
> 範圍聲明：只改 `hwyuan-portal/frontend/**`（`app/admin/page.tsx`、`lib/api.ts`、`STATUS.md`）與本檔；**未改 STATUS-MATRIX.md**；未刪除或搬移任何檔案；未寫入任何金鑰。
> 環境：KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml（集群 2026-12-17 實測可用，與 OF 包「2026-12-16 19:26 中斷」時點不同——節點 AGE 12–24h，集群應已重建）。

## 一、調查結論（殘缺根因）

1. **「數字未接」根因是兩層**：
   - production backend（ns `hwyuan-portal`，pod 內 `/data/app.db`）實測 `nodes`、`autoscaling_groups` 兩表皆 **0 筆**（schema 已含 1.54 用量欄位）→ `GET /v1/admin/nodes` 回 `[]` → 前端必然 fallback mock。
   - 全 repo 查無 cluster→DB 用量同步寫入者（OF／MV 已證；本包再次確認 `PORTAL_CLUSTER_BACKEND=kubectl` 只用於 cordon/drain/rebalance 的執行面，無讀取同步面）。
2. **NodeOut 無 requests 欄位**（`backend/app/schemas.py` NodeOut：僅 capacity／used／pod_count／zone）→「要求與實際用量並列」的要求側無資料來源。
3. **無 per-node pods 端點**（NodeOut 僅 pod_count 聚合）→ 容器方塊無法依租戶著色。
4. **無控制節點狀態端點**；集群確有 control-plane 節點（ip-172-31-8-178，us-west-2c，roles control-plane,etcd）。
5. **無 ASG list 端點**（僅單組 `GET/PATCH /v1/admin/autoscaling/groups/{asg_name}`）。
6. 集群實測（2026-12-17）：5 節點全 Ready（4 工作＋1 控制面），RKE2 v1.37.3+rke2r1；`kubectl top nodes` 可用（metrics-server 正常）：
   - ip-172-31-0-41（us-west-2c）501m/25%、3474Mi/44%
   - ip-172-31-30-184（us-west-2b）276m/13%、3976Mi/50%
   - ip-172-31-38-199（us-west-2a）547m/27%、3992Mi/51%
   - ip-172-31-6-23（us-west-2c）113m/5%、2402Mi/30%
   - ip-172-31-8-178（control-plane,etcd）539m/33%、4356Mi/63%
7. production backend `APP_ENV=production` → X-Test-Sub 停用，`/v1/admin/*` 需真 Cognito 營運者 JWT（operator_group 成員）；本機無法直接 curl production API（未持憑證，亦不猜測）。
8. 枝節觀察：ns `hwyuan-portal` 的 `ecr-secret-refresh` CronJob 有 3 個 Error／2 個 Completed pod——屬其他工作包範疇，僅記錄。

## 二、前端改了什麼（能補就補；不做假數據）

### `app/admin/page.tsx`
1. **節點卡「要求用量」列**（DoD「要求與實際用量並列」的要求側）：如實顯示「要求 CPU —　記憶體 —（NodeOut 無 requests 欄位，後端缺口）」＋hover 缺口說明（UA10-B1）。實際用量列加註「以上為實際用量／容量」。
2. **節點卡「容器方塊」格線**（DoD「容器方塊」）：以 `pod_count` 渲染 10px 方塊（上限 30，溢出顯示「＋N」；0 時顯示「無容器（或 cluster 尚未同步）」）。依租戶著色＋點擊看 Pod 需 UA10-B2 端點，目前中性色＋hover 缺口說明。
3. **誠實空狀態**：API 可連線但 nodes 回空 list 時——KPI 顯示「工作節點 0 台／容器 0 個／CPU —／記憶體 —」＋banner 說明「nodes 表為空、cluster→DB 同步無寫入者、集群實際狀態以 kubectl 為準」。修正原「空 list 落入 mock 示意 KPI＋空 AZ 欄」的混排誤導狀態（`data-testid="nodes-empty-banner"`）。
4. **ASG 表改查詢結果驅動**（API 模式）：新增 `asgRows` state；「查詢」／PATCH 成功後 upsert 列；`node_ids` 與節點清單交叉對照顯示節點名稱（hover 顯示可用區）；空表顯示提示「後端無 ASG list 端點（UA10-B4），請輸入名稱查詢」。mock 模式保留示意列（`MOCK_ASGS`，標「示意」）。欄位調整：可用區欄→「節點／可用區」。
5. **重新平衡面板 ASG 輸入加 datalist**：已查詢過的 ASG 名稱作為候選（`#asg-name-options`）。
6. **控制節點區標註**：標題加「（靜態示意·無後端端點）」＋註記「固定示意文字、非即時數據，不得作為營運決策依據；提案 GET /v1/admin/control-plane（UA10-B5）」。
7. 檔頭註補 WORKPKG-UA10 段落。

### `lib/api.ts`（僅註記，無型別／行為變更）
- `ApiNode` 註記修正（原註「含要求與實際用量」不實）：NodeOut 無 requests（UA10-B1）、無 per-node pods（UA10-B2）。
- `fetchAdminNodes` 註記：production 實測（2026-12-17）回空清單（UA10-B1/B3）。
- `ApiAsg` 註記：後端無 list 端點（UA10-B4）。

### `STATUS.md`
- 1.43c 節新增 UA10 條目；總結新增 UA10 回填段。1.43c 維持「部分」（DoD「數字與 kubectl 一致」需後端閉合）。

## 三、後端缺口規格（供後續後端工作包；本包未改任何後端檔案）

| 編號 | 缺口 | 提案規格 |
|---|---|---|
| **UA10-B1** | Node 無 requests 欄位 | `models.Node` 加 `cpu_requested_millicores: int = 0`、`memory_requested_mb: int = 0`（alembic migration）；`schemas.NodeOut` 同步加欄（optional，預設 0 向後相容）；資料來源：cluster 同步（見 B3）聚合各 pod `resources.requests`（`kubectl get pods -A -o json` 的 requests.cpu/memory，排除 kube-system 或 separately 標記） |
| **UA10-B2** | 無 per-node pods 端點 | `GET /v1/admin/nodes/{node_id}/pods`（require_operator）→ `[{name, namespace, tenant_id?, app_id?, cpu_millicores, memory_mb, phase}]`；tenant 著色來源：pod label（部署時已帶 tenant/app label 者）join `apps` 表；前端即可實作租戶著色方塊＋點擊看 Pod（ui-plan 畫面 3） |
| **UA10-B3** | cluster→DB 用量同步無寫入者（**根因**） | 週期性同步器（背景任務或 CronJob）：`kubectl top nodes` → `cpu_used_millicores`／`memory_used_mb`；`kubectl get nodes -o wide/json` → name/zone/instance_type（tags）/status；聚合 pods → `pod_count`（與 B1 的 requests 聚合同一次完成）；upsert `nodes` 表（以 name 為唯一鍵）。此項完成後「畫面數字與 kubectl 一致」才可驗收 |
| **UA10-B4** | 無 ASG list 端點 | `GET /v1/admin/autoscaling/groups`（require_operator）→ `[AsgOut]`（按 asg_name 排序）；前端 ASG 表即可自動全量渲染，不再依賴逐名查詢 |
| **UA10-B5** | 無控制節點狀態端點 | `GET /v1/admin/control-plane`（require_operator）→ `{nodes: [{name, zone, ready, api_ok, etcd_ok, volume_gb, last_s3_snapshot}], platform_pods}`；資料來源：control-plane 節點（roles 含 control-plane）健康＋etcd member list＋快照排程狀態；前端控制節點區即可改真實數據 |

優先級建議：B3（根因，解「數字未接」）＞ B1（DoD 明文「要求與實際並列」）＞ B4（表格全量）＞ B2（著色方塊）＞ B5。B3 完成後，前端現有代碼無需再改即可顯示真實數字（已驗證）。

## 四、驗證

1. `npx tsc --noEmit` → **exit 0**。
2. `npm run build` → **exit 0**（10 routes；/admin 9.23 kB，含 UA10 新增渲染）。
3. **執行期 smoke**（本機，不改 repo 檔案；脚本放 scratch）：
   - 暫態後端：掛真實 `app.routers.admin` router＋`dependency_overrides[require_operator]`＋暫態 sqlite；seed 4 節點（數字取自 2026-12-17 `kubectl top nodes`）＋1 ASG（node_ids 交叉對照）。
   - 前端：`BACKEND_URL=http://127.0.0.1:8010 npm run build` → `next start -p 3100`，瀏覽器實測：
     - 空 nodes：banner（`nodes-empty-banner`）＋KPI「工作節點 0 台」＋ASG 空表提示 ✅
     - seed 後：KPI「工作節點 4 台」「CPU 用量 9%」（1437m/16000m 真實加總）、4 張節點卡、容器方塊 17 格（6+2+4+5）、要求列「要求 CPU —」✅
     - ASG「查詢」：表列 `shared-workers | 1 | 4 | 2 | ip-172-31-0-41、ip-172-31-30-184`（hover「可用區：us-west-2c、us-west-2b」）、datalist 含 shared-workers ✅
     - 控制節點區「靜態示意·無後端端點」標註渲染 ✅
   - smoke 後已還原：kill 兩背景程序、以預設 BACKEND_URL 重新 build（`.next/routes-manifest.json` 確認無 127.0.0.1 殘留）。
4. ⚠️ **發現（環境性，非本包引入）**：`next dev` 與 WORKPKG-RO 的 nonce CSP 不相容——dev HMR 使用 eval，被 `script-src 'self' 'nonce-…'` 封鎖（CDP 擷取 `EvalError`＋`securitypolicyviolation`），頁面停在 SSR 狀態不 hydrate。production build（無 eval）正常。本機驗證一律用 `next start`；建議後續工作包 consideration：middleware 於 `NODE_ENV=development` 時改用 `unsafe-eval`（或文件註記）。

## 五、結論

- 1.43c 前端側可補項已全部補齊（要求列、容器方塊、誠實空狀態、ASG 查詢驅動表、控制節點標註、datalist）；「數字與 kubectl 一致」與「容器方塊租戶著色」前端側無法閉合，殘餘缺口全屬後端 UA10-B1～B5（規格已寫明）。
- 1.43c 狀態維持「**部分**」（未改 STATUS-MATRIX.md；升等與否由母體決定）。
- 本包無失敗項目需標「待處理」。

---

# 第二期（2026-12-17，擴大範圍指示）：admin 分頁拆真路由＋全頁接真 API＋映像上線

> 指示：TB 已通（admin.hwyuan.uk → IngressRoute → frontend:3000；backend v10 支援 ALB x-amzn-oidc-accesstoken 驗簽）。本期把 AdminShell 死連結分頁做真：拆路由、各頁接真 API、移除 mock fallback、tsc/build → 映像 → rollout、真 token 驗 200。
> 範圍聲明：仍只改 `hwyuan-portal/frontend/**`＋本檔；未改 STATUS-MATRIX.md；未刪除或搬移檔；未寫入任何金鑰（驗證用 token 存 scratch、60 分鐘效期、用後刪除）。

## 六、第二期做了什麼

### 路由拆分（AdminShell 死連結 → 真路由＋高亮）
- `components/AdminShell.tsx`：nav 改 `ADMIN_NAV` 五項真路由（營運 `/admin`、節點總覽 `/admin/nodes`、租戶 `/admin/tenants`、濫用處理 `/admin/abuse`、稽核 `/admin/audit`）；`usePathname` 精確比對高亮（aria-current="page"＋粗體底線）。
- `components/AdminStates.tsx`（新增）：共用 `LoadingBox`／`ErrorBox`（如實顯示錯誤＋重試）／`EmptyBox`（如實「尚無資料」＋缺口註記）／`fmtTime`／`fmtDateTime`。
- IngressRoute 無需改（TB 的 admin-ingressroute host 全捕：`/`→rewrite `/admin`、`/v1/*`→backend、其余→frontend）。

### 各頁接真 API（移除 mock fallback）
- `app/admin/page.tsx`（營運）：KPI（GET /v1/admin/nodes 加總）、控制節點區（靜態示意·UA10-B5 註記）、重新平衡面板（POST /v1/admin/rebalance 全動作＋moves/moved_nodes＋pause/resume 按鈕）、事件時間軸（GET /v1/admin/audit-logs 最新 20 筆＋SSE /v1/admin/events/stream toggle）、邀請表單（POST /v1/admin/invites）。**MOCK_NODES／MOCK_EVENTS／MOCK_ASGS／mock 分支全部刪除**；只有 loading／error／empty／data 四態。
- `app/admin/nodes/page.tsx`（節點總覽，新增）：AZ 欄＋節點卡（實際用量列、要求列 UA10-B1 缺口註記、容器方塊 UA10-B2 註記、cordon／uncordon／drain → POST /v1/admin/nodes/{id}:cordon|:uncordon|:drain，就地更新狀態）、ASG 表（查詢結果驅動＋PATCH 調整＋node_ids 交叉對照）。
- `app/admin/tenants/page.tsx`（租戶，新增）：**deployed backend v10 路由表實測無租戶清單端點**（僅 POST ""、GET /me、GET /{username}）→ 清單區如實顯示 405/404＋缺口說明（提案 **UA10-B6**：GET /v1/admin/tenants）；另提供「依 username 查詢」（GET /v1/tenants/{username}，真實存在端點）顯示 TenantOut 全欄位。
- `app/admin/abuse/page.tsx`（濫用處理，新增）：GET /v1/admin/abuse-reports（status 過濾＋limit）；結案 POST /v1/admin/abuse-reports/{id}:resolve（resolved／dismissed＋選填 note，就地更新列；409 如實顯示）。
- `app/admin/audit/page.tsx`（稽核，新增）：GET /v1/admin/audit-logs（limit 20/50/100/500，最新在前；時間／actor／action／target／tenant）。
- `lib/api.ts`：新增 `ApiAdminTenant`／`fetchTenantByUsername`／`fetchTenantList`（註記 404/405 為已知缺口 UA10-B6）／`ApiAdminAbuseReport`／`fetchAdminAbuseReports`／`resolveAdminAbuseReport`。全部經 `request()` 自動帶 Authorization（sessionStorage token）；ALB 路徑由 backend v10 驗 x-amzn-oidc-accesstoken 中繼，前端無需再處理。

### 驗證（第二期）
1. `npx tsc --noEmit` exit 0；`npm run build` exit 0——**12 routes**：/admin 6.97 kB、/admin/abuse 3.26、/admin/audit 2.62、/admin/nodes 4.87、/admin/tenants 3.08。
2. 本機 smoke（暫態後端掛真實 admin＋tenants router、seed 4 節點/1 ASG/1 租戶/1 檢舉/1 稽核；production build `next start`）實測：
   - /admin：KPI「工作節點 4 台」、事件時間軸顯示 seed 稽核、nav 五個真 href、「營運」高亮。
   - /admin/nodes：4 張節點卡、容器方塊 17 格、要求列、3 個 AZ 欄、「節點總覽」高亮；**cordon 點擊 → 狀態就地轉 cordoned、出現 uncordon 按鈕**（寫入路徑通）。
   - /admin/tenants：GET /v1/tenants → 405 如實顯示＋缺口 box；「查詢 demo」→ TenantOut 全欄位正確渲染。
   - /admin/abuse：1 列顯示；**「結案」點擊 → status 轉 resolved、handled_by＋resolved_at 就地更新**（寫入路徑通）。
   - /admin/audit：1 列正確渲染、「稽核」高亮。
3. **真 token 驗 200**（deployed 環境、經 traefik IngressRoute 真路徑，port-forward svc/traefik）：
   - 無 token `GET /v1/admin/nodes` → **401**（正確拒絕）。
   - 租戶池 SRP 核發 access token（test@example.com，cognito:groups=['operators']，隨機密碼未顯示未記錄；lab/cognito-test 團隊既有流程；operators 群組為既有群組、test 用戶重新加入）→ `GET /v1/admin/nodes` → **200 `[]`**（production nodes 表空——UA10-B3 缺口，非前端問題）。
   - 頁面：`/admin` 200（舊映像）；`/admin/nodes` 等 404（舊映像無新路由——rollout 後復驗）。
   - operators 池（us-west-2_zc4kk53iw）ops-admin 群組存在、ops-test@hwyuan.uk ∈ ops-admin（ALB E2E 路徑的群組映射前提成立）；ALB 前門 E2E（瀏覽器 Cognito＋MFA 登入）仍需用戶/TA 實測（同 TB 結論）。
4. 映像與 rollout：見下方「七、映像／rollout」。

## 七、映像／rollout（第二期）

- 映像：`hwyuan-portal-frontend:ua10-20261217`（docker buildx --platform linux/amd64，宿主 aarch64 交叉建置，605s；build context 為 04:57 快照——含同樹 concurrent worker 之 DeployWizard／CostPreview 改動，當時 tsc/build 已通過；如該 worker 後續再改需自行重建）。
- ECR push digest：`sha256:2e9bbeb566bb66adfac34332d88612a52de939eb7b3837f078d3c9a03a00b249`（manifest list； amd64 層 sha256:653667475d97 等）。
- rollout：frontend Deployment **非 Argo 管理**（platform-portal 僅含 backend/namespace/rbac）→ `kubectl set image deploy/frontend`（digest 釘選）→ `rollout status` successfully rolled out；新 pod `frontend-585bdd4684-m8m8q` Running。
- rollout 後復驗（port-forward svc/traefik、Host: admin.hwyuan.uk，即 TB IngressRoute 真路徑）：
  - 頁面 `/`、`/admin`、`/admin/nodes`、`/admin/tenants`、`/admin/abuse`、`/admin/audit` → **全部 200**；SSR 內容含新頁標題（營運總覽＋重新平衡面板／節點總覽：可用區、節點卡與 ASG／依 username 查詢／濫用處理／稽核）。
  - 真 token（租戶池 SRP、groups=['operators']）：`/v1/admin/nodes` → **200 `[]`**（production nodes 表空＝UA10-B3）；`/v1/admin/audit-logs?limit=5` → **200 真實資料**（actor：rz-workpackage 等）；`/v1/admin/abuse-reports` → **200 `[]`**；`/v1/tenants/demo` → **404「租戶不存在」**（如實）。
  - 無 token `/v1/admin/nodes` → **401**（正確拒絕）。
  - ALB 前門（瀏覽器 Cognito＋MFA）E2E 仍需用戶/TA 實測（operators 池 ops-admin 群組映射前提已確認成立）。
- 驗證用 token 已刪除（scratch、60 分鐘效期）；port-forward 已關閉。

## 八、第二期後端缺口彙整（新增）

| 編號 | 缺口 | 提案 |
|---|---|---|
| **UA10-B6** | 無租戶清單端點（/admin/tenants 清單區因此只能顯示缺口狀態） | `GET /v1/admin/tenants`（require_operator）→ `[TenantOut]`（依 username 排序；可加分頁）。deployed v10 路由表實測：/v1/tenants 僅 POST／GET /me／GET /{username} |

（UA10-B1～B5 同第一期；B3 cluster→DB 同步仍為「數字與 kubectl 一致」根因。）

## 九、環境观察（非本包引入）

- 驗證期間集群容量緊張：us-west-2c 兩工作節點 CPU requests 86%／76%，backend pod 一度 Pending／OutOfcpu（concurrent worker 的測試负载 sysbox-smoke-ua14 等所致，其清理後自行恢復 Running）；backend Deployment 有 concurrent worker 的 RS churn（8d8bd6f99 短暫出現後縮回）。本包未動 backend。
- `lab/admin-token.txt`（舊租戶池 token）已過期（exp 2026-12-16）；本期改用 SRP 即時核發短期 token（scratch 存檔、用後刪除）。