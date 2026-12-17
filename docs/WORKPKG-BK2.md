# WORKPKG-BK2｜自訂網域＋DNS UI（前端接線 8 條 API）

日期：2026-12-17（Asia/Taipei）
範圍：`hwyuan-portal/frontend`（租戶頁 `/domains`、管理頁 `/admin/dns`、`lib/api.ts`、導航）
後端：`backend/app/routers/dns.py`（任務 1.39／0.14）、`backend/app/routers/domains.py`（任務 2.4）——皆已存在，本包只補前端。

## 一、做了什麼

後端 8 條 API 早已實作但前端完全沒接（BJ1 盤點）。本包：

1. **`lib/api.ts` 新增 8 條 client 函式＋型別**（照既有 `request<T>()` 模式：15s AbortController 逾時、`ApiError(status, detail, path)`、Bearer token、204→undefined）：

   | 函式 | 端點 | 備註 |
   |---|---|---|
   | `fetchDnsZones()` | GET /v1/dns/zones | 後端未要求 auth，仍帶 token |
   | `fetchDnsRecords(zone)` | GET /v1/dns/records?zone= | require_operator |
   | `upsertDnsRecord(body)` | POST /v1/dns/records | 201；audit `dns.record.upsert` |
   | `deleteDnsRecord(zone,name,type)` | DELETE /v1/dns/records?… | query 參數、無 body |
   | `fetchAppDomains(appId)` | GET /v1/apps/{id}/domains | |
   | `addAppDomain(appId,domain)` | POST /v1/apps/{id}/domains | 201；422＝配額、400＝格式／重複 |
   | `verifyAppDomain(appId,domId)` | POST …/{domId}:verify | 冒号路徑直接拼接 |
   | `deleteAppDomain(appId,domId)` | DELETE …/{domId} | 204→`Promise<void>` |

   型別：`ApiDnsZones`、`ApiDnsRecord`、`ApiDnsRecordIn`、`ApiDomain`（含 `ApiDomainStatus` union）、`ApiDomainVerifyOut`——欄位逐一对照 `schemas.py:441-466` 與 `dns.py` 回傳。

2. **新頁 `/domains`（租戶自訂網域，`app/domains/page.tsx`）**：
   - 依應用列出（app 下拉選擇，預設第一個應用；顯示該 app 子網域）。
   - 新增網域（小寫化、Enter 送出）；後端錯誤如實顯示（含 422 配額、400 格式／保留域名／已被綁定）。
   - 每筆非 active 網域有「DNS 設定指示」摺疊：TXT `_hwyuan-verify.<domain>`＝`verification_token`、CNAME 指平台 ingress、完成後按驗證。
   - 驗證（`:verify`）：显示回傳 `status`＋`detail`（後端驗證失敗不抛错，写 `last_error` 置 `failed`）。
   - 刪除（confirm 後 DELETE，204）。
   - 狀態標籤：待驗證／已驗證（TXT）／已生效／驗證失敗；顯示 TXT／CNAME 驗證時間、憑證 ref、最近錯誤。
   - 四態：loading／未登入（連回 `/login`）／404「租戶尚未建立」→`TenantSetup`／錯誤＋重試；無 mock fallback。

3. **新頁 `/admin/dns`（管理 DNS，`app/admin/dns/page.tsx`）**：
   - zona 下拉（GET /v1/dns/zones），萬用 zona 標註 `（萬用記錄 *.）`。
   - 記錄列表（名稱／類型／值／TTL）＋刪除（confirm；DELETE query 形式）。
   - 新增／upsert 表單：名稱（裸 label 或 FQDN）、類型（A/AAAA/CNAME/TXT/MX/NS/SRV/CAA）、值（逗號或空格分隔）、TTL（正整數，預設 300）。
   - 用 `AdminStates` 的 `LoadingBox`／`ErrorBox`／`EmptyBox`（data-testid `dns-zones-error`／`dns-zones-empty`／`dns-records-error`／`dns-records-empty`），與 audit 頁一致；Route53Error→400 中文 detail 如實顯示。
   - 頁面註明：程序採 in-memory Route 53 client（不直打 AWS）、變更寫入稽核日誌。

4. **導航**：`AppShell` NAV 加「自訂網域」→`/domains`；`AdminShell` ADMIN_NAV 加「管理 DNS」→`/admin/dns`。**未改任何既有 admin 頁**（BK1 並行中；AdminShell 只加一行 nav，patch 前重讀最新檔、保留 BK1 條目）。

## 二、改了哪些檔

| 檔 | 動作 |
|---|---|
| `frontend/lib/api.ts` | ＋DNS 段（4 函式＋3 型別）、＋自訂網域段（4 函式＋2 型別），附檔尾 |
| `frontend/app/domains/page.tsx` | 新增（租戶頁，AppShell） |
| `frontend/app/admin/dns/page.tsx` | 新增（管理頁，AdminShell＋AdminStates） |
| `frontend/components/AppShell.tsx` | NAV ＋1 條（自訂網域） |
| `frontend/components/AdminShell.tsx` | ADMIN_NAV ＋1 條（管理 DNS）；BK1 既有條目不动 |
| `docs/WORKPKG-BK2.md` | 本文件 |

