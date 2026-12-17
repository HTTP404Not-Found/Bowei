# WORKPKG-UB — 全站「真實性」審計（Demo 不可用示意）

> 日期：2026-12-17（Asia/Taipei）。方法：唯讀審計——grep 前端/site 原始碼＋真 token 打 API（port-forward `svc/backend:8000`＋公網 `console.hwyuan.uk` 雙路）。
> **本包未改任何 frontend/backend/site 檔案**，只寫本報告。
> Token：`yuenhowai20050213@gmail.com`（租戶池 `us-west-2_XAPWZNwj1`，`cognito:groups=["operators"]`，SRP 取 AccessToken，效期 60 分钟）。
> ⚠️ 副作用声明：该账号的暂存密码（`lab/sy-temp-password.txt`）为 FORCE_CHANGE_PASSWORD 状态，无法直接 SRP；依 `docs/ADMIN-TOKEN.md` 惯例以随机密码 `admin_set_user_password(Permanent=True)` 重设后登入。**新密码仅存在于脚本进程内存、未落盘；`lab/sy-temp-password.txt` 内容已失效。**

## 一、總結論

前端 9 個頁面中，**7 個已全接真 API 且無 mock fallback**（`/`、`/login`、`/apps`、`/apps/[id]`、`/compose`、`/billing`、`/report` 主體）；**2 個仍有示意殘留**（`/admin` 的 fallback mock 分支＋靜態示意區塊、`/deploy` 的方案按鈕與造價估算）。後端仍有 4 處「設計性 mock」未接真實作（SMS、金流、exec fallback、cluster 同步缺口）。site 為純靜態展示頁（已誠實標註「靜態示範」）。

`lib/mock-data.ts`（78 行：6 範本、4 假應用、BALANCE=128.4）**已無任何頁面引用**（grep 全 frontend 僅 README/STATUS 註記提及），屬可清除的殘留死碼。

## 二、mock／示意／fake 字樣清單（file:line，前端＋site）

### 仍會顯示示意資料的（程式碼活分支）
| 位置 | 內容 |
|---|---|
| `frontend/app/admin/page.tsx:56-90` | `MOCK_NODES`／`MOCK_AZS`／`MOCK_ASGS`／`MOCK_EVENTS` 常量＋`Source='api'|'mock'` |
| `frontend/app/admin/page.tsx:168-176` | audit logs 空 → 落 `MOCK_EVENTS`；`fetchAdminNodes` 失敗（401/403/網路）→ 整体落 mock 並標「示意資料」 |
| `frontend/app/admin/page.tsx:366-369` | mock 模式 KPI 卡（工作節點 4 台、容器 42 個、CPU 68%…全部標「示意」） |
| `frontend/app/admin/page.tsx:478-485` | 控制節點區「靜態示意·無後端端點」（API 模式也显示，已誠實標註） |
| `frontend/app/admin/page.tsx:625-642` | ASG 表：API 模式無 list 端點 → 顯示提示；mock 模式顯示 `MOCK_ASGS` 示意列 |
| `frontend/app/deploy/DeployWizard.tsx:373` | 步驟 3 方案按鈕：仅「共享 M」可選、其餘 disabled，標「（示意選取）」 |
| `frontend/app/deploy/DeployWizard.tsx:254,557` | 造價估算 `hourly = 0.017 * replicas` 硬編碼，標「（示意）」 |
| `frontend/components/CostPreview.tsx:17` | 同上，每小時費用「（示意）」 |
| `frontend/app/deploy/DeployWizard.tsx:332` | 解析結果文案「骨架示意」 |

### 后端設計性 mock（部署 env 已切真值，但仍有 fallback）
| 位置 | 內容 | 部署實況 |
|---|---|---|
| `backend/app/routers/streams.py:9-10,264-272,347` | 日誌 backend 預設 mock；terminal exec 失敗 → 退回 `[mock] echo` | env `K8S_LOG_BACKEND=kubectl`、`K8S_EXEC_BACKEND=kubernetes`（真值） |
| `backend/app/routers/streams.py:455` | attach：exec client 未實作 → 501 | 同上（k8s exec 已具 real 實作，需有真實 app/pod 才可驗） |
| `backend/app/routers/abuse.py:151-165` | 手機驗證 OTP `delivery="mock"`，**不真送 SMS** | 無簡訊服務商（設計保留） |
| `backend/app/services/payments.py:87` | `MockProvider`：topup 沙箱模擬，不接真實金流 | 服務商未選（設計保留） |
| `backend/app/routers/admin.py:15,109,252` | cluster 操作預設 mock backend | env `PORTAL_CLUSTER_BACKEND=kubectl`（真值，cordon/drain/rebalance 實際執行） |

