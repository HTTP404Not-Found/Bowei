# WORKPKG-DB1：刪除 app/pod 從後台真刪（pod delete 端點＋UI）

日期：2026-12-18 ｜ 范围：MVP（用户指定五项）；finalizer 60s 等问题只记录于本报告，未修。

## 一、做了什麼

### 背景：為何有殭屍 pod？
1. **删 app 只 soft-delete DB**：`DELETE /v1/apps/{id}` 把 DB 记录标记删除后 best-effort 删 Argo Application；HTTP 仍回 204，集群资源是否真删不保证。
2. **Application 删除 60s timeout**：audit_logs 有 2 笔 `app.reconcile_failed`（`kubectl delete application.argoproj.io/… -n argocd --ignore-not-found` → `timed out after 60.0 seconds`）。`argocd_kubectl.py` 预置 runner 硬编码 `timeout=60.0` 且无 `--wait=false` → Application 删不掉、finalizer（`resources-finalizer.argocd.argoproj.io`）滞留 → pod 卡 `foregroundDeletion` Terminating（实测 `test--cc1…--nginx-…-sxgtn` 卡 126m、restarts 19）。
3. **失败后无人重试**：`app_reconciler.reconcile_all` 在 `app/` 内没有任何实际呼叫者 → 一次 sync 失败即永久残留。
4. **未纳管资源**：`t-ua9--wave`／`t-ua9--argowave`（Helm `stack-0.3.1`，DB 无此租户）；t-test 内资源无 `hwyuan.uk/app-id` label；job pod 只有 `hwyuan.uk/job-name` label → `filter_app_pods` 比不中。
5. **RBAC 缺权限**：backend SA 无 `delete` on `jobs`／`replicasets` → 清 `jobrun-*`／旧 RS 会 403。

### 本轮交付（用户指定五项）
1. **`GET /v1/apps/{app_id}/pods`**（`apps.py`，插在 events 端点之后）：租户范围检查（app 不存在/已删/跨租户 → 404）；真集群沿用既有 `app_pod_diagnostics`（phase／node／restarts／waiting reason，best-effort）；mock 后端回空列表。
2. **`DELETE /v1/apps/{app_id}/pods/{pod_name}`**：租户范围检查 → `ops.delete_pod()`；`PodNotFoundError` → 404、`AppOpsError` → 502；成功写 `AuditLog(action="app.delete_pod")` 并 publish `app.pod_deleted` 事件；mock 后端走骨架路径（`mock=true`）。
3. **`KubectlAppOps.delete_pod(app, namespace, pod_name)`**（`k8s_app_ops.py`，`app_pod_diagnostics` 旁）：先 `kubectl get pods -o json`，经 `filter_app_pods` 三段匹配（app-id label → name → instance label）验证 pod 属于此 app；不属于 → `PodNotFoundError`（不发出 delete）；属于 → `build_delete_pod_command`（既有，含 `--wait=false`，秒级返回）。`AppOps` Protocol 与 `MockAppOps` 同步补方法；新增 `PodNotFoundError(AppOpsError)`。
4. **前端**：`lib/api.ts` 加 `listAppPods(appId)`／`deleteAppPod(appId, podName)`（＋`ApiAppPod`／`ApiAppPodDeleteResult` 型别）；app 详情页 overview tab 加「Pods」区块：表格（名称／状态／节点／重启）＋每列「刪除此 Pod」按钮（`window.confirm`，提示 Deployment 管理的 pod 删除后会自动重建；删除中禁用按钮、结果显示于 Notice）。
5. **测试**：`tests/test_workpkg_db1.py` 10 条——ops 层（fake runner，argv 逐字断言、非所属 pod 拒绝且不发出 delete、name fallback、kubectl 失败 → AppOpsError、mock 骨架）＋router 层（mock 后端 GET 空／DELETE 写 audit、404：不存在 app／跨租户、fake real ops：200／404／502 映射）。

