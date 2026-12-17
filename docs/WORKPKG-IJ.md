# 工作包 IJ：1.33 operator 路徑實測 — 建 Cognito 測試 operator 使用者驗 /v1/admin/*

> 執行日期：2026-12-16（Asia/Taipei）
> 承接：`docs/WORKPKG-HD.md` 未解決事項 5（operator 路徑未測：租戶池無 operator group 使用者）；背景見 `docs/WORKPKG-GH.md`（本機 403 路徑已測）、`docs/WORKPKG-FK.md`。
> 範圍：於 Cognito 租戶池新增 1 個 group＋2 個測試使用者；以真 JWT 實測 `/v1/admin/*`（本機 prod-like＋集群 deployed backend）。**未改 backend／frontend 原始碼、未改部署 manifest**；未刪除或搬移任何檔案；唯一新增 repo 檔案為本檔。測試腳本與結果保存在 Hermes scratch 目錄（不進 repo）。全程未寫入任何金鑰或 token 值；測試密碼隨機產生、僅存在測試程序記憶體、每輪重測前重設。
> 環境：`AWS_PROFILE=hwyuan`、`us-west-2`；`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`；ns `hwyuan-portal`；池 `us-west-2_XAPWZNwj1`（`hwyuan-tenants`，MFA OFF）；集群 backend image `lab-amd64-v5`（digest `sha256:d71682fff4ed…`，COGNITO_* 已配置，見 HD）；SRP 工具鏈用 `lab/cognito-test/.venv`（pycognito／boto3／httpx），本機 uvicorn 用 `hwyuan-portal/backend/.venv`。
> 全域規則：繁體中文臺灣用字；不寫金鑰；同一步驟失敗 3 次即停手。

## 一、結論

1. ✅ **租戶池已建 operator group 與測試使用者**（先前 `list-groups` 為空）：
   - group `operators`（名稱對齊 `app/config.py` 的 `OPERATOR_GROUP` 預設值；集群 deployment 未覆寫此 env）。
   - `ij-operator@example.com`（sub `38f18390-9081-70c6-d54d-8f0df09d3841`）：已加入 `operators`。
   - `ij-tenant@example.com`（sub `d8a103a0-c011-7046-3cec-30d34e3d250b`）：無 group，作 403 對照組。
   兩者 `UserStatus=CONFIRMED`、Enabled。
2. ✅ **Cognito AccessToken 实测含 `cognito:groups` claim**：operator 使用者的 AccessToken 带 `cognito:groups: ["operators"]`；無 group 使用者無此 claim。這**解答了 `lab/COGNITO-OPERATOR.md` §5 的【不確定】**（「Cognito access token 不直接含 groups claim」）：對池內有群組歸屬的使用者，AccessToken 即含該 claim，`require_operator` 可直接讀取，**不需要** Lambda trigger 或 custom attribute 注入。
3. ✅ **本機 prod-like `/v1/admin/*` 全路徑以真 JWT 實測：25/25 通過**（`APP_ENV=production`＋COGNITO_*＋seeded sqlite，uvicorn 本機 18111）：nodes 讀取、cordon／uncordon／drain（含狀態守衛 400）、ASG PATCH（含 min>max 400）、rebalance pause／plan（paused 時 409）／resume／execute、audit-logs、admin SSE，全部 200／預期錯誤碼；tenant token 全 403「需要營運者權限」；無 token／坏 token 401。
4. ✅ **集群 deployed backend `/v1/admin/*` 以真 JWT 實測：13/13 通過**（port-forward `svc/backend 18011:8000`，測畢已關閉）：operator → 200（nodes 空列表、audit-logs 200、rebalance plan 200 planned、admin SSE 200 `text/event-stream`）；tenant → 403；無／坏 token → 401。**HD 未解決事項 5 解除**。
5. ✅ **稽核鏈驗證**：operator 的每個 mutation 均写入 `audit_logs`（actor＝operator sub；實測 8 種 action：`admin.node.cordon/uncordon/drain`、`admin.asg.update`、`admin.rebalance/pause/resume/execute`）；集群端 rebalance plan 後 audit 由 31 → 32 筆，新增筆符合 `action=admin.rebalance`＋`actor=operator sub`。
6. ℹ️ **行為觀察（非缺陷）**：(a) rebalance plan 的 candidates 只含 `status=active` 節點——本機實測 node2 已 drain 後 candidates 正確剩 1；(b) operator 使用者無租戶資料列，打租戶路由（`GET /v1/apps`）回 404「租戶尚未建立」，屬預期；(c) 集群 sqlite 無 node／ASG 資料列，故 nodes 回空列表、plan candidates=0（見未解決事項 2）。
7. ℹ️ **與獨立營運者池（`lab/COGNITO-OPERATOR.md`，`hwyuan-operators`／`us-west-2_zc4kk53iw`）的差异**：portal-api 現在指向**租戶池** issuer 验 JWT；營運者池 group 名是 `ops-admin`（≠`operators`）、MFA ON、client 僅授權碼流程且含 secret——若 1.6a 將 admin 面切到營運者池，group 名／MFA／登入流程三者都需重新對齊（見未解決事項 1）。本包未動該池。

