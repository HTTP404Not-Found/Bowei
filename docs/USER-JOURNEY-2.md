# 用戶旅程 B（PU2）：App 管理完整走查記錄

- **日期**：2026-12-18（Asia/Taipei）
- **站台**：https://console.hwyuan.uk
- **身分**：以前端正式登入態走訪（Cognito token 由 `hwyuan-portal/backend/tests/e2e_full.py` 同款 SRP 流程即時取得；**token 值不寫入本報告**）。
- **租戶說明（重要前提）**：任務指定租戶 `c8818350d02170d02680`（其下為 nextcloud、nginx 等既有 app，對應 Cognito 用戶 `112021073@live.asia.edu.tw`）。但 lab 內可用憑證（`lab/tenant-token.txt` 已過期、`lab/sy-temp-password.txt` 對該用戶 SRP 驗證失敗）無法登入該租戶；重設該帳號密碼會構成對非測試帳號的副作用，違反「只讀」原則，故**走查在 token 來源指向的租戶**（`test@example.com` → tenant `56b7e7f0…`）完成。該租戶既有 app 為 rz-pvc-check、by1-porttest、cf1-n8n-e2e、cf1-n8n-bad；自建測試 app 為 `uj2-nginx`（已於走查 end 刪除）。此前提差異一併列入問題清單observations。
- **環境背景**：走查期間叢集共享池容量已滿——cluster-autoscaler 回 `No expansion options`，新 pod 因 `Insufficient cpu`／node affinity 無法排程（Pending）。多項觀察受此影響，已在條目中標註。

---

## 1. /apps 列表

- **預期**：清單正常載入、狀態欄與叢集一致、無卡「載入中」。
- **實際**：載入正常（無卡載入中）；統計卡「應用 4／執行中 2／本月費用 $0.00」；表格欄位：應用、狀態、網址、副本、每個副本、本月費用。狀態顯示：rz-pvc-check 執行中、by1-porttest 執行中、cf1-n8n-e2e 失敗、cf1-n8n-bad 失敗。
- **證據**：截圖 shot-1（列表頁）；GET /v1/apps 200 回 4 筆與表格一致。
- **備註（問題）**：列表「執行中」與叢集實際 phase 不符（見 §5、§13 與問題清單 P1-1）。

## 2. /deploy 部署精靈（建立 uj2-nginx）

- **預期**：五步精靈可走完、映像可解析、部署成功並導向結果頁。
- **實際**：映像 `nginx` 解析成功（digest 鎖定 sha256:54404a4f…、平台 linux/amd64、大小 66.9 MB、連接埠 80/tcp、安全檢查通過）；名稱 `uj2-nginx`；資源預設 1 副本 · 0.5 vCPU · 512 MiB；確認頁需勾同意aos後「部署」才可點；送出後出現「部署已送出」成功頁＋網址＋「查看應用／回我的應用」。GET /v1/apps 立即出現 `uj2-nginx`（status=creating、subdomain=uj2-nginx-test.apps.hwyuan.uk）。
- **證據**：截圖 shot-2（成功頁）；audit `app.create` 20:14:53、`app.image_mirrored` 20:15:09。
- **備註（問題）**：成功頁與詳情頁的網址預覽中「帳號」區段為空白但仍顯示標籤（P2-8）。

## 3. 詳情頁概覽（/apps/[id]）

- **預期**：基本資料齊全、tab 結構可用。
- **實際**：顯示映像（含 ECR digest）、狀態「部署中」、副本數、每副本資源、執行模式、連接埠 80（唯讀）、儲存空間（無）、資料保存（重啟後清空）、OS、建立／最後更新時間；另有「執行一次性工作」區與「本月用量」區。tab：概覽／擴縮與資源／用量／日誌與終端／事件與設定（`?tab=` 驅動）。Hero 區有「開啟應用」「重啟」按鈕。
- **證據**：截圖 shot-3（overview）；ERROR app（cf1-n8n-bad）概覽亦正常渲染（狀態「失敗」、連接埠 5678）。
- **備註（問題）**：程式碼中概覽 tab 應有「Pods」面板（含「刪除此 Pod」，DB1 功能），但**線上 bundle 不含該字串**（curl 全部 chunk 檢查無「刪除此 Pod」）→ 前端舊版未部署（P2-9）。

## 4. 日誌（stdout/stderr 分頁）

- **預期**：有串流／最近 N 行／下載／清空，且可按標準輸出、錯誤輸出過濾。
- **實際**：控制齊全：開始即時串流、最近 100 行、下載、清空、全部／標準輸出／錯誤輸出、跟隨最新、自動換行；說明文字「即時顯示所有副本的輸出，最多保留最新 500 行」。對 Pending pod：「還沒有日誌」；按「最近 100 行」回「已讀取最近 0 行」，無報錯。
- **證據**：截圖 shot-4（logs tab）。
- **結論**：UI 完備；因無 Running pod，無法驗證實際日誌內容（環境因素）。

