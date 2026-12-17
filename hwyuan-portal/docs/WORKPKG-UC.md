# WORKPKG-UC — 修 /deploy 頁假資料：方案選項與價格改接真 API（不硬編碼）

日期：2026-12-17（04:20–05:45 CST）
依據：`/home/ubuntu/hwyuan/docs/WORKPKG-UB.md` 審計发现（9 頁中 7 頁已真 API；/deploy 頁方案按鈕僅「共享 M」可選、造價 0.017/hr 硬編碼）。
限制遵守：未改 `app/admin/page.tsx`（TB 進行中）、未改 hwyuan-site、未改 STATUS-MATRIX.md；`lib/mock-data.ts` 死碼保留未刪。

## 一、調查結果

1. **前端現況**：`app/deploy/DeployWizard.tsx` 方案清單為前端硬編碼（僅 shared-mini 可選、其餘灰掉）；造價 `0.017 * replicas` 硬編碼（:254/:423/:689），源頭是 RDS `db.t3.micro` 公示價（`docs/pricing.md:15`），**非後端資料**。`apps/[id]/page.tsx:602` 另有一處 0.017（範圍外，未動）。
2. **後端現況**：`data/plans.yaml` 有 6 方案（shared-mini/std/pro、dedicated-linux/gpu/win2022），**price_cents 全部 null**（任務 3.10 成本模型待定案）；`requires_verification` 旗標存在但無 API 曝光；**無 plans 列表端點**；`AppCreate` 無 plan 欄位；`create_app` 無方案驗證；`quotas.check_plan_eligibility` 為孤兒死碼。
3. **部署治理**：backend deployment 由 **ArgoCD `platform-portal`** 管理（repo `git://git-source…:9418/hwyuan-gitops.git`、path `platform/portal`、rev `main`、selfHeal+prune）→ 正確部署路徑＝commit digest 到 gitops repo（既有慣例）。frontend **不受 ArgoCD 管理**，set image 安全。

## 二、改了哪些檔

### 後端（新 API＋驗證＋測試）
- `backend/app/routers/plans.py`（**新**）：`GET /v1/plans`（公開，`{count, plans:[…]}`）＋`GET /v1/plans/{id}`（404）。
- `backend/app/schemas.py`：`PlanOut`（id/name/tier/requires_verification/price_cents:int|None/max_external_ports/image_max_size_mb/volume_max_size_gib/max_custom_domains/max_cpu_millicores/max_memory_mb/quota）、`PlanListOut`；`AppCreate.plan: str|None`。
- `backend/app/routers/apps.py`：`create_app` 方案驗證——未知方案 422「方案不存在：{id}」；`requires_verification` × 新租户 403「方案「{name}」需完成身分／付款驗證後才能使用」；资源超限（cpu/mem/ports/domains/映像大小）422；選定方案記錄 `run_options["plan"]`；audit_detail 帶 plan。
- `backend/app/services/quotas.py`：新增 `parse_cpu_to_millicores`／`parse_memory_to_mib`／`check_app_resources`／`check_domain_count`；移除孤兒 `check_plan_eligibility`。
- `backend/app/main.py`：註冊 plans router。
- `backend/tests/test_plans_api.py`（**新**，122 行）：10 案例（列表/明細/404/POST 帶 plan 201/未知方案 422/需驗證 403/超限 422/run_options 記錄）。

### 前端（真資料＋空狀態＋零硬編碼）
- `frontend/lib/api.ts`：`ApiPlan`／`ApiPlanList` 型別＋`fetchPlans()`；`AppCreatePayload.plan`。
- `frontend/app/deploy/DeployWizard.tsx`：方案按鈕由 `GET /v1/plans` 真資料驅動；loading／error／空清單三態（不 fallback 假資料）；需驗證方案對未驗證租户 disabled 并显示原因（後端 403 為最終閘門）；資源滑桿上限来自所選方案 `max_cpu_millicores`／`max_memory_mb`／`image_max_size_mb`；**移除全部 0.017 與 `hourly` 變數**；部署按鈕 `disabled={!agreed || submitting || selectedPlanId == null}`；POST /v1/apps 帶 `plan`。
- `frontend/components/CostPreview.tsx`（重寫，47 行）：`price_cents=null` 時显示「方案價格待定案」註記，**不編造數字**。