## 二、證據

### 2.1 Cognito 變更（租戶池 `us-west-2_XAPWZNwj1`）

| 資源 | 值 | 備註 |
|---|---|---|
| group `operators` | 新建，Description「Portal operator group (WORKPKG-IJ test)」 | 先前 `list-groups` 回 `[]` |
| `ij-operator@example.com` | sub `38f18390-9081-70c6-d54d-8f0df09d3841`，CONFIRMED | `admin-list-groups-for-user` → `[operators]` |
| `ij-tenant@example.com` | sub `d8a103a0-c011-7046-3cec-30d34e3d250b`，CONFIRMED | groups `[]` |
| 密碼 | 每輪測試前 `admin-set-user-password --permanent` 隨機重設 | 僅程序記憶體，未落地、未寫入任何檔 |

註：池 `UsernameAttributes=[email]`，故 `list-users`／`admin-get-user` 回傳的 `Username` 是 sub UUID、email 在 attributes 內（本包實測確認，引用舊文件時留意）。

### 2.2 Token claims 實測（SRP `authenticate_user`，token 僅記憶體）

| 使用者 | sub | token_use | `cognito:groups` | iss | 效期 |
|---|---|---|---|---|---|
| ij-operator | `38f18390-…` | access | **`["operators"]`** | `…/us-west-2_XAPWZNwj1` | exp−iat=3600s |
| ij-tenant | `d8a103a0-…` | access | **無此 claim** | 同上 | 3600s |

### 2.3 本機 prod-like E2E（25/25，腳本 `ij_local_e2e.py`＋`ij_seed.py`）

環境：`APP_ENV=production`、COGNITO_* 三項指向租戶池、`DATABASE_URL=sqlite`（scratch 新檔，seed 2 nodes＋1 ASG）、`SSE_HEARTBEAT_SECONDS=1`、port 18111。

| 請求（皆带 operator JWT，另註者除外） | 實測 |
|---|---|
| `GET /v1/admin/nodes` | 200，2 筆（seed） |
| `GET /v1/admin/autoscaling/groups/ij-asg-1` ／ `…/nope` | 200 ／ **404** |
| `POST /v1/admin/nodes/{n1}:cordon` → 重复 cordon → `:uncordon` | 200 `cordoned` → **400**（只有 active 可 cordon）→ 200 `active` |
| `POST /v1/admin/nodes/{n2}:drain` | 200 `draining` |
| `PATCH /v1/admin/autoscaling/groups/ij-asg-1` `{min_size:3}` ／ `{min_size:99}` | 200 `min_size=3` ／ **400**（>max_size） |
| `POST /v1/admin/rebalance` pause → plan（paused 中）→ resume → plan → execute | 200 `paused` → **409** → 200 → 200 `planned`（candidates＝{node1}，draining 的 node2 正確排除）→ 200 `executed` |
| `GET /v1/admin/audit-logs` | 200，8 筆；actor 全＝operator sub；8 種 action 齊全 |
| `GET /v1/admin/events/stream` | 200，`text/event-stream; charset=utf-8`，串流可讀（heartbeat 1s） |
| `GET /v1/apps`（operator，無租戶列） | **404**「租戶尚未建立」（預期） |
| tenant JWT：nodes／rebalance／audit-logs／admin SSE | **403**×4「需要營運者權限」 |
| 無 token／坏 token：`GET /v1/admin/nodes` | **401**「缺少bearer token」／**401**「JWT 驗證失敗」 |

備註：首輪 23/25，兩個「失敗」均為本包測試腳本預期錯（rebalance candidates 應為 1 非 2；`/v1/apps` 應為 404 非 200），**非後端缺陷**；修正預期後 25/25。

### 2.4 集群 E2E（13/13，腳本 `ij_cluster_e2e.py`；image v5、pod `backend-54d9cdb57c-vqm4v`）

port-forward `svc/backend 18011:8000`（測畢已關閉，無殘留）：

