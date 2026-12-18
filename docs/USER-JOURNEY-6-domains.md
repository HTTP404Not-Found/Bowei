# 用戶旅程 F（PD1）：自訂網域（/domains）全流程走查記錄

- **日期**：2026-12-17（Asia/Taipei）
- **站台**：https://console.hwyuan.uk/domains
- **身分**：以前端正式登入態走訪（Cognito token 由 `hwyuan-portal/backend/tests/e2e_full.py` 同款 SRP 流程即時取得；**token 值不寫入本報告**）。租戶：`test@example.com` → tenant `56b7e7f0…`（與 PU2 相同租戶；既有 app：rz-pvc-check、by1-porttest、cf1-n8n-e2e、cf1-n8n-bad）。
- **測試資源**：僅建測試網域綁定 `pd1-demo.hwyuan.uk`（掛 rz-pvc-check），走查結束已刪除；本地模擬用 scratch SQLite，不定義任何叢集資源。
- **結論先講**：UI／API 骨架完整且狀態機邏輯正確（本地注入 resolver 可走到 `active`），但**線上部署完全沒接 DNS resolver**——` :verify` 在任何情況下都回 `failed`，「DNS 驗證 → 憑證 → 路由 → 訪問」四步中，後兩步（路由、訪問）在程式碼中根本不存在。全流程**無法在線上完成**，屬部署／實作缺口而非 UI 缺陷。

---

## 1. /domains 頁：未登入態

- **預期**：未登入時顯示登入提示，不洩漏資料、無 JS 錯誤。
- **實際**：標題「自訂網域」＋lead 說明正常；區塊顯示「登入後管理自訂網域」＋「登入」按鈕；`window.__qa_errors` 空。
- **證據**：body 文字抽取（未存圖，狀態以文字為證）。

## 2. /domains 頁：登入態與新增表單

- **預期**：載入應用清單、下拉選應用、網域輸入框、空狀態提示。
- **實際**：登入後（sessionStorage token）頁面載入：應用下拉（4 個 app）、網域輸入框（placeholder `www.example.com`）、「目前網址：rz-check.apps.hwyuan.uk」提示、「新增網域」按鈕（空輸入時禁用）、空狀態「這個應用還沒有自訂網域」。無 console 錯誤。
- **證據**：截圖 `uj6-evidence/03-domain-added.png`（含表單與已新增後的卡片）。
- **備註（問題）**：viewport 780px 下標頭「餘額 $0.00」與「更多／營運後台」文字重疊（P2-2，各截圖皆可見）。

## 3. 新增網域（UI）

- **預期**：新增成功、顯示 TXT 驗證紀錄與 CNAME 說明。
- **實際**：輸入 `pd1-demo.hwyuan.uk` → 通知「已新增 pd1-demo.hwyuan.uk。照下方步驟設定 DNS，完成後按「驗證」。」；卡片狀態「等待驗證」；表格顯示 `TXT _hwyuan-verify.pd1-demo.hwyuan.uk = <32 字元 token>`；說明「把 pd1-demo.hwyuan.uk 的 CNAME 指向平台入口。驗證時如果沒指對，訊息會顯示正確的目標。」＋「DNS 生效通常要幾分鐘」。
- **證據**：截圖 `03-domain-added.png`；API `POST /v1/apps/{id}/domains` → 201、`status=pending_verification`、核發 verification_token；audit `domain.add` 20:37:06。

## 4. 驗證路徑：DNS 驗證（TXT＋CNAME）

**要求什麼**（code：`app/services/domains.py`）：一次 `:verify` 同時檢查兩筆紀錄——
1. **TXT 擁有權**：`_hwyuan-verify.<domain>` 的值必須等於平台核發的 token；
2. **CNAME 指向**：`<domain>` 的 CNAME 必須等於 `CUSTOM_DOMAIN_CNAME_TARGET`（平台入口）。
任一不過 → `failed`（`last_error` 記錄原因）；TXT 過、CNAME 過但憑證未簽 → 停在 `verified`。

- **實際（線上）**：按「驗證」→ 通知「pd1-demo.hwyuan.uk：驗證失敗。驗證過程錯誤：DNS resolver 未設定（離線環境）」；狀態徽章「驗證失敗」＋「驗證失敗後需要移除再重新新增。」；「驗證」按鈕消失（僅剩「移除」）。**與 DNS 內容無關——線上的 resolver 根本沒注入**（見 §8）。再按一次（API 層重試）→ 同樣錯誤。
- **實際（真實 DNS 查詢）**：`hwyuan.uk` 的 NS 在 **Cloudflare**（luke/janet.ns.cloudflare.com），本環境無其憑證；Route53 僅有 `apps/tcp/node/internal.hwyuan.uk` 四個子zone，**無法為 `pd1-demo.hwyuan.uk` 建任何紀錄**。`dig TXT _hwyuan-verify.pd1-demo.hwyuan.uk`、`dig CNAME pd1-demo.hwyuan.uk` 皆無回應。→ 真實全流程驗證**缺 DNS 控制權**，無法完成。
- **證據**：截圖 `04-verify-failed.png`；audit `domain.verify` 20:37:22（detail：status=failed、error=DNS resolver 未設定）；dig 查詢結果如上。

