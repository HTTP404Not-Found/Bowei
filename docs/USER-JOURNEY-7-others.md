# USER-JOURNEY-7：其餘功能全流程用戶測試（包 PE1）

> 走查對象：`/registries`、`/usage`、`/billing`、`/account`、`/report`、`/admin`
> 日期：2026-12-18（台北時區；後端時間為 UTC）
> 站台：https://console.hwyuan.uk（租戶）、https://admin.hwyuan.uk（營運）
> 租戶：`test@example.com` → tenant `56b7e7f0885d40f0ba95e94e6f2afbc1`（與 PU2 同源）
> Token 來源：`hwyuan-portal/backend/tests/e2e_full.py` 的 `get_tenant_token()`（租戶池 SRP）與 `get_ops_token()`（operators 池）。**token 只存在記憶體，未寫入任何檔案、未印出。**
> 方法：
> - **API 級**：httpx ＋ `kubectl port-forward svc/backend`（hwyuan-portal namespace）直打後端；admin 用 operators token 經 `x-amzn-oidc-accesstoken` header（ALB 注入路徑）。
> - **瀏覽器 UI 級**：sessionStorage 注入 `hwyuan_id_token` 後實際操作頁面（新增／設定憑證／刪除／送出檢舉），截圖存於瀏覽器 session workspace（`.../browser-use/workspace/sa-0-028f8812`）。
> 约束：只建測試資源、不改任何程式；registry 一律用假資料（`registry.example.com`、假帳號密码），不填真密码。
> 測試資源命名帶 tag `pe1-*-<HHMMSS>`，走查結束已全部刪除／resolve（見文末清理確認）。

---

## 總表

| 頁面 | 全流程 | 數字/狀態正確 | 錯誤訊息 | 問題 |
|---|---|---|---|---|
| `/registries` | ✅ 通過 | ⚠️ 憑證狀態誤顯 | ⚠️ 部分 | P2×3 |
| `/usage` | ✅ 頁面可開 | ❌ **全零、加減 app 不變** | ✅ 清楚 | **P1×1** |
| `/billing` | ✅ 通過 | ✅ 餘額/方案正確 | ✅ | P2×1（無歷史檢視） |
| `/account` | ✅ 通過 | ✅ 資料/稽核正確 | — | P2×1（無 email/改密/刪帳號入口） |
| `/report` | ✅ 通過 | ✅ 受理編號正確 | ✅ 清楚 | 無 |
| `/admin`（API） | ✅ 全端點 200 | ✅ 節點數吻合 kubectl | ✅ | P2×2（观察） |
| `/admin`（UI） | ⚠️ 登入墙未覆盖 | — | — | 见限制说明 |

**P0：0 個。P1：1 個。P2：7 個（含 2 個观察项）。**

---

## 1. `/registries`（私有 Registry）

### 預期
表單可新增私有 registry 憑證（假資料）→ 列表顯示 → 可設定/更新/撤銷憑證 → 可刪除；錯誤訊息清楚。

### 實際（UI 級，浏览器实际操作）
- 表單欄位：名稱、Registry 位址、帳號、密码或存取權杖（「可以先不填，之後再設定」）。新增按钮在名称+位址未填时 disabled。
- 新增 `pe1-ui-050127`（`registry.example.com`）→ 成功訊息「**已新增「pe1-ui-050127」。**」，列表出現該列。
- 點「設定憑證」可展開帳號/密码輸入表單。
- 刪除（有確認 dialog）→ 成功訊息「**已刪除「pe1-ui-050127」。**」，列表回到空狀態「**還沒有私有 Registry**｜公開映像不需要設定；拉取私有映像前才需要在上方新增。」
- **全流程（新增→列表→憑證表單→刪除→空狀態）走得通。**