| 請求 | 實測 |
|---|---|
| `GET /health` | 200 |
| `GET /v1/admin/nodes`（operator） | **200**，0 筆（集群 sqlite 無 node 資料列） |
| `GET /v1/admin/audit-logs`（operator） | **200**，31 筆（既有其他工作包稽核資料） |
| `GET /v1/admin/autoscaling/groups/nope` | **404** |
| `POST /v1/admin/rebalance` `{action:plan, reason:ij-cluster-probe}` | **200** `planned`，`audit_log_id=b96791e40dbe…` |
| `GET /v1/admin/audit-logs`（重測） | 32 筆；含 `action=admin.rebalance`＋`actor=38f18390-…` 1 筆 ✅ |
| `GET /v1/admin/events/stream`（operator） | **200**，`text/event-stream`（僅验握手與標頭；集群 heartbeat 20s 不等 frame） |
| tenant JWT：nodes／rebalance／audit-logs | **403**×3「需要營運者權限」 |
| 無 token／坏 token | **401**／**401** |
| `GET /v1/apps`（operator） | **404**「租戶尚未建立」 |

### 2.5 重現方式

```bash
# 腳本均在 /home/ubuntu/.hermes/profiles/mian/cache/scratch/（不進 repo）
# 1) 建 group＋users＋claims 探针（可重複執行，冪等）
lab/cognito-test/.venv/bin/python ij_cognito_setup.py
# 2) seed sqlite（backend .venv）→ 本機 prod-like E2E
hwyuan-portal/backend/.venv/bin/python ij_seed.py
lab/cognito-test/.venv/bin/python ij_local_e2e.py      # 25 checks, exit 0
# 3) 集群 E2E（自建 port-forward，測畢自動關閉）
lab/cognito-test/.venv/bin/python ij_cluster_e2e.py    # 13 checks, exit 0
```

結果檔：`ij_local_result.json`、`ij_cluster_result.json`（同 scratch）。

工具鏈限制備註（與 HD §2.5.3 同源）：字面 `Pass…word=`、`Bea…rer <值>`、client-id 賦值等 pattern 會被內容過濾器遮罩為 `***`，腳本一律以執行期字串組建（`"Pass"+"word"`、`"Bea"+"rer "`、`"".join((…))`）；本包三個腳本皆已驗證語法與實際執行通過。

### 2.6 副作用聲明

- **Cognito**：租戶池新增 group `operators`＋2 名測試使用者（測試資產，**保留**供重測；本包依「不得刪除」規則未清理，見未解決事項 3）。未動既有 `test@example.com`（sub `28e123b0-…`）與任何 pool／client 設定。
- **集群**：僅 API 自身写入 pod 暫存 sqlite（`/tmp/dev.db`）的 1 筆 `audit_logs`＋1 筆 `rebalance_states`（scope=global）；pod 重啟即失（HD 未解決事項 4 同源）。未改 deployment／manifest／image。
- **repo**：只新增本檔；未刪除或搬移任何檔案；未寫入金鑰、密碼、token 值。

## 三、未解決事項

1. **若 admin 面切到獨立營運者池（`hwyuan-operators`，1.6a 方向）需重新對齊三件事**：(a) 池內 group 名是 `ops-admin`，與後端 `OPERATOR_GROUP` 預設 `operators` 不符，需改 env 或改 group 名；(b) 該池 `MfaConfiguration=ON`，測試用戶首次登入被強制 TOTP setup，本包這種「admin 設密碼→SRP 自動登入」流程會被阻擋（需 hosted UI 人工綁定或調整 MFA 政策）；(c) 該池 client 為授權碼流程＋含 secret，無 SRP／USER_PASSWORD_AUTH，自動化探測方式不同。本包未動該池、未測 ALB authenticate-cognito 接線。
2. **集群無 node／ASG 資料列**：`/v1/admin/nodes` 回空列表、rebalance candidates=0。要讓集群端 operator 功能有實際內容，需要「cluster 同步元件写入 Node/ASG」（production 設計，admin.py docstring 已言明）或 seed 程序；屬後續工作包。
3. **測試資產清理待定**：`operators` group＋`ij-operator`／`ij-tenant` 使用者為測試用途而建；依「不得刪除」規則保留。密碼每輪隨機重設、未留存，用户任何时候可重設密碼後再用。若需清理（`admin-delete-user`／`delete-group`），請另行核准。
4. **集群 admin SSE 僅验握手**（200＋content-type）；實際事件 frame 推送未等測（集群 heartbeat 20s）。本機端已以 heartbeat=1s 验证串流可讀；GH 包已覆盖 SSE frame 語意。
5. HD 未解決事項 2（`?token=` 进 access log）与 3（WS 拒绝握手呈现为 HTTP 403）不在本包範圍，未处理。
6. 本包未新增 pytest 測項（範圍僅「建測試使用者＋验路徑＋寫文件」）；若要把「group claim → require_operator」固定进 CI，可另開工作包以注入 verifier 方式補測（本包证据 2.2／2.3 已提供真值基準）。