未改：STATUS-MATRIX.md（照指示）、任何既有 admin 頁（BK1 並行）、後端任何檔。

## 三、驗證

### 3.1 型別檢查
`npm run typecheck`（tsc --noEmit）→ **通過（exit 0）**。

### 3.2 真 token API 驗証（2026-12-17 15:2x，backend pod Running）
token 來源：租戶＝`lab/cognito-test/bi1_get_token.py`（SRP，test@example.com）；營運者＝docs/ADMIN-TOKEN.md 方法 A（ij-operator，隨機密碼重置僅存記憶體，token 写 `lab/admin-token.txt` 0600、值未輸出）。kubectl port-forward svc/backend 後逐條實打：

| # | 呼叫 | 結果 |
|---|---|---|
| 1 | GET /v1/dns/zones | **200** `{zones:[apps/tcp/node.hwyuan.uk], wildcard_zones:[apps.hwyuan.uk]}` |
| 2 | GET /v1/dns/records?zone=apps.hwyuan.uk（admin token） | **200** `[]` |
| 3 | POST /v1/dns/records（bk2-probe A 10.0.0.1 ttl 300） | **201** `{ok:true}` |
| 4 | GET records 再驗（含 bk2-probe？） | **200 true**（upsert 生效） |
| 5 | DELETE /v1/dns/records?zone=&name=bk2-probe&type=A | **200** `{ok:true}` |
| 6 | GET records 無 token | **401**「缺少bearer token」（守衛正確） |
| 7 | GET /v1/apps（租戶 token） | **200**（1 個應用 rz-pvc-check） |
| 8 | GET /v1/apps/{id}/domains | **200** `[]` |
| 9 | POST /v1/apps/{id}/domains `{domain:bk2-demo.example.com}` | **201** `{id,status:pending_verification,verification_token:c6cc4f…}` |
| 10 | POST …/{id}:verify | **200** `{status:failed, detail:"驗證過程錯誤：DNS resolver 未設定（離線環境）"}`（離線環境預期行为：verify 不抛错、写 last_error） |
| 11 | DELETE …/{id} | **204** |

8 條端點全數接通、状态码与契约一致。

### 3.3 映像→rollout→線上驗証（2026-12-17 15:33–15:40 完成）
- Docker buildx（linux/amd64，QEMU，約 10 分鐘）→ ECR tag **`bk2-20261217`**，
  digest `sha256:c36b0185a9a3404318dfb90c8cdac91f2f227553f082e5afe4e573dcfca205a9`。
  Build 於 BK1 的 `bk1-20261217-r1` build 此後才開始，故本映像含 BK1＋BK2 全部原始碼快照；
  build 输出確認 `/domains` 路由存在（ƒ /domains 4.41 kB）。
- `kubectl set image deploy/frontend frontend=…@sha256:c36b0185…` → `rollout status` →
  **deployment "frontend" successfully rolled out**。
- **注意（並行交付）**：BK1 在本包 rollout 後 35 秒 push 了 `bk1-20261217-r1`
  （digest `sha256:aaddc1ac…`）並再次 rollout，目前 deployment 指向 BK1 的 r1 映像。
  经 `docker run … ls .next/server/app/` 实测，该 r1 映像**同时包含本包的
  `domains/` 与 `admin/dns/` 页面**（BK1 的 build 快照晚于本包文件落地；且 domains 页
  能编译通过即证明 lib/api.ts 的新函数已含在内）。两包代码在同一棵源码树上，无需重设映像。
- 線上 HTTP 验証（curl，對当前在线的 BK1-r1 映像复验）：
  - `https://console.hwyuan.uk/` → **200**，且 HTML 含新導航「自訂網域」。
  - `https://console.hwyuan.uk/domains` → **200**，HTML 含「自訂網域」頁面内容。
  - `https://console.hwyuan.uk/admin/dns` → **403**、`https://admin.hwyuan.uk/admin/dns` → **302**
    （重新導向 operators Cognito oauth2/authorize）——與既有 `/admin/audit`（403）行为一致：
    ALB Cognito 墻正確守衛，無瀏覽器 session 的 curl 拿不到页面属預期。
- 已知限制：:verify 在無 DNS resolver 的離線環境回 `failed`＋明确 detail（见 3.2 #10），属後端設計行为。

## 四、遗留／注意

- CNAME 验证目标来自后端 `CUSTOM_DOMAIN_CNAME_TARGET`（config.py 預設空字串）——未設定時租戶按驗證會得到明确錯誤（後端文案），UI 如實显示；正式上線前 operator 需設定此 env。
- `apps.hwyuan.uk` 是單一萬用記錄（*.apps），子網域分配不需要 per-label DNS 記錄——/admin/dns 頁照實列出 zona 記錄、不區分，仅標註萬用 zona。
- 租戶頁 `/domains` 的驗證指示中 CNAME 目標未写死（後端未經 API 暴露 target 值）；如后续需要，可加一条只读 endpoint 或在 settings 暴露。
- 本包未改 STATUS-MATRIX.md（照指示）；任務 2.4／1.39 矩陣更新由父層決定。