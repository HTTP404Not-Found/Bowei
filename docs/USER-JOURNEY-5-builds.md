# USER-JOURNEY-5｜映像建置（/builds）全流程用戶走查（PB1）

- 走查時間：2026-12-18（台北）＝ UTC 2026-12-17 20:34–20:47
- 走查租戶：`test@example.com`（tenant `56b7e7f0885d40f0ba95e94e6f2afbc1`）
- 前提（同 PU2）：任務指定租戶 `c8818350…` 的 lab 憑證無效，改以 `hwyuan-portal/backend/tests/e2e_full.py` 同款 SRP 流程（`admin-set-user-password` ＋ `AWSSRP.authenticate_user`）即時取 token；**token 只存在記憶體、未寫入任何檔案或本報告**。
- 環境：`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`、`AWS_PROFILE=hwyuan`；backend `BUILD_RUNNER_BACKEND=buildkit`；buildkitd pod `buildkitd-58f5f59d89-4lgvp`（ns `build-system`）Running。
- 集群背景：共享池容量已滿（同 PU2 記錄）——多个租戶 pod Pending、cluster-autoscaler `NotTriggerScaleUp`，影響本走查第 8 步。

## 步驟表

| # | 步驟 | 預期 | 實際 | 證據 | 評級 |
|---|------|------|------|------|------|
| 1 | 未登入開 `/builds` | 提示登入 | 「登入後使用映像建置」＋登入按鈕，不洩漏紀錄 | 截圖（未登入視圖） | — |
| 2 | 登入後 `/builds` | 建置紀錄表＋建立表單 | 紀錄表（Repo／映像／狀態／開始時間／操作）＋表單（repo URL、映像名稱、進階設定）；可见既有 BK3 測試紀錄 6 筆 | 截圖＋`innerText` | — |
| 3 | 建 #1：`https://github.com/docker-library/hello-world/tree/master/amd64`、映像 `pb1-hello` | 提交→排队→建置→成功 | UI 自動識別 subdirectory URL 並預填「建置目錄＝amd64」；**1.6 秒完成**；詳情含 digest、ECR 映像引用、起訖時間 | `GET /v1/builds`：`succeeded`、`uri=…/tenants/t-test/pb1-hello@sha256:c0c6ed36…`；audit `build.register` 20:36:25 | — |
| 4 | 建 #2：`https://github.com/nginx/docker-nginx/tree/master/stable/alpine`、映像 `pb1-nginx` | 同上 | 建置 **16.2 秒**＞前端 15 秒逾時→UI 先顯示「等待回應逾時。建置可能仍在進行，稍後看下方清單。」，清單自動刷新後為「完成」；digest `sha256:27eac913…` | API：`succeeded`、finished 20:40:23；audit `build.register` 20:40:07 | P2-1 |
| 5 | 既有失敗紀錄的可讀性 | 錯誤訊息用戶可讀 | BK3 紀錄中 3 筆為**原始 kubectl jsonpath 除錯訊息**（「s: index 0, length 0. Printing more information for debugging the template…」）；另 2 筆為 buildkit log 摘要（缺 Dockerfile），可讀性較好 | 表格 `innerText`（完整錯誤文字） | P2-2 |
| 6 | 點「以此映像部署」→ `/deploy?image=…` | 第 1 步映像檢查成功 | 第 1 步報「**找不到映像或需登入：… — registry 拒绝匿名存取（HTTP 401；映像可能不存在或为私有…）**」；但映像**確实在 ECR**（digest 比對一致） | `aws ecr describe-images --repository-name tenants/t-test/pb1-hello`（與 pb1-nginx）digest 相符；根因：`backend/app/routers/images.py:75` 以匿名 Registry API 探测，ECR 一律 401→映射為「找不到」 | **P1-1** |
| 7 | 精靈後續步驟 | 狀態一致、欄位合理 | 第 1 步失敗仍顯示 ✓ 且「下一步」可用；第 2 步應用名稱**預填整個 ECR 引用字串**→子網域檢查 404；第 4 步「讀不到映像的連接埠，平台會預設使用 80」＋「私有 Registry 憑證：不需要（**公開映像**）」（ECR 引用被誤判為公開）；應用詳情頁連接埠「不對外」 | 截圖＋`innerText` | P2-3、P2-4 |
| 8 | 部署 `pb1-nginx`（手動改正確名稱）→等 RUNNING→看網址 | RUNNING＋網址可開 | 「部署已送出」成功頁＋URL；`/apps` 顯示 pb1-nginx、詳情「部署中」；pod `test--pb1-nginx-78f6bcf974-zm4hp` **Pending**：`0/6 nodes are available: 2 Insufficient cpu, 3 node(s) didn't match Pod's node affinity/selector, 1 untolerated taint`＋autoscaler `NotTriggerScaleUp`；audit `app.deploy_stalled` 20:42:36（平台有偵測 stalled） | `kubectl describe pod` events；audit logs | **P1-2**（環境） |
| 9 | 清理測試資源 | — | `DELETE /v1/apps/f1327a57…` → 204；pod/deployment 歸零；build 紀錄保留（無刪除端點，屬設計） | kubectl 計數 0 | — |