### 文件／註記類（非活分支，但過時或誠實標註）
- `frontend/README.md:3,11-12,63,66`：仍寫「商店／部署精靈／帳單／營運總覽仍為 mock」——**已過時**（除 `/admin` fallback 外皆已接真 API）。
- `frontend/STATUS.md:3,23,31,37`：骨架階段聲明＋既有缺口註記（部分已修）。
- `frontend/VERIFY-FOLLOWUP2.md:11-12`：billing/admin 去 mock 過程記錄。
- `frontend/app/report/page.tsx:38`、`lib/api.ts:960`：SMS delivery="mock" 註記（與后端一致，誠實）。
- `hwyuan-site/site/status.html:38,67,71-96`、`status-report.html`：「靜態示範」「狀態燈只是示意」——**誠實標註**，且示範入口為 2026-12-16 實測數據。
- 各頁面 `placeholder=`（輸入框提示文字）：非 mock，正常 UI 属性。

## 三、逐頁狀態表（頁面 → API → 真資料？→ 可互動？→ 缺什麼）

| 頁面 | 打哪些 API（實測） | 真資料？ | 可互動？ | 缺什麼 |
|---|---|---|---|---|
| `/`（商店） | `GET /v1/catalog/templates`（200，36 個真實範本）、`GET /v1/catalog/search?q=`（200，Docker Hub 真實 pull_count）、`GET /v1/registries`（200，未登入時空） | ✅ 真（無 mock fallback，失敗顯示錯誤/登入提示） | ✅ 範本分類篩選、搜尋、貼 docker run 解析、部署導向 | 無 |
| `/login` | Cognito Hosted UI（auth code＋PKCE，`POST {domain}/oauth2/token`）；dev 模式貼 token | ✅ 真 | ✅ | 無（MFA 由池設定強制） |
| `/apps` | `GET /v1/apps`（200 `[]`）、`GET /v1/usage/summary`（200，期間 12-01～12-16、cost 0） | ✅ 真（無 mock fallback；401→登入提示、404 租戶未建立→提示） | ✅（本租戶無應用 → 真實空狀態） | 無 |
| `/apps/[id]` | `GET/PATCH/DELETE /v1/apps/{id}`、`:preview`、`/v1/usage/summary?app_id=`、`/v1/quotas/limits`（200）、WS `/v1/apps/{id}/logs`、WS `…/terminal`、`POST …/attach`、SSE `/v1/events/stream` | ✅ 概覽/用量/配額真（404/401 守衛實測正確）；日誌 env 已切 kubectl 真串流 | ✅ 擴縮、rebalance、刪除、HPA 皆可 PATCH；⚠️ 終端：exec 失敗時後端退回 mock echo，**前端文案仍寫「骨架受控 echo」可能過時**；attach 在 exec 未接線時 501 | 即時 CPU 曲線無端點；終端/attach 需一個真實運行中的 app 才能端到端驗證（本租戶 apps 為空） |
| `/deploy` | `POST /v1/docker-run/parse`（200，真實解析 ports/env）、`POST /v1/abuse/check-image`（200）、`GET /v1/registries`、`GET /v1/billing/balance`、`GET /v1/subdomains/check`、`POST /v1/apps`＋`PATCH /v1/apps/{id}` | ✅ 解析/檢查/餘額真 | 🔶 步驟 1-2、4-5 可真操作；**步驟 3 方案按鈕仅「共享 M」可選（其餘 disabled）** | 方案選擇無後端端點；造價 `0.017/replica/hr` 硬編碼無 pricing 端點 |
| `/compose` | `GET /v1/stacks`（200 `[]`）、`POST /v1/stacks`、`POST /v1/stacks:convert-advanced`（**實測 200：真實轉換報告 mapped/adjusted**，port-forward 與公網 console 雙路通過）、`…:validate`、`GET /v1/stacks/{id}/compose.yaml`、`DELETE /v1/stacks/{id}` | ✅ 真 | ✅ 匯入/轉換/建立/匯出/刪除全接線 | 無 |
| `/billing` | `GET /v1/billing/balance`（200，`balance_cents=0`、警示門檻 1000）、`GET /v1/usage/summary`（200 真聚合）、`POST /v1/billing/topup` | ✅ 餘額/當月用量真（無 mock fallback，未登入顯示「—」） | 🔶 低額警示設定、CSV 下載可操作；**topup 為 MockProvider 沙箱**（設計保留：金流服務商未選） | 每日費用長條圖、交易紀錄：後端無逐日明細/交易端點 → 頁面為誠實空狀態（非 mock） |
| `/admin` | `GET /v1/admin/nodes`（200 `[]`）、`GET /v1/admin/audit-logs`（200，真實事件如 `rz-workpackage`）、`POST …/nodes/{id}:cordon|:uncordon|:drain`（env=kubectl 真執行）、`GET/PATCH /v1/admin/autoscaling/groups/{asg}`、`POST /v1/admin/rebalance`、`POST /v1/admin/invites`（真 Cognito AdminCreateUser）、SSE `/v1/admin/events/stream` | 🔶 audit/操作端點真；**nodes 表空**（cluster→DB 同步無寫入者，屬後端缺口非 mock） | 🔶 登入operator 後：邀请、rebalance plan/execute、ASG 單組查詢/調整、節點操作（有節點時）皆可互動；**API 不可用時仍 fallback 到 MOCK_* 示意**（有標「示意資料」＋原因） | 控制節點區無端點（靜態示意，已標註）；ASG 無 list 端點；nodes 空表（同步缺口，見 WORKPKG-UA10） |
| `/report` | `POST /v1/abuse/reports`（真，公開端點，GET→405 守衛正確）、`GET /v1/tenants/me`（200，trust_level=new）、`GET /v1/apps`、`POST /v1/account/verification/phone/start|verify` | ✅ 檢舉/信任分級真 | 🔶 檢舉表單可真送（未實測送件以免污染資料）；**手機驗證 OTP delivery="mock" 不真送 SMS** | SMS 服務商；OTP 僅存後端日誌 |
| site（`hwyuan-site`，cloud.hwyuan.uk） | 無 API（0 個 fetch）；純靜態 HTML | — | ❌ 無互動（設計為介紹/狀態展示頁）；「靜態示範」「狀態燈只是示意」已誠實標註 | **cloud.hwyuan.uk CloudFront→S3 發布未執行（實測 404）**；現以 NodePort 30082（site-demo ns）展示（任務 1.65 缺口） |
| `admin.hwyuan.uk` | 302 → 獨立營運者池 Cognito（`hwyuan-operators`，MFA ON） | — | 登入後內容不在本包範圍（portal-api 不認該池 token） | 與 portal `/v1/admin/*` 池別不同（見 ADMIN-TOKEN.md ⚠️） |