### 部署确认（DELETE /v1/apps 真删链）
- 删 app → DB soft-delete → `sync_app(db, app, "delete")` → Argo `delete` Application → finalizer cascade prune（BO1 已加）→ pods/RS/deployment 真删。**前提是该 Application 删得掉**；60s timeout 导致删不掉时资源残留（见上，未修）。
- 新增的 pod delete 端点补上「手动清脚尸」入口：卡 Terminating／CrashLoop 的单个 pod 可直接删，不必等 Argo。

## 二、改了哪些檔
| 档案 | 改动 |
|---|---|
| `backend/app/services/k8s_app_ops.py` | ＋`PodNotFoundError`；Protocol／`MockAppOps`／`KubectlAppOps` 各＋`delete_pod()` |
| `backend/app/routers/apps.py` | ＋`GET /{app_id}/pods`、＋`DELETE /{app_id}/pods/{pod_name}`（run-job 之前） |
| `frontend/lib/api.ts` | ＋`ApiAppPod`、`listAppPods()`、`ApiAppPodDeleteResult`、`deleteAppPod()` |
| `frontend/app/apps/[id]/page.tsx` | ＋imports、＋pods state／`loadPods`／`handleDeletePod`、＋overview「Pods」区块 |
| `backend/tests/test_workpkg_db1.py` | 新档，10 条测试 |
| `docs/WORKPKG-DB1.md` | 本文件 |

未改：`schemas.py`（端点回 plain dict）、RBAC、`argocd_kubectl.py`（timeout）、gitops。

## 三、是否通過驗證
- **pytest 全套件：1011 passed, 0 failed**（基线 1001 ＋ 新增 10；`env -u PYTHONPATH .venv/bin/python -m pytest tests/ -q`）。
  - 注意：若 shell 环境带 `PYTHONPATH=/home/ubuntu/.hermes/hermes-agent`，`tests` namespace 会被 hermes-agent 的 tests 目录遮蔽 → 9 条既有测试（ak/cs1/dd1）报 `ModuleNotFoundError: tests.test_workpkg_bo1`。此为环境噪声、与本包无关（移开新测试档仍失败、纯 python import 同样失败已验证）；干净环境下全绿。
- backend `py_compile` 通过；前端未跑 build（本轮范围外，部署另案）。
- 线上集群未动：新端点需 backend 重新部署后才生效（部署方式：gitops `platform/portal/backend.yaml` image tag；本包未执行）。

## 四、未解决（只记录，未修）
1. **finalizer 60s timeout**：`argocd_kubectl.py` 预置 runner `timeout=60.0` 硬编码、delete 无 `--wait=false` → Application 删不掉是殭屍主因。修法：timeout 调大＋`--wait=false`＋异步确认。
2. **`reconcile_all` 无呼叫者**：sync 失败后无重试机制；建议常驻循环或 Argo 侧 selfHeal 补位。
3. **RBAC**：`policies/kyverno/portal-tenant-rbac.yaml` 与 `deploy/lab-override/rbac.yaml` 的 jobs 无 `delete`、replicasets 无 delete → 清 jobrun／旧 RS 需补权限（改后经 `platform-kyverno-policies` Application 自动下发）。
4. **既有卡死资源**：Application `c8818350…--nginx`（deletionTimestamp 19:41:59Z）＋pod `…--nginx-6f8876d754-sxgtn`（`foregroundDeletion` 卡 126m）；`t-ua9--wave`／`t-ua9--argowave` 孤儿 ns；已 soft-delete 的 `test--cc1-*` Application 仍在。均属破坏性清理，需用户确认后执行。
5. **job pod 归属**：job pod 只有 `hwyuan.uk/job-name` label → `GET /pods` 不列出、本端点拒绝删（安全行为）；如需清 jobrun 请走 Job 删除（需 RBAC `jobs:delete`）。
6. **backend 部署**：`hwyuan-portal` 非 git repo、无 backend build script；部署路径待用户指定。