### 實際（API 級探行為）
| 動作 | 結果 |
|---|---|
| `POST /v1/registries`（正常假資料） | **201**，回 id |
| `PUT /v1/registries/{id}/credentials`（假帳密） | **200**，`secret_ref` 自動派生為 `hwyuan/tenants/<tid>/registries/<id>`，`exists=true` |
| `GET .../credentials` | **200**（同 secret_ref） |
| `PUT` 空 username | **422** `string_too_short`（「String should have at least 1 character」）— 清楚 |
| `DELETE .../credentials` | **200** `{"revoked":true,"exists":false}` |
| `POST` **空 name＋空 host** | **201 接受**（无服务端验证）→ P2-2 |
| `POST` **重复名称** | **201 接受**（无唯一性检查）→ P2-2 |
| `DELETE` 不存在 id | **404** 但訊息「**凭证不存在**」→ P2-3（措辞错误） |

### 证据（凭證狀態顯示 bug，P2-1）
API 探測一個**刚建立、从未设凭證**的 registry：
```
GET /v1/registries/<fresh-id>/credentials → 200
{"registry_id":"920ba093...","secret_ref":"","exists":false,"revoked":true}
```
前端 `app/registries/page.tsx:33-35` 先判 `revoked`：
```tsx
if (st.revoked) return <Status tone="off">已撤銷</Status>;
if (st.exists) return <Status tone="on">已設定</Status>;
return <Status tone="warn">尚未設定</Status>;
```
後端 `routers/registry_credentials.py:72` `revoked = not reg.secret_ref` → 空 secret_ref 即 `revoked=true`。
**結果：新 registry（从未设过凭證）在列表显示「已撤銷」，而非「尚未設定」；「尚未設定」分支是死代码。** UI 走查中 `pe1-ui-050127` 的凭證欄确实显示「已撤銷」。使用者会误以为凭證被撤销。

### 问题
- **P2-1**：凭證状态误显——未设凭證的新 registry 显示「已撤銷」（应「尚未設定」）。根因：后端 `revoked = not reg.secret_ref` ＋ 前端先判 revoked。建议后端区分「从未设置」与「已撤销」（例如 `revoked` 仅在曾设置后撤销时为真），或前端调整判断顺序。
- **P2-2**：`POST /v1/registries` 接受空 name＋空 host、接受重复名称（均 201）。UI 有必填/格式校验，但 API 层无服务端验证，直接打 API 可产生脏数据。
- **P2-3**：`DELETE` 不存在的 registry 回 404「凭证不存在」——应为「Registry 不存在」之类，当前措辞混淆 registry 与 credential。

---

## 2. `/usage`（用量仪表板）

### 预期
CPU／记忆／储存／流量／费用／应用数数字正确；加减新 app 后数字会变。

### 实际
**页面本身可开、期间选择器（本月/上月/最近 7 天/最近 30 天/自订）正常、参数验证清楚**，但**所有数字全零，且加减 app 完全不变**。

UI 截取：
```
期間費用 $0.00 ｜ CPU 0.0 核心小時 ｜ 記憶體 0.0 GB 小時 ｜ 儲存 0.0 GB 小時 ｜ 流量 0.0 GB
各應用用量：這段期間沒有用量（換一段期間，或部署應用後再回來看。）
```

API 证据：
```
GET /v1/usage/summary → 200
{"tenant_id":"56b7e7f0...","period_start":"2026-12-01T00:00:00Z",
 "totals":{"cpu_core_hours":0.0,"memory_gb_hours":0.0,"storage_gb_hours":0.0,"network_gb":0.0,...},"apps":[]}
```
- 该租户实际有 **5 个 app**（`GET /v1/apps` → n=5），但 usage summary 的 `apps=[]`、全部指标 0。
- **加入新 app**（`POST /v1/apps` nginx:latest → 201）后再查 summary → 仍 `apps=[]` 全零。
- **删除该 app**（DELETE → 204）后再查 → 仍全零。
- 坏格式参数 → **400**「period_start 須為 ISO 8601 日期或時間（例：2026-12-01…）」；`start>end` → **400**「period_start 不可晚於 period_end」— 验证清楚 ✅。

