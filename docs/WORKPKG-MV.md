# 工作包 MV：STATUS-MATRIX 1.41／1.42／1.43／1.43c 缺口對照與補齊（前端）

日期：2026-12-16
範圍：`hwyuan-portal/frontend/**`（app/page.tsx、app/deploy/DeployWizard.tsx、components/TemplateCard.tsx、lib/api.ts、Dockerfile、.env.example、STATUS.md）＋本文件。
約束：不得刪除或搬移任何檔案；同一步驟失敗 3 次即停手；不寫金鑰；繁體中文台灣用字；**不改 STATUS-MATRIX.md**（升完成建議以本文件＋frontend STATUS.md 回填呈現）。

## 背景與證據基礎

STATUS-MATRIX 四列現況（本包唯讀核對，L122／L123／L124／L127）：

| 列 | 狀態 | 矩陣結尾來源註記 |
|---|---|---|
| 1.41 前端版面與商店頁 | 部分 | 【WORKPKG-KJ 第十版】IR：前端接真 API（商店頁） |
| 1.42 部署精靈 | **完成** | 【WORKPKG-KJ 第十版】IL：步驟 4 docker run 解析修正；五步驟完成 |
| 1.43 我的應用 | 部分 | 【WORKPKG-KJ 第十版】IL：日誌／attach REST；attach／重啟／job 仍「尚未支援」 |
| 1.43c 營運節點總覽 | 部分 | 【WORKPKG-KJ 第十版】IR：前端接真 API（重新平衡） |

最新工作包盤點（mtime＋是否改前端原始碼雙重篩選）：**WORKPKG-IL（17:25）為最後一個直接改 `hwyuan-portal/frontend/**` 的包**；其後 MP（18:12）／MC（18:09）僅量測與抽檢（MP：27 項端點檢查全通過、frontend pod 1/1 Running、:30090 五節點全 200；MC：1.43a「✅ 維持（通過）」）。DoD 原文取 `plan/docs/tasks.md` L218–230、畫面元素取 `plan/docs/ui-plan.md` §3–§5。

## 逐列對照結果與判斷

### 1.41（部分 → **建議升完成**）

| DoD 元素 | 證據 | 狀態 |
|---|---|---|
| AppShell 與 AdminShell | `components/AppShell.tsx`／`AdminShell.tsx` | ✅ |
| Cognito 登入 | `lib/auth.ts` implicit flow＋`app/login/page.tsx`（WORKPKG-BI）；EG：operator 池 domain 已建、ALB admin rule 已 `authenticate-cognito` | ✅（前端）；端到端待 infra（見下） |
| 搜尋 | `GET /v1/catalog/search`（M／IR 接通） | ✅ |
| 範本卡片 | `GET /v1/catalog/templates`＋TemplateCard | ✅ |
| **映像詳情** | 先前僅導向 `/deploy`（STATUS.md 1.41 ⚠️） | **本包修正**：modal |
| 貼上映像位址與私有憑證選擇 | 商店頁解析＋`GET /v1/registries` 下拉（M／IR） | ✅ |

- 本包修正：`components/TemplateCard.tsx` 新增選用 `onDetails` prop（向後兼容：未提供時退回導向 `/deploy`）；`app/page.tsx` 新增映像詳情 modal（catalog 原始欄位：映像／持久性／環境變數／卷；檢視模型欄位：名稱／[官方]／說明／分類／建議方案／架構／連接埠／digest 說明；「以此範本部署 →」進精靈步驟 2）。mock 模式無 raw → modal 如實退回檢視模型欄位。
- 前端無法代勞的殘餘（如實標註）：租戶池（`us-west-2_XAPWZNwj1`）console client `43imsqu445q9202lagpnidgnu1` 僅啟用 SRP（`lab/COGNITO-TEST.md`），implicit flow＋回呼 `https://console.hwyuan.uk/login` 屬 infra 端設定；本包已补 `Dockerfile` build ARG（`NEXT_PUBLIC_COGNITO_DOMAIN／CLIENT_ID／SCOPES`）與 `.env.example` 文件，infra 完成後建映像即烘入，前端程式無需再改。
- 判斷：**建議升完成**——比照 1.43b 先例（「無後端端點、UI 如實標註」即升完成）；DoD 各元素要嘛已實作、要嘛已补齊、要嘛前端側完結僅待 infra 設定且 UI 如實退回開發模式。

