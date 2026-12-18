# WORKPKG-PN1：後台「清理」按鈕＋定期清理（殭屍／舊 Pod）

日期：2026-12-18　狀態：程式碼＋測試完成；gitops  manifests 完成（**未 commit／未 apply**，see 部署注意）

## 需求来源

使用者：「你要定期清理啊?? 或者在後台按一個清理按??」→ 两条路径都做：

- **A. 後台 API＋UI**：admin 页面一颗清理按钮（先 dry-run 预览清单，再按一次才实删）。
- **B. 定期清理**：K8s CronJob（gitops），每 30 分钟一轮，与 A 共用同一 service。

## A. 後端

### 新 endpoint：`POST /v1/admin/cleanup`（`app/routers/admin.py`）

- 防护：`require_operator`（与既有 admin 端点一致；非 operator → 403）。
- body：`CleanupRequest{dry_run: bool = True}` — **预设安全**；只有 explicit `false` 才实删。
- 回应：`CleanupOut{dry_run, candidates[], deleted[], errors[], audit_log_id}`。
- audit：每次呼叫写 `AuditLog(action="admin.cleanup", actor=operator.sub, detail={dry_run, candidate_count, deleted_count, candidates[:50], errors[:20]})`。
- K8s API 失败（首次 pods list 抛 `ClusterCommandError`／JSON 解析错）→ **502**，沿用 admin.py 既有惯例。
- 个别删除失败**不中断**：记在 `deleted[].status="failed"`＋`error`（截断 300 字），例如 SA 无 delete 权限时诚实回报（lab 实测 backend SA 无 `delete pods` 权 → dry-run 可用、实删会回 failed，**不擅自扩权**，见 RBAC 节）。

### 新 service：`app/services/pod_cleanup.py`（278 行）

候選規則**僅限四條、不擴大**（使用者明文）：

| # | reason | 规则 | 删除动作 |
|---|--------|------|----------|
| 1 | `failed_pod`／`succeeded_pod` | phase Failed／Succeeded 且 age > 1h；排除系统 ns 白名单 | `kubectl delete pod <n> -n <ns> --wait=false` |
| 2 | `orphan_pod` | ownerReferences 指向不存在的 owner（**只有 kubectl 明确回 NotFound 才算缺失**；Forbidden 等无法确认者跳过并记 errors——绝不误删 owner 实际存在的 Pod） | 同上 |
| 3 | `stuck_terminating` | deletionTimestamp 超过 600s（10 分钟） | `kubectl delete pod … --force --grace-period=0 --wait=false` |
| 4 | `failed_job`（可选） | Job `status.failed > 0` 且 age > 1h；`include_failed_jobs=False` 可关 | `kubectl delete job <n> -n <ns> --wait=false` |

- 系统 ns 白名单预设 `kube-system`／`kube-node-lease`／`kube-public`；可用 env `POD_CLEANUP_SYSTEM_NAMESPACES`（逗号分隔）加值。
- 孤儿检查有上限 `MAX_OWNER_CHECKS=200`，超出记 errors「孤兒檢查截斷」，避免大集群打爆 API server。
- runner 可注入（`runner=` 参数／`_default_runner` 用 kubectl，timeout 60s）→ 测试不打真集群。
- **不碰 DB、不写 audit**（audit 由 router 层写）→ 同一 service 可供 API 与 CronJob 共用。

### Schemas（`app/schemas.py`）

`CleanupRequest`／`CleanupCandidateOut`／`CleanupDeletedOut`／`CleanupOut`（@450–492 区）。

## A. 前端（`frontend/app/admin/page.tsx`＋`lib/api.ts`）

- `lib/api.ts`：新增 `ApiCleanupCandidate`／`ApiCleanupDeleted`／`ApiCleanupResult`／`runCleanup(dryRun)`（`request<ApiCleanupResult>`，POST `/v1/admin/cleanup`）。
- `page.tsx`：新 Section「殭屍 Pod 清理」（放在「邀請使用者」之后、「最近事件」之前）：
  - 按钮「預覽清理清單」（dry-run）→ 结果显示候选表格（ns／名称／原因中文标签／年龄）；
  - **有候选时才出现**红色按钮「執行清理（N 笔）」（dry_run=false 实删）→ 结果显示每笔「已刪除／失败原因」；
  - `errors` 非空时显示「部分資訊無法讀取」提示；`data-testid`：`cleanup-dryrun-btn`／`cleanup-execute-btn`／`cleanup-table`／`cleanup-summary`／`cleanup-errors`／`cleanup-error`。
  - 两阶段设计＝使用者要的「先 dry-run 显示清单；再按一次才执行」。

## B. 定期清理（gitops）

### 新 job 模块：`app/jobs/pod_cleanup.py`（113 行）

