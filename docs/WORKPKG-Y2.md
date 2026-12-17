# WORKPKG-Y2｜STATUS-MATRIX 第十三版補併（v13.1）

- **日期**：2026-12-17
- **範圍**：補併 Y1（第十三版）因目錄分散而漏收之 7 份 WORKPKG；僅改 `/home/ubuntu/hwyuan/STATUS-MATRIX.md` 與新增本檔；未改任何其他檔；未寫入任何金鑰。
- **方法**：逐份全文讀取 7 份結論 → 逐列比對 `plan/docs/tasks.md`（v0.11，2026-12-16）DoD 原文 × 矩陣現況列 × WORKPKG 判定 → 有證據才升等；沿用 Y1／KJ／NV「有條件升等附口徑註記」慣例。

## 一、讀取的 7 份與判定摘要

| 檔 | 位置 | 涉及矩陣列 | 內文判定摘要 |
|---|---|---|---|
| UA8 | hwyuan-portal/backend/docs/ | 2.5、2.6、2.7、2.22、2.23、2.24、2.26 | 7 列逐一判定：僅 2.6「CLI 未實測」缺口閉合（8 tests＋live 真子行程）；2.5 前端 UI 範圍外；2.7 buildkit 0 待叢集端；2.22「確認無缺口、未改動」；2.23 保留期待法規確認；2.24 30 天冷卻期未做；2.26 AWS Budgets／per-tenant 儲存待。自身驗證 695 passed |
| V3 | hwyuan-portal/docs/ | 1.43c、1.54 | node_sync（kubectl→nodes 表，補 UA10-B3 根因）＋POST nodes:sync＋GET tenants（B6）；真 token E2E：5 節點真用量 200 |
| V4 | hwyuan-portal/docs/ | 1.40、1.43 | terminal WS 真 exec、:restart 真重建、:run-job 真 Job（succeeded）；751 passed；attach interactive 仍 mock 501 |
| W4b | hwyuan-portal/docs/ | 1.53、1.61 | 實作 Y1（UA9）移交之「portal-api 租戶總量檢查」：plans.yaml 六方案 max_apps【推定】＋check_app_count 超限 422＋12 tests；全 suite 780 passed |
| W7b | lab/rc4-git/work/docs/ | 1.51 | descheduler commit 已同步（cfe11d3）、CM 完備；但 DoD「單台實際 CPU>70%」演練未做、LowNodeUtilization 為 requests-based 與口徑不符 |
| X1 | hwyuan-portal/docs/ | 1.43c、1.53、1.54 | 部署 W3／W4b 至 Lab；alembic upgrade head→b7d2e9f4a1c6（＝UA10-B1 requests 欄）；autoscaling/groups 200（B4）、control-plane 200（B5）；781 passed |
| X3 | docs/ | 1.40（佐證） | DEMO-WALKTHROUGH.md 159→338 行（純文件）；logs WS 真 token 實測收到 0x81 首幀；cloud.hwyuan.uk HTTPS 404（LE 憑證未掛）／HTTP 200 |

**W7**：查無檔（用戶明示），未併入。**W7d**：撰寫時仍在跑、其不寫矩陣，未併入。

## 二、升等（2 列，部分→完成）

### 1.43c 前端：營運節點與容器分配總覽（部分→完成）
- **DoD**：三個可用區欄位、節點卡片（要求與實際用量並列、容器方塊）、KPI、ASG 表、重新平衡面板、事件時間軸；**畫面數字與 kubectl 查詢一致**。
- **判定**：UA10 列之缺口 B1～B6 全數閉合且部署至 Lab——
  - B3（根因，cluster→DB 用量同步無寫入者）：V3 `node_sync`（kubectl get nodes／metrics／pods→upsert nodes 表；背景排程器＋POST /v1/admin/nodes:sync）→「數字來源即 kubectl」，UA10 明示「B3 完成後前端現有代碼無需再改即可顯示真實數字」；
  - B1（Node 無 requests 欄）：alembic `b7d2e9f4a1c6`「nodes requests columns (WORKPKG-W3 / UA10-B1)」，X1 已 upgrade head；
  - B2（per-node pods）／B4（ASG list）／B5（control-plane）：X1 真 token 實測端點 200；
  - B6（租戶清單）：V3 GET /v1/admin/tenants。
- **殘留（如實記錄）**：ASG 表因 Lab 無 ASG 為誠實空狀態（端點已上、回 []）；容器方塊租戶著色待前端消費 B2 端點；ALB 前門瀏覽器 E2E 仍需用戶／TA 實測。