### 根因线索
- OpenCost pod 正常运行：`opencost/opencost-7455db55d9-wwg7q 2/2 Running 150m`。
- 但后端代码中**找不到 `UsageRecord` 的写入端**（grep `routers/`、`services/` 无 `UsageRecord(` 实例化，仅 `models.py:201` 定义）→ **计量管线（OpenCost → portal DB）未接通**，usage 永远读不到资料。

### 问题
- **P1-1**：`/usage` 计量数据全零，加减 app 不改变数字。任务核心验证点「数字对不对／加减新 app 是否变」**不通过**。OpenCost 在跑但后端无 `UsageRecord` 写入端，计量链路未接通。需补「OpenCost → portal DB」的同步/写入逻辑后重测。

---

## 3. `/billing`（帐单）

### 预期
余额、方案、历史可见；**Demo 不做付款**（画面应标「尚未开发」）。

### 实际
UI 截取：
```
餘額 $0.00 ｜ 低於 $10.00 時寄 Email 提醒
本期已用 $0.00 ｜ 預估本期總額 — ｜ 方案 — 尚未選擇方案
各應用費用：本期還沒有應用用量
儲值：線上儲值尚未開放。目前是展示階段，餘額由營運人員設定。需要調整請聯絡營運人員。
（另有「匯出 CSV」按钮、用量趨勢圖）
```
API：
```
GET /v1/billing/balance → 200
{"tenant_id":"56b7e7f0...","balance_cents":0,"low_balance_alert_cents":1000}
```

### 确认
- **Demo 不做付款：确认 ✅。** 储值区明示「線上儲值尚未開放」，前端不调用任何 checkout/topup 端点（`lib/api.ts` 的 `topupBalance` 为 stub）。余额、低余额阈值（$10.00）与 API 一致。
- 余额 ✅、方案（尚未选择）✅。
- **文案差异**：任务预期「尚未开发」，实际为「**尚未开放**」（决策 A14/BZ1，2026-12-17 的措辞）。语义一致（demo 不收款），仅字面不同 → 记录为观察，非缺陷。

### 问题
- **P2-4**：UI 无「历史交易／往期帐单」检视——任务验证点「历史」无法确认。目前只有本期用量、预估总额、各应用费用与趋势图；余额由营运人员设定，但无调整/交易历史列表可查。（若 demo 阶段刻意不做，可降为观察项；建议至少标注。）

---

## 4. `/account`（帐号与资料）

### 预期
用户资料、email；验证状态；有没有改密码／删帐号入口。

### 实际
UI 截取：
```
帳號名稱 test ｜ 帳號等級 標準 ｜ 應用上限 5 個 ｜ CPU 上限 2 vCPU ｜ 記憶體上限 2048 MB ｜ 建立時間 2026-12-16 18:17
下載我的資料（…格式為 JSON。不含任何密码或凭證內容。）｜ 下載按钮
操作紀錄（共 100 筆；最近 20/50/100/200/500/1000 筛选；重新整理）
  2026-12-17 21:01  registry.delete        registry.example.com      28e123b0-...
  2026-12-17 21:01  registry.create        registry.example.com      28e123b0-...
  2026-12-17 20:55  app.reconcile_failed   d7f07756512541468...
```
API：
```
GET /v1/tenants/me → 200 {username:"test", trust_level:"standard", quota_apps:5, quota_cpu:2000, quota_memory_mb:2048, namespace:"t-test"}   ← 无 email 欄位
GET .../audit-logs → 200 {count, logs}
GET .../export     → 200 keys=[tenant, apps, settings, audit_logs, usage, builds]
```

### 确认
- 用户资料（名称/等级/配额/建立时间）✅ 与 API 一致。
- **操作纪录真实且即时** ✅：本次走查的 registry.create/delete、app.reconcile_failed 都即时出现在列表（含操作者 sub、时间、对象）。
- JSON 下载（导出）✅ 结构完整。
- **email：不显示。** API `tenants/me` 也不回 email 欄位（email_field=False）→ 任务验证点「email」无法确认。
- **验证状态：不显示**（无 email_verified / MFA 状态）。
- **改密码入口：无。** `account/page.tsx` grep `password` 零匹配（页面上「密码」二字只出现在导出说明「不含任何密码或凭證内容」）。
- **删帐号入口：无。** 但**后端存在** `DELETE /v1/tenants/me`（`routers/account.py:157`，`AccountDeletionOut`）→ 前后端功能不一致。

