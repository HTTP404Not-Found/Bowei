# USER-JOURNEY-1｜用戶旅程 A：註冊／登入 → 商店 → /deploy → 部署 → 開網址

- **日期**：2026-12-18（Asia/Taipei）
- **站台**：https://console.hwyuan.uk（API 同源 `/v1/…`；Cognito hosted UI `hwyuan-console.auth.us-west-2.amazoncognito.com`，池 `us-west-2_XAPWZNwj1`）
- **方式**：HTTP 實測（真 Cognito token，AWSSRP）＋瀏覽器實測（注入 token 模擬登入）。只讀＋建立測試資源；**未改任何程式／叢集設定**。
- **測試資源**：app `uj1-nginx-12172005`（已於旅程結束 DELETE 清理）、Cognito 測試用戶 `uj1-test-12172005@asia.edu.tw`（已 admin-delete-user 清理）。token 只留記憶體，未寫入任何檔案或報告。
- **截圖**：`docs/uj1-evidence/`（01-login／02-shop／03-deploy-step1-inspect；其餘畫面為會話中擷取，app 已清理無法重現者以 HTTP／kubectl 文字證據代替）。

## 結果表

| 編號 | 步驟 | 結果 | 分級 | 描述 | 證據 |
|---|---|---|---|---|---|
| J1 | 未登入 GET `/`（首頁／商店） | PASS | — | 商店公開可逛（HTTP 200），未登入亦可看範本與搜尋；部署動作需登入（設計如此） | HTTP 200；內文為商店內容 |
| J2 | 未登入 `/login` 頁 | PASS | — | 導向清楚：「使用 @asia.edu.tw 或 @live.asia.edu.tw 信箱登入；還沒有帳號的話，可以在下一頁註冊」＋「用學校信箱登入」按鈕＋「先逛商店」連結 | HTTP 200；`uj1-evidence/01-login.png` |
| J3 | 未登入打 API 應 401 | PASS | — | `/v1/apps`、`/v1/tenants/me` 無 token 均拒絕 | HTTP 401／401 |
| J4 | 註冊：非白名單域名（`uj1-outside-…@gmail.com`） | PASS（依預期被拒） | — | Cognito PreSignUp Lambda 擋線，錯誤訊息清楚列出允許域名與收到域名 | `UserLambdaValidationException: PreSignUp failed with error 此註冊邮箱域名不在允许范围；仅接受 asia.edu.tw, live.asia.edu.tw 的邮箱（收到：gmail.com）` |
| J5 | 註冊：校內域名（`uj1-test-…@asia.edu.tw`） | PASS（有流程限制） | P2 | `sign_up` 成功建號，但流程停在 **email 驗證碼**——沒有該信箱無法完成註冊（旅程能走到「建號成功、待驗證」為止）。測試帳號建立後已刪除 | boto3 `sign_up` 回 UserSub；無信箱收不到驗證碼，無法 confirm |
| J6 | 登入後儀表板（租戶資料） | PASS | — | `GET /v1/tenants/me` 200：namespace `t-test`、quota_apps 5、trust_level standard | HTTP 200 |
| J7 | 餘額 | PASS | — | `GET /v1/billing/balance` 200：balance_cents 0 | HTTP 200 |
| J8 | 我的應用清單 | PASS | — | `GET /v1/apps` 200 | HTTP 200 |
| J9 | 商店搜尋「nginx」 | PASS | — | API 與 UI 均帶出結果（nginx official、nginx-ingress… 含星號與「部署」按鈕） | HTTP 200，5 筆；UI 表格見會話截圖 |
| J10 | 商店搜尋「ollama/ollama」 | PASS | — | 带出 ollama/ollama 等結果 | HTTP 200，5 筆 |
| J11 | 商店搜尋貼 Docker Hub URL | PASS（但有問題） | P2 | 搜尋框**不解析 URL**，把整串 URL 當關鍵字全文比對，帶出無關結果（第一筆 `edtasixm11/https`…）。「貼映像位址」是另一個分頁，但用户在搜尋分頁貼 URL 会得到誤導性結果 | HTTP 200；`results[0].repo=edtasixm11/https` |
| J12 | 精選範本 | PASS | — | 36 個範本（Nginx/Apache/Traefik/WordPress…） | HTTP 200 |
| J13 | `/deploy` 不預填 nginx（CV1 新行為） | PASS | — | 映像欄 value 為空，頁面明示「平台不會預填任何映像」 | input `val=''`；文字「尚未輸入映像——請先填入…」 |
| J14 | 讀 registry：`POST /v1/images/inspect` nginx | PASS | — | 回 digest、8 種平台、壓縮大小 66.9 MB、ExposedPorts 80/tcp、安全檢查通過；UI 步驟 1 完整呈現 | HTTP 200；`sha256:54404a4fa906…`；`uj1-evidence/03-deploy-step1-inspect.png` |
| J15 | 安全檢查 `POST /v1/abuse/check-image` | PASS | — | nginx 未命中高風險清單 | HTTP 200；`high_risk=false` |
| J16 | 部署精靈五步驟（映像→設定→資源→進階→確認） | PASS | — | 各步驟均可達、內容合理（方案選擇、副本、docker run 匯入、確認摘要＋AUP 同意核取） | 會話截圖（五步皆走到確認頁） |
| J17 | 部署：`POST /v1/apps`（image=nginx） | PASS | — | 201 建立 `uj1-nginx-12172005`，分配 subdomain；映像自動 mirror 到 ECR | HTTP 201；id=`d35e8012d7024361b5413907ef002350`；events：`app.create`→`app.image_mirrored` |
| J18 | 等 app RUNNING（≤5 分鐘） | **FAIL** | **P1** | 超过 10 分鐘仍 `creating`。根因：pod Pending／FailedScheduling——`0/6 nodes are available: 2 Insufficient cpu, 3 node(s) didn't match Pod's node affinity/selector, 1 untolerated taint`；cluster-autoscaler `NotTriggerScaleUp`（x31）不擴容。**用户視角問題**：UI 只显示「部署中」，無失敗／超時／容量不足提示（後端已有 `app.deploy_stalled` event 但未 surfaced 到畫面） | kubectl describe pod：FailedScheduling；CA log：`Pod t-test/test--uj1-nginx-… is unschedulable`；events：`app.deploy_stalled {reason: "rollout not ready and no error condition", pods: []}` |
| J19 | 點應用網址 | **FAIL** | **P1** | `https://uj1-nginx-12172005-test.apps.hwyuan.uk/` 與 http 均回 **503**（無 ready endpoints，因 J18 未排上節點） | HTTP 503／503 |
| J20 | 頂部导航（窄 viewport） | PASS（但有問題） | P2 | 寬度約 712px 時导航項目重疊：「Compose／更多」與「餘額 $0.00／營運後台」文字互相覆蓋；1440px 下正常。響應式布局缺陷 | 會話截圖（窄／寬兩種 viewport 對比） |
| J21 | 清理測試資源 | PASS | — | `DELETE /v1/apps/{id}` 204 → 再 GET 404；Cognito 測試用戶已刪；token 未落地 | HTTP 204／404；cleanup log |