## 5. 終端

- **預期**：對 Running app 可開 shell；hostname 等於 pod 名；`ls /` 為真目錄。
- **實際**：
  - 對 Pending 的 uj2-nginx：按「連線」後顯示清晰錯誤——「無法開啟真實容器終端：PodNotReadyError：…Pod 存在但尚未 Running…：test--uj2-nginx-58657b5bb7-zp2vz：Pending。Pending 通常在等排程或節點資源…」，並附處理建議；狀態變「已中斷」＋「重新連線」；事件區留下 `app.terminal.attach`（含 error 明細）。**錯誤處理良好**。
  - 對列表顯示「執行中」的 by1-porttest：錯誤為「PodNotFoundError：namespace t-test 內沒有可用的 Running Pod（label hwyuan.uk/app-id=ca9c…）／候選 4 個」→ **與列表「執行中」矛盾**（P1-1）。
  - hostname／`ls /` 驗證**無法完成**：本租戶在走查時段內没有任何 Running pod（集群容量滿），屬環境限制而非 UI 缺陷。
- **證據**：截圖 shot-5（終端錯誤）、shot-6（by1 終端錯誤）；kubectl：`rz-pvc-check-…` phase=Pending、node=<none>；`-l hwyuan.uk/app-id` 僅此一筆。

## 6. 事件（事件與設定 tab）

- **預期**：部署、擴縮、重啟等動作即時呈現。
- **實際**：表格顯示完整 audit 鏈：`app.create`(20:14)、`app.update`(rebalance)、`app.image_mirrored`、`app.deploy_stalled`(reason="rollout not ready and no error condition")、`app.terminal.attach`；上方 SSE 狀態徽章「連線中…」。
- **證據**：截圖 shot-7（events）。
- **備註（問題）**：「內容」欄直接顯示原始 JSON（P2-4）；SSE 徽章停留「連線中…」未確認何時變已連線（未深究）。

## 7. 重啟（202 非同步）

- **預期**：非同步、立即回覆、結果落在事件區。
- **實際**：按「重啟」後通知「已送出重啟，背景重建中；完成後結果會顯示在下方事件區。」；audit 留下 `app.restart` 20:21:27。符合非同步設計。
- **證據**：截圖 shot-8；audit_logs。

## 8. 拡縮（副本／資源）

- **預期**：可調副本數並套用。
- **實際**：擴縮與資源 tab 有 #replicas（1–20）、每個副本 CPU（millicores）、記憶體（MiB）、自動調整開關（含節點維護自動搬移）、方案上限資訊。流程：改值 →「預覽費用與配額」→「套用變更」才可點。實測 1→2：套用後通知「已套用，副本正在更新。」、API replicas=2；再 2→1：API replicas=1。**功能正常**。
- **證據**：截圖 shot-9；GET /v1/apps 两次確認 replicas。
- **備註（問題）**：未點「預覽」前「套用變更」灰色且無任何說明告知需先預覽（P2-5）。HPA 開啟時後端會拒絕手動副本數（400）——本次未觸發（HPA 預設關閉）。

## 9. 更改 port（PA1–3 現況記錄）

- **預期**：若已部署應有 UI 入口。
- **實際**：**線上無任何改 port 入口**：詳情頁連接埠僅唯讀顯示；前端 repo 有 `components/PortEditor.tsx` 但**未被任何頁面 import**；後端 PATCH /v1/apps 支援 run_options.ports（無獨立端點）。記錄現況：功能未上線。
- **證據**：grep 前端 import 無 PortEditor 引用；詳情頁截圖。

## 10. 刪除 pod

- **實際**：**線上無此按鈕**。後端已有 `DELETE /v1/apps/{app_id}/pods/{pod_name}`（apps.py:585，真集群走 kubectl delete pod）；前端 repo 概覽 tab 有 Pods 面板＋「刪除此 Pod」，但線上 bundle 無該功能（見 §3）。記錄現況：API 存在、UI 未部署。
- **證據**：bundle curl 檢查、grep 前端行 896–929。

## 11. 刪除 app（prune 驗證）

- **預期**：確認對話框 → 刪除 → 集群與 DB 乾淨移除。
- **實際**：事件與設定 tab 底部 danger zone「刪除 uj2-nginx」；confirm 後導向 /apps，列表剩 4 筆、統計更新。集群側驗證全乾淨：ArgoCD Application `test--uj2-nginx` 消失、無 pods/deploy/svc、無 ingress/certificate；DB `deleted_at=2026-12-17 20:23:37`。
- **證據**：截圖 shot-10；kubectl grep uj2 無殘留；sqlite 查詢。
- **備註（問題）**：刪除後 status 欄位仍留舊值 `CREATING`（P2-6）；audit 無 `app.delete` 紀錄（删除不留稽核軌跡，P2-6）。

## 12. 主導航掃頁