## 5. 驗證路徑：TLS 憑證

- **設計**（code：`app/services/certs_boto.py`）：**ACM＋DNS 驗證**（`request_certificate(DomainName, ValidationMethod="DNS")`），**不是 ACME／Let's Encrypt**。僅當 `CERT_BACKEND=acm` 時注入 provisioner；拿到 ARN 即把狀態升為 `active` 並存入 `certificate_ref`。
- **實際**：线上 deploy **未設 `CERT_BACKEND`**（env 全清單無此鍵）→ provisioner 未注入；即使 DNS 驗證通過也只會停在 `verified`（「憑證尚未簽發（provisioner 未設定或失敗）」）。
- **設計缺陷**：provisioner 忽略 ACM 回應中的 `DomainValidationOptions`——憑證請求後處於 **PENDING DNS validation**，需要用戶再發布 ACM 給的 CNAME（`_<hash>.<domain> → _<hash>.…acm-validations.aws`），但 **UI 從未顯示這筆紀錄**；且狀態在拿到 ARN 當下就標 `active`，**「已生效」時憑證其實還沒簽下來**（P1-3）。

## 6. 驗證路徑：補上路由

- **預期**：`active` 後平台應讓該網域實際導向應用（ingress 規則／Route53 紀錄）。
- **實際**：**不存在**。`CustomDomain` 模型只被 `routers/domains.py`、`services/domains.py`、`models.py` 引用；沒有任何 operator、IngressRoute、Route53 程式消費它（cluster 內只有 `*.apps.hwyuan.uk` 的 per-app IngressRoute；`*.apps.hwyuan.uk` 萬用 A Alias 指向 `hwyuan-apps-nlb-2afb41ee0a1b3723.elb.us-west-2.amazonaws.com`，即預期的 CNAME 目標，但自訂網域無任何對應規則）。→ **即使走到 `active`，網域也不會導向應用**（P1-4）。

## 7. 訪問驗證

- **結果**：無法執行。缺三樣：① 真實 DNS 控制權（hwyuan.uk 在 Cloudflare，無憑證）；② 路由實作（§6）；③ 憑證簽發（§5，ACM 驗證 CNAME 未揭露）。
- 本地模擬（§9）可驗證到「狀態機走到 active」為止；模擬中的「訪問」僅為狀態欄位，無實際流量路徑可驗。

## 8. API 矩陣（線上，token 僅留記憶體）

| 測試 | 結果 |
|---|---|
| `GET /v1/apps/{id}/domains`（4 個 app） | 200，全部空_list_（見 §10 孤兒問題：有一筆不可見） |
| `POST …/domains` `pd1-demo.hwyuan.uk` | 201，pending_verification，核發 token |
| `POST …/{id}:verify` ×2 | 200，body `status=failed`、detail「驗證過程錯誤：DNS resolver 未設定（離線環境）」 |
| `not a domain`／`https://www.example.com/x`／`abc.local`／`A_Bad.example.com` | 400（格式不合法／保留內部網域；前端會先剝 scheme，API 層拒绝 URL 輸入） |
| 重複新增同網域 | 400「網域已被綁定」（**全域唯一，無租戶過濾**，見 P1-5） |
| 第 3 個網域（quota） | 422「自訂網域數量 大小 3個 超過方案 shared-mini 上限 2個」 |
| 對不存在 app 新增 | 404「應用不存在」 |
| `DELETE …/{id}` | 204；最終 list 回空 |
| audit 鏈 | `domain.add` 20:37:06 → `domain.verify`(failed) 20:37:22 → `domain.delete` 20:37:32，完整入庫 |

## 9. 模擬驗證（可控制／可模擬部分）

- **pytest**：`tests/test_domains_wpv.py` **8 passed**（含 TXT 失敗、無 resolver  loudly fail、租戶隔離、active 全流程）。
- **本地注入模擬**（scratch 腳本跑真 backend＋真 HTTP，注入 fake resolver＝「租戶已發正確 TXT/CNAME」＋fake ACM provisioner）：`add → 201 pending` → `:verify → 200 **active**`（`txt_verified_at`、`cname_verified_at` 入庫、`certificate_ref=arn:…/pd1-sim`）→ `delete → 204`。**證明狀態機與 API 正確，缺口純在線上接線**。
- **程式碼審閱**：`routers/domains.py`（租戶/app/domain 三層 scope 正確）、`services/domains.py`（狀態機、格式驗證、配額、全域唯一）、`main.py` lifespan（注入 route53/sns/certs/cognito_admin/buildkit——**唯獨沒有 domains DNS resolver**）、deploy env（無 `CUSTOM_DOMAIN_CNAME_TARGET`、無 `CERT_BACKEND`）。

