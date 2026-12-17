# WORKPKG-BZ9：admin API 拆出（console 不轉 `/v1/admin`）＋登入政策文案一致化

日期：2026-12-17
狀態：已完成（前端 local build＋本機驗證通過；**线上部署待下次 frontend 映像 rebuild/rollout**）

## 問題（review 發現）

1. **admin API 與租戶 API 混在同一前端 rewrite**：`frontend/next.config.mjs` 的
   `/v1/:path*`、`/api/:path*` 整包轉給後端，使 `console.hwyuan.uk`（租戶入口）
   也能打到 `/v1/admin/*`（營運 API：nodes cordon/drain、tenants、invites、audit…）。
   原本只靠 edge 層（ALB/WAF 對 console 網域的 `/v1/admin*` 回 403，見
   WORKPKG-BJ1）擋，應用層本身未攔——defense-in-depth 缺一層。
2. **登入政策文案矛盾**：Cognito 租戶池已開放 `@asia.edu.tw`／`@live.asia.edu.tw`
   自助註冊（PreSignUp Lambda 網域白名單，2026-12-17 需求更新；池維持
   `AllowAdminCreateUserOnly=false`，見 `backend/app/routers/admin.py` L548-552、
   WORKPKG-RP/SY），但：
   - 登入頁 `frontend/app/login/page.tsx` L211 寫「尚未有帳號？租戶由營運側建立。」——與實際相反。
   - `plan/docs/architecture.md`（Cognito 列）、`plan/docs/tasks.md` 0.18 DoD 未提租戶自助註冊白名單。

## 決策（需求口徑，2026-12-17）

- **租戶池**：`@asia.edu.tw`／`@live.asia.edu.tw` 信箱**可自助註冊**（Cognito Hosted UI；
  其他網域一律拒，PreSignUp Lambda 執行）——不回退成封閉註冊。
- **營運者池**：**不開放**自助註冊；由營運側以 AdminCreateUser／`POST /v1/admin/invites`
  建立；強制 MFA（維持 DoD，不动）。
- **admin 拆出採最小做法**：console 前端對 admin API 前綴回 404、不轉後端。
  `admin.hwyuan.uk` 的既有路由（ALB authenticate-cognito → traefik-admin IngressRoute）
  已達「獨立部署掛 admin 網域」效果，**不需拆第二支 frontend 映像**。

## 關鍵事實（查證）

`admin.hwyuan.uk` 的真实路由（`hwyuan-gitops/platform/traefik-admin/admin-ingressroute.yaml`）：

| Path | 去向 |
|---|---|
| `/`（rewrite `/admin`） | frontend（Next.js）——只給 admin 頁 |
| `PathPrefix /v1/` | **直接到 backend**（不經 frontend） |

→ frontend 的 `/v1/:path*` rewrite 在 admin 網域**永遠收不到** `/v1/admin/*`；
在 frontend 層攔 admin API 前綴只影響 console 側，**不會破壞 admin.hwyuan.uk**。
admin 頁的 API 呼叫走 `admin.hwyuan.uk/v1/admin/*` → traefik → backend，與本改動無關。

## 修法

### 1. `frontend/middleware.ts`：admin API 前綴回 404（不轉 back）

攔截前綴（含邊界比對，`/v1/administrator-x` 这类不誤傷）：

- `/v1/admin`、`/v1/admin/*`
- `/api/admin`、`/api/admin/*`
- `/api/v1/admin`、`/api/v1/admin/*`

回 `new NextResponse(null, { status: 404 })`（純 404、空 body）。
**middleware 先於 rewrites 執行**（本機實測驗證，見下），故 `next.config.mjs` 的
rewrite 規則无需改動（保留整包轉發供非 admin 路徑使用）。

### 2. 登入頁文案（`frontend/app/login/page.tsx`）

- L211：「租戶由營運側建立。」→「**@asia.edu.tw／@live.asia.edu.tw 信箱可自助註冊
  （Cognito Hosted UI）；其他網域不開放註冊。營運者帳號由營運側建立。**」
- L145-146：修正簡體残留（邮箱→信箱、域名会被拒→網域會被拒），語意不變。

### 3. 文件一致化

- `plan/docs/architecture.md` Cognito 列：租戶池補「自助註冊限兩網域（PreSignUp Lambda
  白名單）」；營運者池補「由營運側以 AdminCreateUser／`POST /v1/admin/invites` 建立」。
- `plan/docs/tasks.md` 0.18 DoD：租戶帳號池補網域白名單註記【WORKPKG-RP，2026-12-17】。
- `frontend/next.config.mjs` 檔頭註解：記 BZ9 排除規則與 traefik-admin 路由事實。

## 驗證（local build，2026-12-17）

`npm run build` 通過（Next.js 15，Middleware 34.4 kB）；`next start -p 3100` 實測：

| 路徑 | 結果 | 解讀 |
|---|---|---|
| `/v1/admin`、`/v1/admin/nodes`、`/v1/admin/nodes/abc/pods` | **404 空 body** | middleware 攔下，未轉後端 |
| `/api/admin/tenants`、`/api/v1/admin/invites` | **404 空 body** | 同上（alias 前綴） |
| `/v1/administrator-x` | 500（proxy 失敗） | 邊界比對正確，未誤傷非 admin 路徑 |
| `/v1/apps`、`/api/v1/apps`、`/health` | 500（本機無後端，proxy 嘗試） | 一般 rewrite  intact |
| `/admin/nodes`（admin 頁） | 200 | admin 頁仍由 frontend 服務（網域分離在 ALB/traefik 層，不變） |
| `/api/image-resolve` | 400（route 自身 JSON 錯誤） | 非 admin 的 `/api/*` route 未被誤攔 |
| `/login` | 200，CSP nonce header 正常，新文案已呈現 | middleware CSP 功能不受影響 |

404（攔截）vs 500（轉發失敗）的差異同時證明 **middleware 確實先於 rewrites 執行**。

## 待辦（交接）

1. **线上生效需 rebuild frontend 映像並 rollout**（middleware 為 build-time 产物，
   `console.hwyuan.uk` 現行映像仍會轉 `/v1/admin*`，靠 edge 403 擋——過渡期行為不變）。
2. `admin.hwyuan.uk` 端到端登入（瀏覽器＋MFA）仍未實測（沿自 WORKPKG-BJ1 L303 待辦）。
3. `.upload-bowei/hwyuan-portal/` 為上传副本，下次上传时同步。

## 改檔清單

- `hwyuan-portal/frontend/middleware.ts`（admin API 404 攔截）
- `hwyuan-portal/frontend/app/login/page.tsx`（L145-146、L211 文案）
- `hwyuan-portal/frontend/next.config.mjs`（檔頭註解）
- `plan/docs/architecture.md`（Cognito 列）
- `plan/docs/tasks.md`（0.18 DoD）
- `hwyuan-portal/docs/WORKPKG-BZ9.md`（本檔）