| 路由 | 結果 |
|---|---|
| / | ok（商店） |
| /apps | ok |
| /deploy | ok |
| /compose | ok（見 §13） |
| /builds | ok（見 §14） |
| /usage | ok（用量儀表板） |
| /billing | ok（帳單，本期 2026-12-01 起） |
| /settings | **404**（This page could not be found.） |
| /domains | ok（自訂網域） |
| /registries | ok（私有 Registry） |
| /account | ok（帳號與資料：空間、配額、操作紀錄） |
| /report | ok（檢舉濫用） |
| /admin | 403 Forbidden（租戶用戶正確被擋） |

- **備註（問題）**：/settings 不存在（P2-2）；頂部导航對租戶用戶顯示「營運後台」連結（href=/admin），點擊得 403（P2-3）。

## 13. /compose 匯入

- **預期**：頁可開、可貼 compose、可驗證。
- **實際**：頁正常；貼入單服務 compose 後「只驗證格式」→「格式正確，可以轉換。」；映像查詢表 1/1 已確認（nginx:1.27、digest、大小、架構、連接埠 80）；「我的堆疊」已有歷史紀錄（bk3-demo 已建立、bz7e2e／bz7e2e2 失敗）。未建立新堆疊（避免多余資源）。
- **證據**：截圖 shot-11。

## 14. /builds 建置頁

- **實際**：頁正常，有「建置紀錄」表；既有 3 筆失敗紀錄（octocat/Hello-World → bk3-test*），錯誤訊息為**原始 jsonpath 模板除錯文本**（"s: index 0, length 0. Printing more information for debugging the template…"）直接顯示給用戶（P2-7）；失敗原因為 buildkitd pod 查無（集群容量因素）。未新 builds（避免浪費失敗資源）。
- **證據**：页面文本 dump。

## 15. 狀態一致性（交叉驗證）

- kubectl：`rz-pvc-check-7cd96949f9-jp6x6` phase=**Pending**、node=<none>；by1-porttest 無 Running pod；但列表與詳情頁均顯示「執行中」，統計卡「執行中 2」。
- **結論**：後端 status 未隨集群 phase 同步（reconciler  gap），對用戶造成誤導（點「開啟應用」或終端都會失敗）。→ P1-1。
- 新 app（uj2-nginx）停在「部署中」＞5 分鐘：根因為集群容量滿（pod Pending、autoscaler No expansion options）；UI 仅在事件區給英文 reason（`rollout not ready and no error condition`），無中文指引或「集群額滿」提示。→ P1-2。

---

## 問題清單

### P0（阻斷）
- 無。列表、部署、詳情、日誌、事件、重啟、拡縮、刪除 app 均可完成。

### P1（嚴重）
1. **狀態與集群實際不同步**：列表／詳情顯示「執行中」的 app（rz-pvc-check、by1-porttest）在集群中 pod 為 Pending 或不存在；統計卡「執行中 2」同樣失真；用戶對其開終端必得 PodNotFoundError。reconciler 應把集群 phase 回寫 status。
2. **容量額滿時新 app 無限期停在「部署中」且無用戶可懂的原因**：pod 因 Insufficient cpu／affinity 排程失敗、autoscaler 無擴容選項；UI 仅事件區英文 reason，無「集群容量額滿／請稍後或聯繫管理員」等指引，用戶無從行動。

### P2（小）
1. 窄viewport（實測 ~780px）頂部导航文字重疊：「餘額 $0.00」與「營運後台」叠字。
2. `/settings` 404（導航亦無此入口；帳號相關功能在 /account）。
3. 租戶用戶頂部顯示「營運後台」連結（→/admin），點擊得 403；入口不應暴露或應依角色隐藏。
4. 事件表「內容」欄顯示原始 JSON，對一般用戶可讀性差。
5. 「套用變更」在未點「預覽費用與配額」前灰色禁用，且無說明文字告知因果。
6. 刪除 app：(a) audit 無 `app.delete` 紀錄，删除不留稽核軌跡；(b) deleted app 的 status 欄位留舊值（CREATING）。
7. /builds 失敗紀錄直接显示原始 jsonpath 模板除錯文本給用戶。
8. 網址預覽／詳情頁的「帳號」區段為空白但仍显示標籤（部署成功頁同）。
9. 功能未部署現況記錄：刪 pod（後端 API 與前端代码俱在、線上 bundle 無）；改 port（PortEditor 元件未被任何頁引用、無 UI 入口）。
10. 租戶前提差異：任務指定租戶 c8818350…（nextcloud/nginx 所在）與 token 来源租戶（56b7e7f0…）不一致；lab 憑證無法登入前者，走查於後者完成（見開頭說明）。

---

## 結論

核心旅程（建→看→改→刪）功能完整、錯誤訊息品質佳（尤其終端 PodNotReadyError 的解釋與建議）、刪除 prune 乾淨。主要風險集中在**狀態同步**（P1-1）與**容量額滿時的用戶溝通**（P1-2）；其餘為文案／responsive／稽核／未部署功能等 P2 級。