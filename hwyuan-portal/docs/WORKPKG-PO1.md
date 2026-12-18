# WORKPKG-PO1：用戶刪 app → 強制清除整個 pod（不留 Terminating 殘留）

日期：2026-12-18 ｜ 需求來源：用戶原話「但是不是用戶按刪除的話就強制清除整個 pod???」

## 一、做了什麼

### 背景
- `DELETE /v1/apps/{id}` 原流程：soft-delete → release subdomain → audit → commit → `app_reconciler.sync_app(db, app, "delete")`（只 `client.delete(spec.name)` 删 ArgoCD Application）。
- ArgoCD Application 删除不保证 pod 即时清：实测实例 `c8818350d02170d02680--nginx-6f8876d754-sxgtn` 卡 `Terminating` 3 小时（`foregroundDeletion` finalizer 滞留；DB1 报告已记录 Application 60s timeout 主因）。
- DB1 已加 `KubectlAppOps.delete_pod`（单 pod、`--wait=false`）；本包补「删 app 时整批强清」。

### 交付
1. **`build_force_delete_app_pods_command(pod_names, namespace, kubectl_bin)`**（`k8s_app_ops.py`，纯函数）：组 `kubectl delete pod <names…> -n <ns> --force --grace-period=0 --wait=false`。`--force`＋`--grace-period=0` 直接自 API 移除 pod 物件（不等 kubelet 确认），可清掉卡 Terminating 的残留；`--wait=false` 秒级返回。
2. **`force_delete_app_pods(app, namespace)`** 三个实作（Protocol／`MockAppOps`／`KubectlAppOps`）：
   - Kubectl：先 `kubectl get pods -o json`，经既有 `filter_app_pods` 三段匹配（`hwyuan.uk/app-id` label → name → instance label）筛出属于此 app 的 pod（别个 app 的 pod 天然不被清），一条指令全部强删；无 pod 时不发 delete。回传 `{"deleted": [pod 名…], "namespace": …, "mock": False}`；kubectl 失败掷 `AppOpsError`。
   - Mock：记录呼叫、回空清单（骨架行为，不动集群）。
3. **`routers/apps.py` `delete_app`**（`sync_app` 之后）：取 ops 方式与其他端点一致（`k8s_app_ops.get_app_ops()`）；呼叫 `ops.force_delete_app_pods(app, resolve_namespace(app))`，**best-effort** try/except——
   - 成功：写 `AuditLog(action="app.pods_force_cleaned")`，detail 含 `namespace`／`count`／`pods`（删了哪些）。
   - 失败：写 `AuditLog(action="app.pods_force_clean_failed")`，detail 含 error 原文（截 500 字）。
   - 两条路都不影响 204 回应（删除已 commit，清理失败只留 audit 记录）。mock backend 下也会呼叫（记录呼叫＋写 cleaned audit，count=0）。

### 语义说明
- 强删只针对 `filter_app_pods` 匹配到的 pod（该 app 专属），不会误伤同 namespace 其他租户/应用的资源。
- Deployment 管理的 pod 被强删后，若 Application 仍残留会被 ArgoCD 重建——但删 app 流程已先删 Application（sync_app delete），正常链下不会再重建；卡 Terminating 的正是 Application 删不掉的残留，本包补刀清掉。

## 二、改了哪些檔
| 档案 | 改动 |
|---|---|
| `backend/app/services/k8s_app_ops.py` | ＋`build_force_delete_app_pods_command()`；Protocol／`MockAppOps`／`KubectlAppOps` 各＋`force_delete_app_pods()` |
| `backend/app/routers/apps.py` | `delete_app`：sync_app 后＋best-effort 强清 pod＋`app.pods_force_cleaned`／`app.pods_force_clean_failed` audit |
| `backend/tests/test_workpkg_po1.py` | 新档，8 条测试 |
| `docs/WORKPKG-PO1.md` | 本文件 |

未改：`app_reconciler.py`、`argocd_kubectl.py`（60s timeout 主因仍属 DB1 报告「未解决」项）、RBAC（pod delete 权限 DB1 已具备）、前端。

## 三、是否通過驗證
- `tests/test_workpkg_po1.py` 8 条全过：
  - ops 层（fake runner）：argv 逐字断言（含 `--force`／`--grace-period=0`／`--wait=false`）、别个 app 的 pod 不被清、无 pod 不发 delete、kubectl 失败 → `AppOpsError`、mock 骨架。
  - router 层：mock 下 `delete_app` 会呼叫 `force_delete_app_pods` 并写 `app.pods_force_cleaned`（detail 含 pods 数/名）；清理失败仍 204＋写 `app.pods_force_clean_failed`；预设 MockAppOps 路径 count=0 也写 audit。
- 全量 pytest：**1079 passed, 0 failed**（`env -u PYTHONPATH .venv/bin/python -m pytest tests/ -q`；含本包＋8 与其他在途工作包新增测试）。
- 线上集群未动：需 backend 重新部署后生效（部署方式同 DB1：gitops image tag，本包未执行）。

## 四、未解决（记录）
1. ArgoCD Application 60s timeout（`argocd_kubectl.py`）仍是残留主因之一；本包在 pod 层补刀，Application 层修法另案。
2. 既有卡死资源（`c8818350…--nginx-…-sxgtn` 等）属破坏性清理，需用户确认后执行；本包逻辑部署后，新删的 app 即不会再留 Terminating pod。