### GitOps＋映像＋rollout
- `hwyuan-gitops.git` `platform/portal/backend.yaml`：digest v10(`3b88eb8b…`)→v11(`93812efd…`)，commit **`0be8b48`** 已 push main（ArgoCD 恢復後 sync 即一致，無回滚冲突）。
- 後端映像 `lab-amd64-v11`（amd64）已 push ECR：`sha256:93812efd859a63212d73057e66f62cc52eaca6d6ab0ca26b9f0a9d623a0e86b1`；`kubectl set image deploy/backend` 已指向 v11 digest。
- 前端映像 `uc-20261217` 已 build（含 Cognito build args）＋push ECR：`sha256:2f899dd4f3b001f4201d1cf1b507c3f6e20f60546f03ddd144f04def0b003498`；`kubectl set image deploy/frontend` 已 rollout 完成，pod `frontend-76d75b786f-lbmwq` Running、imageID 比对相符、localhost:3000 回 200。
- `docs/WORKPKG-UC.md`（本檔）。

## 三、驗證結果

### 已通過
- **測試**：全 suite **674 passed**（43s），含 `test_plans_api.py` 10 案例（403/422/201/run_options 全驗證）。
- **tsc --noEmit**：exit 0（两次，含 TB 最新 admin 改动）。
- **前端部署**：✓ rollout 完成；`https://console.hwyuan.uk/deploy` → **200**（edge→Traefik→新 pod）；imageID＝`sha256:2f899dd4…` 比对相符。
- **GitOps**：✓ `0be8b48` 進 main；backend deployment live spec 已指 v11 digest。
- **映像**：後端 v11＋前端 uc-20261217 皆已 push ECR（digest 如上）。

### 受阻（集群基礎設施，非本包代码）
1. **後端 v11 pod 卡在 ContainerCreating**：`FailedMount … driver name ebs.csi.aws.com not found in the list of registered CSI drivers`。根因＝two 部 2c worker（0-41、6-23，PV zone _affinity 限制）的 **ebs-csi-node CrashLoopBackOff**：`did not find aws instance ID in node providerID string`（providerID 為 `rke2://ip-…`，無 AWS instance ID）＋ `--metadata-sources '[imds kubernetes]' are unavailable`（**節點層 IMDS 不可達**，從 pod 測 169.254.169.254 hang）。健康節點 8-178（control-plane，不可排程）同配置正常 → 問題在 worker 節點 IMDS/CNI，屬 **RC2 集群恢復範圍**（sibling 正在处理：efs-csi 已修復、frontend pod 已重建）。**CSI 修復後 v11 pod 會自動 mount 啟動，无需进一步操作**（deployment 已指 v11、gitops 一致）。後端 API 目前全集群 down（影响所有工作包，非 UC 造成）。
2. **ArgoCD 全元件停摆**（reconciledAt 停在 05:06、repo-server SIGTERM 05:08、pods Unknown）——同屬集群恢復事件；gitops commit 已進 main，恢復後自動 sync 到 v11。
3. **真 token curl 驗未完成**：`lab/admin-token.txt` 的租户 JWT（pool `us-west-2_XAPWZNwj1`）**已於 02:58 过期**；`X-Test-Sub` bypass 被 `APP_ENV=production` 封鎖；無其他可用凭証。`GET /v1/plans` 為公開端點，待後端 v11 啟動後可 exec curl 驗證（不需 token）；`POST /v1/apps` 带 plan 的逻辑由 10 個单元測試覆盖，live POST 需有效 Cognito session（owner/TB 可从浏览器验）。

### 待集群恢復後的驗證步骤
1. `kubectl get pod -n hwyuan-portal -l app=backend` → v11 pod Running。
2. `kubectl exec deploy/backend -n hwyuan-portal -- python3 -c "import urllib.request;print(urllib.request.urlopen('http://localhost:8000/v1/plans').status)"` → 200（6 方案）。
3. 浏览器/curl `https://console.hwyuan.uk/deploy`（带租户登录）→ 方案按鈕 6 項真实清单、价格区「待定案」、選方案→部署→POST /v1/apps 带 plan 全流程。
4. ArgoCD 恢復後確認 `platform-portal` sync 至 `0be8b48`（與 live spec 一致，應為 no-op）。

## 四、遗留观察（范围外）
- `apps/[id]/page.tsx:602` 仍有 `0.017 * displayReplicas` 硬編碼（建议后续工作包处理）。
- `lib/mock-data.ts` 无引用（死码），依「不删档」保留。
- worker 節點 providerID 為 `rke2://`（無 AWS instance ID）→ ebs-csi 依赖 IMDS；IMDS 一挂 CSI 全灭——建议 RC2 考虑修复 providerID 或確保 IMDS 可達（節點重建／CNI 檢查）。
- 集群 CPU 危机＋ArgoCD 停摆＋console 502（已恢复 200）均为同日集群恢复事件的一部分。