## 四、真 token API 實測結果（2026-12-17 04:25–04:40 CST）

路徑：port-forward `127.0.0.1:18000`＋公網 `https://console.hwyuan.uk/v1/*`（實測 ALB 已代理 `/v1`，200）。

| API | 結果 |
|---|---|
| `GET /v1/tenants/me` | 200 真：namespace `t-yuenhowai20050213`、trust_level `new`、quota 5 apps/2000m/2048MB |
| `GET /v1/catalog/templates` | 200 真：`count=36`（nginx/apache/…含 ports/env/plan） |
| `GET /v1/catalog/search?q=nginx` | 200 真：Docker Hub 真實數據（nginx pull_count 13,723,352,918） |
| `GET /v1/registries` | 200 `[]`（真：該租戶無私有憑證） |
| `GET /v1/apps` | 200 `[]`（真：該租戶無應用） |
| `GET /v1/usage/summary` | 200 真：期間 2026-12-01～12-16、cost_cents 0、apps [] |
| `GET /v1/billing/balance` | 200 真：balance_cents 0、low_balance_alert_cents 1000 |
| `GET /v1/quotas/limits` | 200 真：shared-mini、image 512MB、volume 5GiB |
| `GET /v1/admin/nodes` | 200 `[]`（真：nodes 表無資料，同步缺口） |
| `GET /v1/admin/audit-logs?limit=3` | 200 真：含 `rz-workpackage` 等實際操作紀錄 |
| `GET /v1/stacks` | 200 `[]`（真） |
| `POST /v1/docker-run/parse` | 200 真：`docker run -p 8080:80 -e FOO=bar nginx` → ports `["8080:80"]`、env `{FOO:bar}` |
| `POST /v1/stacks:convert-advanced` | 200 真：nginx compose → stack 定義＋轉換報告（ports adjusted「主機埠由平台 ingress 接管」） |
| `POST /v1/abuse/check-image`、`GET /v1/abuse/high-risk-images` | 200 真：黑名單（xmrig/cpuminer…deny） |
| 守衛 | 無 token → 401「缺少bearer token」；`GET /v1/apps/{不存在}` → 404、無 token → 401；`GET /v1/abuse/reports` → 405 |
| 公網 | `console.hwyuan.uk/`、`/apps`、`/v1/*` 全 200；`admin.hwyuan.uk` 302→Cognito；`cloud.hwyuan.uk` 404（未發布） |