### 问题
- **P2-5**：`/account` 无 email 显示、无验证状态显示；无改密码入口；无删帐号入口——但后端有 `DELETE /v1/tenants/me`。前后端能力不一致：用户无法自助删帐号/改密码（可能依赖 Cognito Hosted UI 的忘记密码流程，但页面未说明/未链接）。建议：补 email 与验证状态显示，或至少提供「修改密码」与「删除帐号」入口（或明示前往 Cognito 的流程）。

---

## 5. `/report`（檢舉濫用）

### 预期
濫用檢舉表單 → 送出 → 有回应。

### 实际（UI 級，实际送出）
- 表单：「從我的應用選擇」下拉（列出当前用户的 app：rz-pvc-check、by1-porttest、cf1-n8n-e2e、cf1-n8n-bad）或「不是我的应用」＋手动填应用 ID；「發生了什麼」（0/4000 字计数器）；「你的 Email（選填）」；「送出檢舉」按钮。页面明示「**不需要登入**」。
- 填写假资料送出 → 成功回应：
```
已收到你的檢舉
受理編號 959afc7768634a3db015cadcba3004e4。營運人員會依嚴重程度處理；留了 Email 的話，處理進度會寄給你。
（「再填一筆」按钮）
處理方式：確認屬實的應用會被暫停，帳號可能被停用。緊急或重大的案件，也可以直接寄信到 abuse@hwyuan.uk。
```
- **全流程通过 ✅，受理编号明确。**

### 实际（API 級）
| 动作 | 结果 |
|---|---|
| 匿名 `POST /v1/abuse/reports`（无 token） | **201**（public path 不需登入）✅ |
| 经 `console.hwyuan.uk` public path | **201** ✅ |
| 空 reason | **422** `string_too_short`（清楚）✅ |
| admin `POST .../abuse-reports/{id}:resolve`（status=resolved/dismissed） | **200** ✅ |

### 问题
- 无。（举报→受理编号→admin resolve/dismiss 全链路正常；本次 3 笔测试举报已全数 resolve/dismiss，open=0。）

---

## 6. `/admin`（营运后台）

### 限制说明（诚实记录）
- **admin UI 页面无法在浏览器覆盖**：`admin.hwyuan.uk` → **302** 导向 Cognito Hosted UI（operators 池，client `78pnhqbog7fsfcla5aqpkcou9p`）完成登入＋MFA。依安全政策，浏览器工具不输入密码/MFA 码，故**admin 各子页的 UI 渲染未实测**；改为 **API 级全端点验证** ＋ 登入墙行为确认（302 导向正确）。
- `console.hwyuan.uk/admin` 与 `/v1/admin/*` → **403 Forbidden**（纯文字，非 Next.js 页面）；console 顶栏对 operators 群组用户显示「營運後台」链接（指向 admin 域名）。此为 BZ9 设计（admin 独立域名），但状态码与 `middleware.ts` 注释宣称的 404 不符（疑为 ALB/WAF 层拦截）→ 观察项 P2-6。

### admin 认证方式（实测，来自 e2e_full.py ＋ 验证）
| Token / Header 组合 | `GET /v1/admin/nodes` |
|---|---|
| operators 池 token，**仅 `x-amzn-oidc-accesstoken` header**（ALB 注入路径） | **200** ✅ |
| operators 池 token，仅 Bearer | **401**「未授權」（租户池 verifier 拒绝异池 iss） |
| operators 池 token，Bearer＋x-amzn 同时带 | **401**（带 Bearer 时不 fallback 到 x-amzn）→ 观察项 P2-7 |
| 租户 token（`operators` 群组）Bearer | **200**（e2e fallback 路径，`auth.py` 映射 operator_group） |
| 租户 token 经 x-amzn | **401** ✅（池隔离正常） |

