# WORKPKG-QT1｜對外 port 不設限（shared-mini max_external_ports 0 → 65535）

日期：2026-12-18（Asia/Taipei）
映像：`hwyuan-portal-backend:qt1-20261218`（digest `sha256:be1b1aba4378515f3cf4aee187806cbe2ea197e2f62609a41ed8edc7a19a3a5d`）
GitOps：`hwyuan-gitops` commit `c49e218`（platform/portal/backend.yaml digest）

## 使用者回報

「对外 TCP／UDP／TLS 埠 1 個，超過本方案上限 0 個。」→ 要求「不設限」。

根因：`shared-mini` 方案 `max_external_ports: 0`（`quota.services_nodeports: 0`），
且 `plans_data.py` 有「shared-mini must not allow ports」硬驗證。使用者的 app
（`run_options.plan=shared-mini`）加 `expose=tcp/udp/tls` 埠時，
`apps.py` PATCH → `validate_ports()` → `resolve_max_external_ports()` → 0 → 422。

## 修改

### Portal 後端（hwyuan-portal）

1. **`backend/data/plans.yaml`**：shared-mini `max_external_ports` 0 → **65535**、
   `quota.services_nodeports` 0 → **65535**（NodePort 範圍 1–65535，取最大值＝
   實質不設限）。`services_nodeports == max_external_ports` 一致性驗證保留。
   其他方案不动（shared-std 5、shared-pro 20、dedicated-linux 50、
   dedicated-gpu 20、dedicated-win2022 20）。
2. **`backend/app/services/plans_data.py`**：移除「shared-mini
   `max_external_ports` 必須為 0」驗證（改为 ≥0，即既有 int 驗證）；
   shared-mini `requires_verification=false` 驗證保留。
3. **`backend/app/services/port_validation.py`**：無 hardcoded 0 假設——
   `resolve_max_external_ports()` 動態讀 plans.yaml；回落路徑（未知方案／
   DB UUID／None）回落 DEFAULT_PLAN_ID（shared-mini）＝現在吃 65535。

### 測試（portal 後端）

4. **`tests/test_plans_data.py`**：`test_shared_mini_is_default_and_portless`
   → `…_port_unlimited`（断言 65535）；`expected_ports` shared-mini 0 → 65535；
   `test_shared_mini_with_ports_rejected` → `test_shared_mini_with_ports_allowed`
   （3/3 通過验证）＋新增 `test_nodeport_quota_must_match_max_external_ports`
   （nodeports ≠ max_external_ports 仍拒绝）。
5. **`tests/test_port_validation.py`**：`test_external_quota_shared_mini_zero`
   → `…_unlimited`（tcp/udp/tls 各 1 埠合法）；`resolve_max_external_ports`
   断言 0 → 65535（含回落路徑）。
6. **`tests/test_apps.py`**：`test_patch_ports_over_external_quota_422` 改用
   shared-std（6 個 tcp > 上限 5）維持超額 422 覆盖；新增
   `test_patch_ports_shared_mini_tcp_allowed`（QT1 regression：默认方案
   expose=tcp → 200）。

### plan-controller（hwyuan-operators）

7. **`plan-controller/plan_controller.py`**：移除「shared-mini
   `services_nodeports` 必須為 0」與「未驗證共享方案不得開對外埠」兩條验证
   （否则会拒绝新 plans.yaml、無法 render／apply quota）；trust-level
   （shared-mini 免验证）验证保留。
8. **`plan-controller/tests/test_plan_controller.py`**：
   `test_shared_mini_must_have_zero_nodeports` → `test_shared_mini_may_have_nodeports`。

### 前端

9. 无需改动——`PortEditor.tsx`／`DeployWizard.tsx` 动态读 API 的
   `max_external_ports` 当額度（shared-mini 现在显示「最多 65535 個對外連接埠」）。

## ResourceQuota 同步路徑（查核結論）

- **production portal 不會對 tenant namespace 寫 k8s ResourceQuota**：
  `create_tenant()` 只建 DB 列（`Tenant.quota_apps/quota_cpu/quota_memory_mb`
  为 DB 级額度、app router 检查）；k8s ResourceQuota 的唯一 writes 是
  `hwyuan-operators/plan-controller`（手動 CLI，集群內无 Deployment／CronJob）。
- 实測：`t-c8818350d02170d02680` 與 `t-yuenhowai20050213` 均**无任何
  ResourceQuota／LimitRange** → 集群級 `services.nodeports` 无限制，
  NodePort 建立不会被 quota 挡（使用者报错纯_portal app 级验证，QT1 已修）。
- render 验证：`plan_controller.py render`（新 plans.yaml）→ shared-mini block
  `services.nodeports: '65535'` ✓（同步路徑就緒，隨時可手動 apply）。
- **未对 t-c8818350d02170d02680 apply quota**：该租户 DB plan 为 **shared-pro**
  （TRUSTED、10 pods running）——apply shared-mini quota（pods: 5）会挡死该租户；
  apply shared-pro 则 `services.nodeports: 20`（非 65535）。任务预期值基于
  「该租户在 shared-mini」的假设，与实际不符 → 不创建 quota 物件、如实回报。

## 建置＋部署

1. 後端：`docker buildx build --platform linux/amd64 -t
   175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-backend:qt1-20261218
   --push .` → digest `sha256:be1b1aba…a3a5d`。
2. GitOps：`hwyuan-gitops/platform/portal/backend.yaml` image digest 更新
   → commit `c49e218` → ArgoCD sync（application `platform-portal`，
   Synced/Healthy）→ `rollout status deploy/backend` successfully rolled out。
3. 前端：无改动，不重建。

## 验证

- portal 後端 pytest：目标 5 檔（test_plans_data／test_port_validation／
  test_plans_api／test_apps／test_workpkg_pa4）**91 passed**；全量 `tests/`
  **1156 passed**（另轮）。
- plan-controller pytest：**38 passed**。
- `plan_controller.py render`：shared-mini `services.nodeports: '65535'` ✓。
- production `/v1/plans`（pod 內實測）：shared-mini
  `max_external_ports: 65535`、`services_nodeports: 65535` ✓。
- production pod 內重現使用者錯誤路徑實測：
  `resolve_max_external_ports(plan_id='shared-mini')` = 65535；
  回落路徑（DB UUID）= 65535；
  `validate_ports([tcp×1], plan_id='shared-mini')` = **OK**（不再回
  「超過本方案上限 0」）；
  `validate_ports([tcp×6], plan_id='shared-std')` 仍挡（上限 5，其他方案不动）✓。