## 10. 孤兒網域配额洩漏（DB 鑑識）

- pod 內 `sqlite:////data/app.db`（唯讀查詢）：`custom_domains` 僅 1 筆——`cc1-130018.example.com`，tenant `56b7e7f0…`（本租戶），app `cc1-e2e-130018` **已 soft-delete**（2026-12-17 13:08）。
- 後果：① 配額計算（`create_domain` 的 count 不過濾 deleted app）→ 這筆**永久佔用 shared-mini 2 個上限中的 1 個**（本次走查實測：新增第 2 筆即 422「大小 3個」）；② app-scoped list 排除 deleted app → **UI 看不見**；③ DELETE 走 `_get_app`（deleted_at IS NULL）→ **404 無法清理**；④ 全域唯一檢查 → 該網域**永久封鎖所有租戶**使用。→ 用戶側無任何自救路徑（P1-5）。

---

## 問題清單

| # | 嚴重度 | 類別 | 描述 |
|---|---|---|---|
| P0-1 | **P0** | 功能 | 線上未注入 DNS resolver（`main.py` lifespan 無 `set_dns_resolver`），`:verify` 永遠 `failed`（「DNS resolver 未設定（離線環境）」）。核心功能線上不可用，但 UI 文案承諾「平台確認擁有權後會自動申請 https 憑證」。 |
| P1-2 | P1 | 設定 | `CUSTOM_DOMAIN_CNAME_TARGET` 未設（預設空字串）：即使 resolver 接上，CNAME 比對目標為空，錯誤訊息會顯示「未指向 （空）」。預期目標應為平台入口 NLB（`hwyuan-apps-nlb-2afb41ee0a1b3723.elb.us-west-2.amazonaws.com`），無任何文件／設定揭露。 |
| P1-3 | P1 | 功能 | 憑證：`CERT_BACKEND` 未設 → 停在 `verified`；且 ACM provisioner 拿到 ARN 即標 `active`，但憑證實為 PENDING DNS validation，ACM validation CNAME 從未顯示給用戶 →「已生效」名實不符。 |
| P1-4 | P1 | 功能 | 自訂網域**無路由實作**：无任何程式消費 `CustomDomain` 建立 ingress／DNS 規則；`active` 後網域不導向應用，訪問驗證不可能。 |
| P1-5 | P1 | 資料 | 孤兒網域配額洩漏＋全域封鎖：deleted app 的 `custom_domains` 列永久佔配額、UI 不可見、DELETE 404 不可清理，且因全域唯一檢查永久封鎖該網域（實證：`cc1-130018.example.com`）。 |
| P2-1 | P2 | UX | 配額錯誤訊息語意怪：「自訂網域數量 大小 3個 超過方案 shared-mini 上限 2個」（「大小」冗字）。 |
| P2-2 | P2 | 視覺 | 標頭在 ~780px 宽「餘額 $0.00」與「更多／營運後台」重疊（截圖 03–05 可見）。 |
| P2-3 | P2 | UX | events／audit 的 detail 為原始 JSON（unicode escape），同 PU2 P2-4 既有問題，domain.* 事件亦同。 |

## 做到哪、缺什麼（总结）

- **完成**：未登入／登入態頁面、新增表單、TXT/CNAME 指示渲染、驗證失敗路徑（UI＋API＋audit）、移除、格式驗證、重複檢查、配額 422、租戶/app scope 隔離、狀態機本地全流程（→active）、程式碼審閱、真實 DNS 查詢、孤兒列 DB 鑑證。
- **缺**：① 線上 DNS resolver 注入（P0-1）；② CNAME 目標設定（P1-2）；③ 憑證 backend 與 ACM validation CNAME 揭露（P1-3）；④ 路由實作（P1-4）；⑤ 真實 DNS 控制權（hwyuan.uk 在 Cloudflare，無憑證）→ 「访问驗證」無法完成；⑥ 孤兒列清理機制（P1-5）。
- **未改任何程式**；測試資源（`pd1-demo.hwyuan.uk` 綁定）已刪除，final list 為空；本地模擬 DB 僅存 scratch。

## 證據檔

- `docs/uj6-evidence/03-domain-added.png`（新增成功＋TXT 表格）
- `docs/uj6-evidence/04-verify-failed.png`（驗證失敗通知＋状态徽章）
- `docs/uj6-evidence/05-domain-removed.png`（移除後空狀態）
- 腳本（scratch，token 不落地）：`pd1_api_test.py`（線上 API 矩陣）、`pd1_sim.py`（本地注入模擬）、`pd1_find_existing.py`