### 1.42（矩陣已「完成」；本包补 DoD 文字缺口＋修一個真缺陷）

- 「每副本資源滑桿」（DoD 原文）先前為數字輸入（legend 自書「骨架以數字輸入代替滑桿」）→ 本包改**滑桿＋數字輸入雙控制**（CPU 0.05–2、記憶體 64–4096、暫存 1–8 GiB；數字輸入保留較寬范围供專屬節點）。
- **真缺陷修正**：步驟 3 自動擴縮／自動搬移參數原本（a）非控制式（`defaultValue`，值不进 state）、（b）建立時完全丟棄——`POST /v1/apps`（後端 `AppCreate`）不收 autoscaling／rebalance 欄位。本包：參數改控制式（`asMin`／`asMax`／`asTarget`／`asMetric`）→ 反映到步驟 5 確認頁與 CostPreview 上限（原固定 `hourly*3`／`maxReplicas=6`）→ `handleDeploy()` 建立成功後立即 `PATCH /v1/apps/{id}`（`AppUpdate` 收 autoscaling／rebalance，任務 1.53；HPA 存 `run_options["autoscaling"]`，含 `target_utilization`——後端工作包 ML 已补欄位，`lib/api.ts` `AppAutoscalingIn` 同步补）。PATCH 失敗不回滾建立，僅於成功頁顯示警示。
- 如實標註：後端 `AppAutoscaling` 無 metric 欄位（HPA 以 CPU 目標利用率擴縮），「記憶體」指標偏好僅供參考（UI 已加註）；HPA 之後可於詳情頁「擴縮與資源」預覽／套用（任務 1.43a）。
- 判斷：矩陣已「完成」無須變動；本包使 DoD 文字（滑桿）與功能（設定生效）皆成立。

### 1.43（部分 → **建議升完成**）

| DoD 元素 | 證據 | 狀態 |
|---|---|---|
| 列表、狀態徽章（§4.4 八種）、可用區副本分佈 | `/apps`＋`StatusBadge.tsx`＋詳情頁 | ✅ |
| 事件、日誌、終端、attach、刪除 | DW（WS／SSE）＋IL（日誌 REST 快照、attach REST 501 如實顯示、刪除確認 `DELETE /v1/apps/{id}`，AF） | ✅ |
| 重啟、執行 job | `backend/app/routers/apps.py` 僅 CRUD＋`:preview`，無 `:restart`／`:run-job`（grep 確認）；UI 如實顯示「尚未支援」＋title 說明 | ❌ 後端無端點 |
| CPU 曲線 | 無 metrics time-series 端點；已接當月聚合 `GET /v1/usage/summary?app_id=`；即時曲線 UI 如實標註 | ❌ 後端無端點 |
| attach（真實 exec） | `POST /v1/apps/{id}/attach` 設計性回 501（`NotImplementedExecClient`），前端如實顯示 detail | ❌ 後端未接線 |

- 本包無碼改：前端側已閉合（能接的端點都接了，缺的如實標註）。
- 判斷：**建議升完成**——與 1.43b（「每日細節／交易紀錄無後端端點（ui 如實標註尚未支援）」→ 完成）同一判斷模式；重啟／job／即時曲線／真實 exec 需後端补端點後前端再接。

### 1.43c（部分 → **維持部分**）

- DoD 六項元素全 ✅（IR／DW 接通）：三個可用區欄位、節點卡片（要求與實際用量並列＋容器方塊；API 模式以 `NodeOut` 真實加總）、KPI、ASG 表（GET／PATCH）、重新平衡面板（`POST /v1/admin/rebalance` plan／execute／pause／resume）、事件時間軸（audit-logs＋SSE）。控制節點區為固定示意文字、無 cordon／drain 按鈕（符合 ui-plan「控制節點不能從畫面封鎖或排空」；`admin.py` 後端亦僅允許 active 節點 cordon）。
- ❌「畫面數字與 kubectl 查詢一致」：`admin.py list_nodes()` 讀 DB `Node` 表（`db.query(Node)`）；grep 全 repo（backend＋operators＋scripts）查無 cluster→DB 用量同步寫入者；直連叢集查詢非前端職責。**屬後端缺口，前端無法修**。
- 判斷：**維持部分**（唯一未達子項為資料来源問題，非 UI 實作問題；與 1.43 的「如實標註」模式不同——此處數字可能與集群實際不符，不宜以標註帶過）。