- `--once`：单轮执行后退出（CronJob 模式）；单轮失败（首次 list 抛错）→ **exit 1**（让 CronJob backoff／告警）。
- `--loop [--interval N]`：常驻回圈（备选部署型态；单轮失败只记 log 不退出）。
- env：`POD_CLEANUP_DRY_RUN`（观察期可 true＝只算不删）、`POD_CLEANUP_INTERVAL_SECONDS`（默认 1800）、`POD_CLEANUP_SYSTEM_NAMESPACES`。
- 不连 DB、不写 audit_logs（删除证据在 K8s events 与 Job log）；stdout 输出 JSON summary（candidate_count／deleted／delete_failed／errors）。

### 新 manifest：`hwyuan-gitops/platform/pod-cleanup/`

- `cronjob.yaml`：SA `pod-cleanup`＋ClusterRole `hwyuan-pod-cleanup`（pods／jobs `get,list,watch,delete`；owner 资源 replicasets/statefulsets/daemonsets/replicationcontrollers **唯读**）＋ClusterRoleBinding＋CronJob。
  - `schedule: "*/30 * * * *"`（每 30 分钟）、`concurrencyPolicy: Forbid`、`backoffLimit: 2`、`activeDeadlineSeconds: 600`。
  - 映像沿用 backend `…hwyuan-portal-backend:latest`＋`imagePullSecrets: ecr-pull`；`runAsNonRoot`／`runAsUser: 10001`；resources 比照 retention-purge。
  - **不复用 backend SA**：backend SA 经 WORKPKG-BZ5 刻意收窄（无全集群 pods delete），故用专属 janitor SA；系统 ns 排除由 service 层白名单保证。
- `kustomization.yaml`：只列 `cronjob.yaml`（比照 retention-purge）。
- 不写任何金鑰（沿用既有 CronJob 惯例）。

### 部署注意（重要）

1. **未 apply**：lab 目前 `:latest` 映像是旧版（不含 `app.jobs.pod_cleanup`），直接 apply 会 `ModuleNotFoundError` → **待下次 backend 映像建置后再 apply**（`kubectl kustomize platform/pod-cleanup/ | kubectl apply -f -`）。
2. **未 commit／未 push**：`hwyuan-gitops` repo 内 `platform/pod-cleanup/` 目前 untracked，交给 orchestrator 决定 commit 时机（避免与 in-flight 子代理冲突）。
3. ArgoCD 若 sync `platform/`，ApplicationSet 会自动纳管为 `platform-pod-cleanup`。
4. 备选方案（若不想动集群 RBAC）：Hermes cronjob 每天跑一次 kubectl 清理——但 RBAC 问题依旧（backend SA 无 delete 权），且 cronjob 跑在 host 端、证据链较弱；K8s CronJob＋专属 SA 是较干净的做法。

## 测试

- 新 `backend/tests/test_pod_cleanup.py`（13 条）：
  - service：四规则各测（旧 Failed/Succeeded、系统 ns 排除、孤儿 NotFound vs Forbidden vs ok、stuck>10min 带 `--force --grace-period=0`、一般删除不带 force、失败 Job 可选开关、jobs 清单不可用只记 errors、删除失败不中断、dry_run 零删除）；
  - endpoint：非 operator 403、空 body 预设 dry_run=true＋audit（`admin.cleanup`、actor、candidate_count）、execute 回报 per-item status＋deleted_count、集群错误 → 502；
  - job：`--once` 成功 exit 0／集群错误 exit 1。
- **结果：13 passed；backend 全套 1097 passed**（基线 1054＋本包 13＋其他 in-flight 包）；`tests/test_admin_ops.py` 8 passed 无回归。
- 前端 `npx tsc --noEmit` 干净。
- `kubectl kustomize platform/pod-cleanup/` 渲染正常。
- lab 真集群 dry-run smoke：见下节验证记录。

## 验证记录（2026-12-18，lab 集群）

- `run_cleanup(dry_run=True)` 真集群实跑：候选数、errors 输出（见回报）。
- 权限事实：`kubectl auth can-i delete pods -n t-alice --as=system:serviceaccount:hwyuan-portal:backend` → **no**（BZ5 收窄的预期结果；admin 按钮实删在 lab 会诚实显示 failed，CronJob 用专属 SA 不受此限）。

## 已知限制／缺口

- `ContainerStatusUnknown` 的 pod（lab 实测有 2 个）**不在**使用者四条规则内 → 依「只这些，不扩大」不纳入；如需处理请明示（可加为第五条规则）。
- Pending pod 不清理（不在规则内）。
- 孤儿检查受 `MAX_OWNER_CHECKS=200` 上限约束（超出记 errors）。
- CronJob 与 admin 按钮的删除行为一致，但 audit 只有 admin 按钮路径会写（CronJob 不连 DB）。