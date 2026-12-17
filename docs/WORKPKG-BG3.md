# WORKPKG-BG3 — 1.2／1.6／1.6a／1.6b 殘缺清查＋升等評估

- **日期**：2026-12-17
- **範圍**：STATUS-MATRIX 四列「部分」：1.2（platform ApplicationSet）、1.6（console ALB＋WAF）、1.6a（營運後台 HTTPS 登入與 Traefik-admin）、1.6b（反向代理安全設定）
- **依據文件**：STATUS-MATRIX 最新註記（Y1 第十三版）、WORKPKG-W1、WORKPKG-UA4a、WORKPKG-UA5、WORKPKG-W7b
- **環境**：KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml；AWS_PROFILE=hwyuan；account 175827184138／us-west-2／VPC vpc-054b65e2735f9464e（172.31.0.0/16）
- **規則**：不改 STATUS-MATRIX（升等判定留給矩陣維護者）；金鑰／憑證值不入文件；AWS 端與集群 runtime 資源得 out-of-band 修改（沿 W1／UA4a 先例），git 內容一律經 git-daemon→Argo auto-sync；失敗項標「待處理」

---

## 一、逐列清查結果

### 1.2 platform ApplicationSet — 建議升「完成」

**DoD**（tasks.md）：「`platform/*` 每個子目錄自動成為一個 Application」

**清查發現（W7b 之後的新殘缺）**：
- 集群實際有 **34 個 Application**（非 W7b 宣稱的 32）：多出 `c8818350d02170d02680--nextcloud`、`c8818350d02170d02680--nginx` 兩個 **Unknown**（`InvalidSpecError: spec.source.repoURL and either spec.source.path or spec.source.chart are required`）。
- 溯源：label `hwyuan.uk/managed-by: app-reconciler`＋annotation `hwyuan.uk/task: 1.38`，created 2026-12-17T05:30/05:34Z — 即矩陣 1.38 列明文「**既存直連部署之測試應用未代清理**」的殘留物，且 spec 缺 path/chart 属壞檔。
- **處理**：自 Argo 刪除兩孤兒 App → 恢復 **32 Synced、0 Unknown**（git 端無對應檔、ApplicationSet 亦不會生成，删除即 1.38「未代清理」收尾，不構成 ad-hoc apply 違規）。

**W7b 遺留兩項已由後續包收尾**（1.2 不再有該殘缺）：
- Kyverno CRBinding 修復：W7d 已投遞（commit `ba8b268`，经 8d25f71 docs 記載）。
- `:core` label 覆寫來源：W7d 定案（ad-hoc helm template＋kubectl apply 來源）。

**既有殘缺（均非本列 DoD 範圍，维持原判定）**：
- ESO `ECRAuthorizationToken` generator 屬 ESO build 限制（1.8 范疇）；替代路徑（Argo 讀 ECR OCI chart）已 live 通過。
- alb-controller IRSA role-arn 仍 placeholder `arn:aws:iam::REPLACE_ACCOUNT_ID:role/hwyuan-alb-controller`（Lab 禁 `iam:CreateRole`，1.2a 范疇）。
- webhook caBundle 未渲染，admission 功能待 cert-manager（1.6 范疇，UA5 已註記）。

**觀察項（不阻擋）**：本地鏡像 `hwyuan-gitops/platform/buildkit/` 只有 `buildkitd.yaml`、**無 kustomization.yaml**，且不在 git-daemon main（集群 32 apps 無 platform-buildkit）。若日后入 git 而無 kustomization，ApplicationSet 生成會失敗 — 投遞前需補。

**升等理由**：DoD「每個子目錄自動成為一個 Application」已達成 — git 內 30 個 platform 子目錄全部對應 Application 且全 Synced Healthy；孤兒清理後集群狀態與宣稱一致。殘缺皆屬他列（1.8／1.2a）或觀察項。

### 1.6 console ALB＋WAF — 建議升「完成」