## 問題清單

- **P1-1｜「以此映像部署」第 1 步對平台自己的 ECR 映像永遠檢查失敗**：`/v1/images/inspect` 用匿名 Registry API 探测；ECR 對匿名請求一律 401，後端映射成「找不到映像或需登入」，誤導（映像存在且為本租戶所有）。連帶效應：連接埠偵測失效（詳情頁「不對外」）、ECR 引用被標為「公開映像」。建議：ECR registry 改走認證路徑（boto3 `describe-images` 或 `GetAuthorizationToken`），至少區分「存在但无法探测」與「不存在」。
  - ✅ **已修正（WORKPKG-PR4，2026-12-18）**：CU1 的 ECR 認證路徑已在码内，真正根因是 (1) `_ecr_basic_auth()` 對 boto3 `authorizationToken`（已是 base64）**双重编码** → ECR 401；(2) gitops 真來源缺 `ecr-pull`→`/docker-config` 挂载（且 secret 挂载档名为 `.dockerconfigjson`，代码已两候选名都试）。修正＋镜像 `pr4-20261218-r1`＋gitops `6d10923` 部署；真 HTTP 实测：pb1-nginx digest ref／docker-hub mirror prefix／公开映像／不存在 digest（404）四案例全符合预期。细节见 `hwyuan-portal/docs/WORKPKG-PR4.md`。
- **P1-2｜集群共享池容量已滿（環境，同 PU2）**：部署 pod 永遠 Pending、autoscaler 無法擴容，本走查無法驗證 RUNNING 與網址。非 /builds 程式問題，但.blocked 端到端驗證。
- **P2-1｜建置 >15 秒時前端顯示逾時警示但建置實際成功**：文案「等待回應逾時。建置可能仍在進行，稍後看下方清單。」可解釋，但採錯誤樣式、且建置期間無進度指示；16 秒建置即觸發（實測）。
- **P2-2｜歷史失败紀錄暴露原始 kubectl jsonpath 除錯訊息**（BK3 3 筆）：對一般用戶不可讀、洩漏內部實作。当前 executor 的失敗文案（含 buildkit log 摘要）已較可讀。
- **P2-3｜部署精靈第 2 步應用名稱預填整個映像引用字串**→子網域檢查 404；網址預覽「帳號」區段空白（同 PU2 P2-8 形態）。
- **P2-4｜精靈第 1 步檢查失敗仍標 ✓ 並允許「下一步」**：狀態不一致，用戶不知該停或該繼續。

## 觀察（非問題）

- CQ1 subdirectory URL 自動識別＋預填建置目錄：兩次建置皆正確提示「已識別 subdirectory URL（分支 master）」。
- 派工為同步：`POST /v1/builds` 阻塞至建置結束；<15 秒者直接顯示「已送出建置：…（完成）」。
- 審計完整：`build.register`×2、`app.create`、`app.update`、`app.deploy_stalled`、`app.delete` 均有記錄。
- 產出映像引用格式正確：`175827184138.dkr.ecr.us-west-2.amazonaws.com/tenants/<ns>/<image>@sha256:<digest>`（digest 鎖定）。
- 取消端點存在，但同步派工使 queued 窗口極短，用戶 practically 無法取消（設計觀察，非缺陷）。

## 驗證結論

- **建置流程：通過**（2 次成功；digest／ECR URI／audit 皆正確；subdirectory 解析正確）。
- **建置→部署交接：部分通過**（入口存在；第 1 步檢查损坏＝P1-1；手动改名称後可完成部署提交）。
- **部署→RUNNING→網址：被集群容量阻擋**（環境性 P1-2），URL 未驗證。
- 未修改任何程式；測試 app 已刪除，2 筆 build 紀錄保留為走查證據。