operators token claims（非敏感）：`iss` 尾 `…/us-west-2_zc4kk53iw`、`cognito:groups=['ops-admin']`、无 email claim。

### 各端点验证（ops token via x-amzn，全部 200）
| 端点 | 结果 | 数字核对 |
|---|---|---|
| `/v1/admin/nodes` | 200 | **api=6 kubectl=6**，与 `kubectl get nodes` 实际 **6** 吻合 ✅ |
| `/v1/admin/tenants` | 200 | n=3 |
| `/v1/admin/audit-logs` | 200 | n=5 |
| `/v1/admin/abuse-reports` | 200 | 走查时 n=2 → UI 举报后 n=3；resolve 后 open=0 ✅ |
| `/v1/admin/cost-guard` | 200 | `{monthly_egress_limit_gb:100, max_open_ports:20, monthly_cost_threshold:500}` |
| `/v1/admin/retention` | 200 | count=12 |
| `/v1/admin/legal-holds` | 200 | count=1（`BK1-VERIFY-20261217…`） |
| `/v1/dns/zones` | 200 | zones=[apps,tcp,node].hwyuan.uk |
| `/v1/admin/control-plane` | 200 | nodes ready/etcd_ok |
| `/v1/admin/autoscaling/groups` | 200 | `[]`（空——ASG 未配置或无资料，观察） |

### 问题
- **P2-6（观察）**：`console.hwyuan.uk/admin` 与 `/v1/admin/*` 回 403（纯文字），但 `middleware.ts` 注释宣称回 404。状态码与代码注释不符（疑 ALB/WAF 层拦截）。功能上正确（console 域名不服务 admin），建议对齐文档/注释。
- **P2-7（观察）**：admin token 同时带 Bearer＋x-amzn 两个 header 时回 401（仅 x-amzn 单独带才 200）。auth header 优先级易 confused，建议在文档明示「operators token 必须走 x-amzn-oidc-accesstoken（ALB 注入）路径」。

---

## 清理确认（只建测试资源、走查后还原）

| 资源 | 状态 |
|---|---|
| registries（`pe1-reg-*`、`pe1-cred-*`、`pe1-ui-*`） | 已删除；`GET /v1/registries` → n=0，`pe1_left=[]` ✅ |
| apps（`pe1-usage-*`） | 已删除；`pe1_left=[]` ✅ |
| abuse-reports（3 笔测试举报） | resolved×2、dismissed×1，**open=0** ✅ |
| 凭證（Secrets Manager） | API 走查建立之假凭證已 DELETE（revoked=true） |
| 程式码 | **未修改任何文件**（仅新增本报告） |

---

## 验证结论

**通过项：**
- `/registries` 新增→列表→凭證表单→删除→空状态 全流程走得通；422/404 错误讯息大体清楚。
- `/report` 匿名举报→受理编号→admin resolve 全链路正常，错误验证清楚。
- `/account` 用户资料、即时操作稽核、JSON 导出正确。
- `/billing` Demo 不收款确认（储值区「尚未开放」、无 checkout 调用）；余额/方案与 API 一致。
- `/admin` API 全端点 200；节点数 api=6 与 kubectl=6 吻合；token 池隔离正常（跨池 Bearer 被拒）。
- `/usage` 页面可开、期间选择器与参数验证清楚。

**不通过项：**
- **`/usage` 数字全零、加减 app 不改变（P1-1）**——计量管线未接通，任务核心验证点失败。

**未覆盖（诚实记录）：**
- admin 各子页 UI 渲染（Cognito Hosted UI＋MFA 登入墙，安全政策不输入密码/验证码）；仅 API 级＋登入墙 302 行为验证。
- 浏览器截图存于 session workspace，未内嵌本报告。

**问题汇总：P0×0、P1×1（usage 计量）、P2×7**（凭證状态误显、registry API 无服务端验证、404 措辞、account 无 email/改密/删帐号入口、billing 无历史检视、console admin 403 vs 404、admin header 优先级）。