### 2.6 docker-compose 進階（部分→完成）
- **DoD**：CLI `hwyuan compose up -f docker-compose.yml`（經 /api/）；含 `build:` 改用 2.7 Git 建置；評估 Compose OCI 套件（只允許平台審核過來源）。
- **判定**：UA8 補齊「CLI 未實測」缺口——tests/test_cli_compose.py 8 例＋live 真子行程實測（合法 compose→exit 0；含 build:→exit 1 導向 POST /v1/builds）；OCI 評估結論＝不做 compose OCI 推送、一律導向平台 Git 建置（以 UA8 代替缺失之 WORKPKG-NZ 記錄）。三項全閉合。
- **註**：live 實測涵蓋 dry-run 與 build: 阻断路徑（未對 portal 送出真實請求）。

## 三、只加註記、狀態不變（12 列）

| 列 | 現況 | 本輪證據（來源） | 維持理由 |
|---|---|---|---|
| 2.5 | 部分 | 後端 period_start／period_end＋4 tests（UA8） | 前端儀表板 UI 不在 backend/** 範圍；UA8 明示維持原判定 |
| 2.7 | 部分 | build seam 就緒＋live 探測脚本；buildkit 0→exit 1（UA8） | DoD 需叢集端部署 BuildKit；超出後端範圍 |
| 2.22 | 部分 | 後端方案／配額 API 確認完整、未改動（UA8） | 自動套用賴 plan-controller 部署；配額數值 BL-029 待 owner |
| 2.23 | 部分 | retention 實作側完整（8 端點＋service＋purge＋alembic f5e6d7c8b9a0，UA8） | 保留期【待確認 法規需求】；purge CronJob 仍 :latest |
| 2.24 | 部分 | export 新增 usage／builds 欄位（UA8） | 30 天冷卻期未做；刪除不真刪 |
| 2.26 | 部分 | check-from-usage 端點接 usage_records（UA8） | AWS Budgets 未設定；per-tenant 儲存／三條規則數據源未定 |
| 1.53 | 完成 | max_apps＋check_app_count 422＋12 tests；X1 部署（W4b／X1） | 移交殘留閉合；max_apps 數值【推定】待 owner |
| 1.61 | 部分 | 移交之 portal-api 租戶總量檢查閉合（W4b） | 「准入政策與預設網路政策照常生效」集群實測未完成（AW NP 探測 BLOCKED） |
| 1.51 | 部分 | descheduler commit 同步、CM 完備（W7b） | CPU>70% 演練未做；LowNodeUtilization requests-based 與 DoD 口徑不符 |
| 1.40 | 完成 | terminal 真 exec／restart／run-job 實測 PASS（V4）；logs WS 0x81 首幀（X3） | attach interactive 仍 mock 501；DoD「interactive 可 attach」未閉合，殘留如實記錄 |
| 1.43 | 完成 | restart／run-job 升為真集群操作＋前端接線（V4） | 證據強化，無升等空間 |
| 1.54 | 完成 | nodes:sync＋tenants 端點＋Lab 復驗（V3／X1） | cordon／drain、ASG 修改、rebalance 集群層實測未做；NV 有條件口徑不變 |

## 四、統計重算（第十三版補併）

| 狀態 | 全部 | 其中：依決策結案 |
|---|---|---|
| 完成 | **85**（原 83，+2） | 6 |
| 完成（Lab 降級／替代） | 14 | 7 |
| 部分 | **54**（原 56，−2） | 0 |
| 未開始 | 2 | 0 |
| 本機無法 | 0 | — |
| 依決策不做／延後 | 11 | 11 |
| **合計** | **166** | 24 |

未完成口徑：部分＋未開始＝56（原 58）。

## 五、任務列點候選但未改動之列

1.1、1.2、1.8、1.9、1.10、1.13c、2.2、1.55 已由 Y1 第十三版處理（UA4a／UA4b／UA3）；本輪 7 份對其無新升等證據（W7b「32 apps 全 Synced」屬 1.2 之執行面佐證、非 DoD 新閉合；1.43c／2.5／2.6／2.7／2.22–2.26／1.51／1.53／1.54／1.61 之證據已於二、三節處理）。

## 六、殘留與註記

1. W7b 之 Kyverno RBAC ad-hoc 修復 commit `d9cc6c3` 尚未投遞 git-daemon（屬集群維運，矩陣未改）。
2. X3 記錄 cloud.hwyuan.uk HTTPS 回 404（LE 憑證未掛）、HTTP 回 200（狀態頁可達；2.25 狀態未改）。
3. 1.40 attach interactive 仍 mock 501，如實記錄殘留。
4. W7d 仍在跑；其不寫矩陣，本輪未併入，留待後續版本。

## 七、驗證

- 矩陣任務列重算：166 列，狀態分佈 85／14／54／2／0／11，與統計表一致。
- 【WORKPKG-Y2 第十三版補】註記 14 列（升等 2＋只加註記 12）；統計區新增 Y2 更新敘述；檔尾新增「第十三版補併」章節。
- 未寫入任何金鑰（本輪產出僅含既有代號、路徑與公開端點）。