**DoD**：「`console.hwyuan.uk` → ALB（ACM）→ 工作節點的 console entrypoint → 控制節點上的 console；`/api/*` 去掉前綴後轉 portal-api；ALB listener 規則與 Traefik 都拒絕 `/admin*`、`/api/v1/admin/*`；WAF 管理規則與速率規則啟用；租戶子網域無法經 ALB 存取 console」

**W1 的 11/12 與唯一 ⚠️（WAF KnownBadInputs／SQLi 探针回 200）— 本輪已全部解除**：

1. **自建 injection 規則（P4／P5）**：因 Lab WAFv2  historically 拒 managed rule group 引用，改以兩條自建 `RegexMatchStatement` Block 規則補上（P4 `waf-injection-query` 攔 QUERY_STRING、P5 `waf-injection-path` 攔 URI_PATH；regex 覆盖 SQLi（`' OR 1=1--`／`%27`、UNION SELECT、DROP TABLE、sleep(／benchmark(、INTO OUTFILE 等）、XSS（`<script`、`on(error|load|click)=`、`javascript:`）、路徑穿越（`../`、`%2e%2e%2f`））。上線前本地 7 組樣本驗證：4 匹配（SQLi/XSS）全 MATCH、3 benign 全不 MATCH（無誤報）。
2. **KnownBadInputs 重試成功**：以完整規則集（live 導出→加規則→全量替換＋LockToken `33eac612-…`）重試 `AWSManagedRulesKnownBadInputsRuleSet`（P6）— **本次 Lab 接受**（W1 三次嘗試皆遭 `WAFInvalidParameterException`，差異原因未明，如為 Lab 政策更新則屬環境變化和順記錄）。W1 待處理項「WAF KnownBadInputs Lab 拒」至此解除。
3. **live 實測**：SQLi 探针 `?q=%27%20OR%201%3D1--` → **403**（原為 200，缺口消除）；XSS 探针 `<script>alert(1)</script>` → **403**；benign `/`、`/api/health` → **200**（無誤報）；`/admin` → 403；租戶子網域 → 403。

**DoD 逐項核對**：
- ALB 鏈路：listener 443（`af181349baa8cc0f`）Pri 4 → TG `hwyuan-console-traefik-tg`（HTTPS:30091，4 工作節點 healthy）→ console 200 ✅（W1＋本輪重測）
- `/api/*` 去前綴轉 portal-api：Next.js rewrites（next.config.mjs `/api`→backend `/health`、`/api/:path*`→backend），live `/api` 與 `/api/health` 皆 200 `{"status":"ok"}` ✅（**本輪補測**，UA5 遗留「rewrite 是否生效」已驗證）
- `/admin*`、`/api/v1/admin/*` 雙層拒絕：ALB Pri 3 fixed-response 403＋`console-admin-path-deny`（P3）403＋Traefik `console-admin-deny` ✅（W1＋本輪重測）
- WAF 管理規則與速率規則啟用：CommonRuleSet（P1）＋**KnownBadInputs（P6，本輪新增）**＋rate-limit-2000（P2 Block）✅
- 租戶子網域無法經 ALB 存取 console：`tenant999.apps.hwyuan.uk` → 403 ✅（W1＋本輪重測）

**觀察項（不阻擋升等，建議另行處理）**：
- **CommonRuleSet（P1）無显式 Action**（`OverrideAction: None`）— 依 WAFv2 語意等同僅計費不计動作的偵測態樣；「管理規則啟用」的口径建議 owner 確認是否加 Block（有误報風險，故本輪未擅動）。
- **traefik Service 為 internet-facing NLB**（annotation `scheme: internet-facing`、`type: external`，DNS `k8s-traefik-traefik-c783491c35-…elb.us-west-2.amazonaws.com` → 44.224.183.56）— 此為 1.5／1.7 DoD 設計（`*.apps.hwyuan.uk` ALIAS→公網 NLB），但構思上若以 `Host: console.hwyuan.uk` 直打 NLB 可繞過 ALB/WAF；本輪自 Lab 主機直連該 NLB **全 timeout（curl exit 28）**，現況不可達，未構成實際 bypass。NLB 健康／收斂属 1.5／1.7 范疇，建議該包確認。
- DoD 文字「→ 控制節點上的 console」與實作架構不吻合（console frontend 跑在工作節點经 Traefik；控制節點跑的是 traefik-admin）— 功能意圖（console 经 ALB→Traefik、admin 经 ALB→控制節點）已達成，文字屬過時，留維護者判定。

**升等理由**：DoD 五項全數達成且 live 實測通過；W1 唯一 ⚠️（SQLi 探针 200）已以自建規則＋KnownBadInputs 雙重補上並實測 403。

### 1.6a 營運後台 HTTPS 登入與 Traefik-admin — 建議維持「部分」（加註記）

**DoD**：「Traefik-admin 以 hostNetwork 在控制節點監聽 8443（自簽憑證），安全群組只允許 ALB；ALB 的 `admin.hwyuan.uk` 規則先 `authenticate-cognito`（營運者帳號池）再以 HTTPS 轉送；未登入時被導到登入頁，**租戶帳號登入不了**；後台提供營運畫面、`/api/v1/admin/*`、Argo CD、Grafana（各自再以 OIDC 接同一個帳號池 `[待實測]`）；kubectl 只能經 SSM 通道…」

**已達成（W1＋本輪補測）**：
- Traefik-admin hostNetwork:8443（控制節點）＋SG 只允許 ALB＋自簽憑證 ✅（UA5 commit `911b229`／`4f6dec6`）
- ALB Pri 1：`admin.hwyuan.uk` → authenticate-cognito（池 `hwyuan-operators`，client `78pnhqbog7fsfcla5aqpkcou9p`）→ TG `hwyuan-admin-traefik-tg`（HTTPS:8443，control 節點 target healthy）✅
- 未登入導向登入頁：GET admin → 302 → Hosted UI authorize ✅（W1 E2E 全流程：帳密→MFA TOTP→code exchange→backend 200）
- **租戶帳號登入不了 — 本輪補測通過**：於租戶池建 throwaway 用戶（`bg3-negtest@live.asia.edu.tw`，temporary-password 未入文件），持其帳密打 operators Hosted UI → **401「Incorrect username or password」**，停在登入頁，未導向 admin ✅。另實測租戶池 PreSignUp lambda 網域限制（僅接受 `asia.edu.tw`／`live.asia.edu.tw`，`hwyuan.uk` 被拒）属既有安全控制正向確認。測試用戶已刪除（admin-get-user 回 UserNotFoundException）。
- operators client 有 secret：無 SECRET_HASH 的 API 呼叫被拒（NotAuthorizedException）— 負向確認 client secret 強制生效 ✅

**殘缺（维持「部分」的理由）**：
- DoD 明文含 **`[待實測]`** 子項：「後台提供…Argo CD、Grafana（各自再以 OIDC 接同一個帳號池）」— Argo CD／Grafana 的 OIDC 同池接續未 live 實測；且 Grafana ALB 規則（Pri 2）**未挂 cognito**（W1 待處理項 2，另包處理）。
- 「kubectl 只能經 SSM 通道（IAM Identity Center＋MFA、CloudTrail StartSession）」子項本包未實測（属 0.x SSM 包范疇，矩陣他列已有註記）。
- 依 Y1 判定規則「工作包明示維持部分或殘留未測項者只加註記」→ **1.6a 不升，加註記**（主登入鏈＋租戶拒絕已補證；OIDC 子項與 SSM 子項待測）。

### 1.6b 反向代理安全設定 — 建議升「完成」

**DoD**：「依 architecture〈介面定義 16〉設定 TLS 政策、來源 IP 信任範圍、限流、console 的 HSTS／CSP／Cookie、移除平台版本標頭、請求大小與逾時；Traefik dashboard 與 ping 不對外；以 securityheaders 類工具檢查 console 得到預期結果」

**逐項核對（UA5 實作＋W1 實測＋本輪補測）**：
- TLS 政策：ALB listener 443 TLS（ACM 萬用憑證）＋TG HTTPS:30091／8443 ✅
- 來源 IP 信任範圍：`trustedIPs: [172.31.0.0/16]`（UA5 values.yaml）✅
- 限流：WAF `rate-limit-2000`（P2 Block，5min/2000）已配置；**未 live 觸發**（需 2000 請求，标注為「已配置、未實測觸發」）
- HSTS：`max-age=31536000; includeSubDomains` ✅（本輪 audit PASS）
- CSP：app 層 nonce 型（WORKPKG-RO，middleware.ts per-request nonce）✅（本輪 audit PASS）
- Cookie：console 頁面 **無 Set-Cookie**（0 個，無 cookie 面；admin session cookie 由 ALB／Cognito 管理）— 空集合達成 ✅
- 移除平台版本標頭：`Server: reverse-proxy`、`X-Powered-By` 不存在 ✅（本輪 audit PASS）
- 請求大小：`console-request-size` middleware（UA5）✅；逾時：UA5 timeouts 設定 ✅
- Traefik dashboard／ping 不對外：Service 只 expose 80／443（NodePort 30879／30091），無 dashboard／ping 端口 ✅（結構性證據）
- **securityheaders 類工具檢查**：本輪以本地 audit 脚本（同類檢查集：HSTS／XCTO／XFO／CSP／Referrer-Policy／Server 消毒／X-Powered-By）檢查 console → **7/7 PASS** ✅（securityheaders.com 外部 API 未用，本地同類檢查達成「得到預期結果」）
- **UA5 遗留第 6 項已修**：`admin-ip-allowlist` placeholder `10.0.0.0/8` → **`172.31.0.0/16`**（VPC 實際值；commit `df36279`，经 git-daemon→Argo auto-sync，platform-traefik-security Synced Healthy，集群 middleware live 已是 `["172.31.0.0/16"]`）。該 middleware 現為 dormant（git 全目录無任何 IngressRoute 引用），改動無執行期影響；日后挂接時 sourceRange 已是正確值。

**升等理由**：DoD 全項實作＋live 複測通過＋本地 securityheaders 類 audit 7/7；UA5 唯一遗留（placeholder）已修並驗證同步。殘留註記：限流未 live 觸發（已配置）。

---

## 二、本輪修復清單

| # | 修復 | 路徑 | 驗證 |
|---|------|------|------|
| 1 | WAF 新增自建 injection 規則 P4／P5（RegexMatchStatement Block） | AWS 端 out-of-band（`hwyuan-console-waf`，id `25c70cec-…`） | SQLi 探针 200→**403**；XSS 探针 403；benign 200 無誤報 |
| 2 | WAF 新增 KnownBadInputs managed rule group P6 | 同上（LockToken `33eac612-…`） | get-web-acl 確認 6 條規則在位；W1 待處理項解除 |
| 3 | 删除 2 個孤兒 Application（1.38 直連殘留） | Argo 端 out-of-band（`c8818350d02170d02680--nextcloud`／`--nginx`） | 34 apps（32 Synced＋2 Unknown）→ **32 Synced、0 Unknown** |
| 4 | `admin-ip-allowlist` CIDR placeholder 修正 | git commit **`df36279`**（git-daemon→auto-sync） | Argo Synced Healthy@df36279；集群 middleware live `["172.31.0.0/16"]` |
| 5 | 租戶池 throwaway 測試用戶（建→測→删） | Cognito `us-west-2_XAPWZNwj1` | 負向登入 401 通過後删除（UserNotFoundException 確認） |

**git 變更**：仅 `platform/traefik-security/middlewares.yaml` 一檔（1 行 CIDR＋註記），经 work repo→git-daemon pod clone→commit→push（作者 hwyuan-lab），diff 確認只動目標行。本地鏡像 `hwyuan-gitops/` 同檔已同步（非 git repo，純鏡像）。

**未動**：STATUS-MATRIX.md（規則）；CommonRuleSet Action（口径问题留 owner）；grafana cognito（W1 待處理項 2，另包）；NLB（1.5／1.7 范疇）。

---

## 三、驗證記錄（2026-12-17）

| 測試 | 結果 |
|---|---|
| Argo apps 總數 | 32 Synced、0 Unknown（孤兒已清） |
| platform-traefik-security | Synced Healthy @ `df36279` |
| middleware admin-ip-allowlist（集群 live） | `["172.31.0.0/16"]` |
| WAF 規則數 | 6（P1 CommonRuleSet／P2 rate-limit／P3 admin-path-deny／P4 injection-query／P5 injection-path／P6 KnownBadInputs） |
| SQLi 探针 `?q=%27%20OR%201%3D1--` | **403**（原 200） |
| XSS 探针 `?x=<script>alert(1)</script>` | **403** |
| benign `/`、`/api/health` | 200（無誤報） |
| `/api` 去前綴 rewrite | 200 `{"status":"ok"}`（backend /health） |
| `/admin`（ALB＋WAF 雙層） | 403 |
| 租戶子網域经 ALB | 403 |
| admin 未登入 | 302 → Cognito Hosted UI |
| 租戶帳號打 operators 登入 | **401 Incorrect username or password**（未導向 admin） |
| operators client secret | 無 SECRET_HASH 的 API 呼叫被拒（強制生效） |
| 租戶池 PreSignUp 網域限制 | `hwyuan.uk` 被拒（僅 asia.edu.tw／live.asia.edu.tw） |
| securityheaders 類本地 audit | **7/7 PASS**（HSTS／XCTO／XFO／CSP-nonce／Referrer／Server 消毒／無 X-Powered-By） |
| console Set-Cookie | 0（無 cookie 面） |
| 測試用戶清理 | admin-get-user → UserNotFoundException |
| 集群健康 | hwyuan-portal frontend／backend 1/1 Running；ecr-secret-refresh CronJob 已恢復（2 Completed） |

---

## 四、升等建議摘要（不改矩陣，留維護者判定）

| 列 | 現況 | 建議 | 核心理由 |
|---|------|------|----------|
| 1.2 | 部分 | **升「完成」** | DoD「platform/* 每子目錄自動成一 Application」達成（30/30 Synced）；孤兒清理後 32 Synced 與宣稱一致；殘缺皆他列范疇 |
| 1.6 | 部分 | **升「完成」** | DoD 五項全達成；W1 唯一 ⚠️（SQLi 探针 200）已補（自建 P4／P5＋KnownBadInputs P6）並實測 403 |
| 1.6a | 部分 | **維持「部分」＋加註記** | 主登入鏈＋租戶拒絕已補證，但 DoD 明文 `[待實測]` 子項（Argo CD／Grafana OIDC 同池）未測、Grafana 無 cognito、SSM 子項未測 — 依 Y1 規則殘留未測項只加註記 |
| 1.6b | 部分 | **升「完成」** | DoD 全項實作＋live 複測＋本地 audit 7/7；UA5 遗留 placeholder 已修（df36279）並驗證同步 |

## 五、待處理／建議（移交）

1. **Grafana ALB 規則挂 cognito**（W1 待處理項 2）— 另包；完成後 1.6a 的 OIDC 子項可一併實測升等。
2. **NLB 收斂確認**（1.5／1.7 包）— traefik Service internet-facing NLB 現況自 Lab 主機不可達（timeout），需確認是 SG 設計或健康問題；若可達，評估 `Host: console.hwyuan.uk` 直打 NLB 繞過 WAF 的收斂（如 NLB 上只挂租戶 router／SG 限源）。
3. **CommonRuleSet（P1）Action 口径** — 現無显式 Action（偵測態樣），owner 確認是否加 Block。
4. **buildkit 投遞前補 kustomization.yaml** — 本地鏡像 `platform/buildkit/` 僅 buildkitd.yaml；入 git 前補，否則 platform ApplicationSet 生成失敗。
5. **限流 live 觸發實測**（低優先）— rate-limit-2000 已配置，未以 2000 請求實測觸發。
6. **KnownBadInputs 重試成功原因** — W1 三次失敗（WAFInvalidParameterException）vs 本輪成功，差異未明（如 Lab 政策更新）；記錄供后续包參考。