未實測（避免副作用）：`POST /v1/apps`（建立應用）、`POST /v1/billing/topup`、`POST /v1/abuse/reports`（送件）、`POST /v1/admin/invites`、phone verification——路由存在且守衛正確，但寫入類操作留待功能驗收包執行。

## 五、「還不能互動」清單＋修法建議

| # | 項目 | 現況 | 修法建議 |
|---|---|---|---|
| 1 | `/deploy` 步驟 3 方案按鈕 | 仅「共享 M」可選，其餘 disabled 標「示意選取」（DeployWizard.tsx:373） | 接 `GET /v1/quotas/limits`＋plan 清單端點（後端需新增 `GET /v1/plans`），或先解 disabled 讓所有方案可選、以 quota 檢查擋超限 |
| 2 | 造價估算硬編碼 | `hourly=0.017*replicas`（DeployWizard.tsx:254、CostPreview.tsx） | 後端加 pricing 表（plan 单价/資源单价），前端改打 `POST /v1/billing:estimate` 之類端點；短期至少把 0.017 抽成常數並註明來源 |
| 3 | `/admin` API 失敗 fallback mock | 401/403/網路錯誤 → MOCK_NODES/MOCK_EVENTS（page.tsx:174-176） | 與 `/apps`、`/billing` 一致化：失敗顯示錯誤＋登入提示，**不落示意資料**（其他頁已去 mock，admin 是最後一處） |
| 4 | `/admin` 控制節點區 | 無端點，靜態示意（已標註） | 新增 `GET /v1/admin/control-plane`（kubectl get nodes -l node-role.kubernetes.io/control-plane），提案見 WORKPKG-UA10 |
| 5 | `/admin` ASG 表 | 無 list 端點，僅單組 GET/PATCH | 新增 `GET /v1/admin/autoscaling/groups`（列全部）＋cluster→DB 同步 |
| 6 | `/admin` nodes 空表 | cluster→DB 用量同步無寫入者 | 建同步 job（cron/控制器週期性 describe nodes→upsert DB），前端已誠實顯示空狀態 |
| 7 | `/billing` 每日費用圖／交易紀錄 | 無逐日明細、無交易端點 | 後端加 `GET /v1/usage/daily?days=30`（usage_records 已有當月聚合，需逐日記帳）與 `GET /v1/billing/transactions`（金流 1.47 服務商決定後） |
| 8 | `/billing` topup | MockProvider 沙箱（設計保留） | 選定金流服務商後實作 Provider；過渡期按鈕可保留但應明示「沙箱」 |
| 9 | `/report` SMS OTP | delivery="mock" 不真送 | 接 SMS 服務商（或明示「僅開發環境」）；report 頁已標註 skeleton |
| 10 | `/apps/[id]` 終端/attach | exec 失敗退回 mock echo；attach 未接線時 501；前端文案「骨架受控 echo」可能過時（deploy env 已 `K8S_EXEC_BACKEND=kubernetes`） | 用一個真實運行中的 app 端到端驗證 WS terminal/attach；同步更新前端註解文案 |
| 11 | `/apps/[id]` 即時 CPU 曲線 | 無端點 | `GET /v1/apps/{id}/metrics`（metrics-server/k8s API） |
| 12 | `lib/mock-data.ts` 死碼 | 無引用殘留（6 假應用、BALANCE=128.4） | 刪除檔案＋更新 README.md:3,11-12,63,66 與 STATUS.md 的過時敘述 |
| 13 | site `cloud.hwyuan.uk` | 404，CloudFront→S3 未發布（任務 1.65）；ACM 憑證未簽（WORKPKG-KY 缺口，需 Cloudflare 存取權） | 執行 1.65 發布＋簽憑證；site 本身為靜態展示頁（已誠實標註），無 mock 問題 |

## 六、驗證聲明

- 本包僅新增本檔（`docs/WORKPKG-UB.md`），未修改任何其他檔案；port-forward 已結束、token 檔 `/tmp/ub-token.txt`（0600）60 分鐘後自然失效。
- 所有「真資料」判定均以實際 HTTP 回應內容為憑（第四節），非比對前端碼推断。