## 問題匯總

- **P1（2 項，同一根因鏈）**：叢集共享池容量不足（CPU 排不進＋autoscaler 不擴容）使新部署永遠停在 creating，網址回 503；且**用户端没有任何失败／超时／容量反馈**（「我的應用」只显示「部署中」，`app.deploy_stalled` event 不上畫面）。用户旅程在此中斷。屬叢集容量／运维問題＋UX 反馈缺失，本包只記錄不改。
- **P2（3 項）**：
  1. 商店搜尋分頁貼 Docker Hub URL 不解析、以全文比對带出無關結果（J11）。
  2. 窄 viewport（約 ≤760px）頂部导航文字重疊（J20）。
  3. 校內域名註冊停在 email 驗證碼——無信箱者无法完成註冊流程（J5，屬流程設計限制，記錄供产品決策）。

## 觀察（不評分）

- 「我的應用」頁可见其他測試遗留的失敗 app（`cf1-n8n-e2e-test`、`cf1-n8n-bad` 狀態「失敗」）——非本包範圍，未處理。
- `/deploy` 步骤 2 的应用名称會自動以映像名預填（nginx）；若租戶已有同名 app，推送時可能撞名（未實測推送，仅觀察）。
- 租戶 quota_apps=5，目前清單已達 5 筆（含本包測試 app，已刪）；測試 app 删除後配额释放。

## 驗證声明

- 所有 PASS／FAIL 均以實際 HTTP 狀態碼、API 回應、kubectl／cluster-autoscaler log 或瀏覽器畫面為據；無推測性結論。
- 脚本初測曾把 J14（inspect）誤判 FAIL（回應被截断 2000 字元導致解析失敗）；以完整回應重測確認 PASS，表中以重測為準。