## 改动明细

1. **`components/TemplateCard.tsx`**：新增選用 `onDetails?: () => void` prop；提供時「詳情」為 button（開啟 modal），未提供時退回原 Link 導向 `/deploy`（向後兼容）。
2. **`app/page.tsx`**：新增 `detail`／`rawById` state；fetch 範本時留存 catalog 原始欄位（`Object.fromEntries(templates.map(t => [t.id, t]))`）；TemplateCard 传 `onDetails`；新增映像詳情 modal（條件 dt/dd 以 fragment 包裹）；檔案註解補記。
3. **`app/deploy/DeployWizard.tsx`**：新增 `scratchGi`／`asMin`／`asMax`／`asTarget`／`asMetric`／`createdWarning` state；步驟 3 三組滑桿＋數字輸入、自動擴縮控制式輸入＋如實標註；CostPreview 上限改 `0.017 × max(asMax, replicas)`（自動擴縮開時）；步驟 5 資源摘要改真实参数＋新增「擴縮套用」列；`handleDeploy()` 建立成功後 PATCH autoscaling／rebalance（失敗仅警示）；成功頁顯示 `createdWarning`；import `updateApp`／`AppUpdatePayload`。
4. **`lib/api.ts`**：`AppAutoscalingIn` 补 `target_utilization?: number`（對應後端 `schemas.AppAutoscaling`，工作包 ML）。
5. **`Dockerfile`**：新增 `ARG/ENV NEXT_PUBLIC_COGNITO_DOMAIN／NEXT_PUBLIC_COGNITO_CLIENT_ID／NEXT_PUBLIC_COGNITO_SCOPES`（build-time 烘入；未帶入時 `/login` 維持開發模式）。
6. **`.env.example`**：补 Cognito 三變數＋前提說明（租戶池 client 須啟用 implicit flow＋回呼；屬 infra 端設定）。
7. **`STATUS.md`**：1.41 映像詳情／Cognito、1.42 步驟 3 三處回填修正標記＋總結补 WORKPKG-MV 回填行。

## 驗證

- `npx tsc --noEmit`：**exit 0**。首跑 TS2657×3（modal 條件式 `<dt>/<dd>` 多兄弟元素）→ 以 fragment 包裹修正 → 重跑通過。
- `npm run build`：**exit 0**（11 routes；`/` 5.35 kB、`/deploy` 9.34 kB、shared 105 kB）。
- 未部署（部署非本包範圍）；集群端點現況引用 WORKPKG-MP（18:12）量測：frontend pod 1/1 Running、:30090 五節點全 200。
- 未動 `app/admin/page.tsx`／`app/apps/[id]/page.tsx`（WORKPKG-IL 標記 IM 進行中，避免併發寫入；本包無需要改該二檔）。

## 未解事項／建議（供後續工作包）

1. **1.43c 數字與 kubectl 一致**：後端需 cluster→`Node` 表同步（或 admin 端點改直連叢集）——後端工作。
2. **1.41 Cognito 端到端**：infra 端於租戶池建 console client（implicit flow＋回呼 `https://console.hwyuan.uk/login`），建映像時以 `--build-arg` 帶入三值（Dockerfile ARG 已备）。
3. **1.43 重啟／執行 job／即時 CPU 曲線／真實 exec**：後端补端點後前端再接（UI 已如實標註）。
4. **1.43a 詳情頁「擴縮與資源」CPU 目標 % 唯讀**：後端 ML 已补 `target_utilization` 欄位，前端可改可編輯（`app/apps/[id]/page.tsx` 標記 IM 進行中，本包未動）。
5. **1.41 搜尋結果分頁**（ui-plan 畫面 1）：`catalog/search` 無 page／offset 參數，前端全量渲染 hits——可前端切片分頁或待後端分頁。
6. **部署精靈「記憶體」擴縮指標**：後端 `AppAutoscaling` 無 metric 欄位，HPA 僅以 CPU 目標擴縮——UI 已如實標註「僅供參考」。