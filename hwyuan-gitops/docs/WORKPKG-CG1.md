# WORKPKG-CG1 — backend RBAC 補 nodes/proxy get（節點 stats summary 讀得到）

日期：2026-12-17（Asia/Taipei）
狀態：**完成並驗證通過**（GitHub main `ae57100`，ArgoCD platform-portal Synced）

---

## 1. 問題（使用者畫面）

> 部分資訊讀不到：stats summary ip-172-31-8-178: kubectl 結束碼 1：Error from
> server (Forbidden): nodes "ip-172-31-8-178" is forbidden: User
> "system:serviceaccount:hwyuan-portal:backend" cannot get resource
> "nodes/proxy" in API group "" at the cluster scope

前端 admin 節點頁（`frontend/app/admin/page.tsx` → `GET /v1/admin/control-plane`）
的控制節點卡片，`volume_gb`（磁碟容量）欄位顯示錯誤字串。

## 2. 調查

### 2.1 程式碼路徑（真值）

- `backend/app/services/control_plane.py` L131-137：逐控制節點執行
  `kubectl get --raw /api/v1/nodes/<name>/proxy/stats/summary`，取
  `node.fs.capacityBytes` → `volume_gb`（GB，1 位小數）。
- 失敗不丢例外（L94 註解已預見「stats summary 無 nodes/proxy RBAC」），
  如實記進 `errors[]` → 前端顯示「部分資訊讀不到」。
- 全後端 grep `nodes/proxy|stats/summary`：僅 control_plane.py 一處使用
  （admin.py L146 為文件字串；frontend lib/api.ts 為型別註解）。無其他
  服務依賴 nodes/proxy。

### 2.2 RBAC 現狀與 BZ5 關係（精確修正任务描述）

- BZ5（`ef1593f`）收窄 ClusterRole `hwyuan-portal-backend` 為：namespaces
  get/list/create/patch、nodes get/list/watch、metrics.k8s.io nodes get/list、
  pods get/list/watch。**未含 nodes/proxy**。
- 但 `git show ef1593f^:platform/portal/rbac.yaml | grep proxy` → **無匹配**：
  收窄前的 ClusterRole 亦無 nodes/proxy。即此讀路徑**自建樹以來從未被授**
  （該端點一直 Forbidden，非 BZ5 拿掉）；BZ5 收窄後前端才實際暴露此缺口
  （errors 如實呈現）。任务描述「BZ5 拿掉 nodes/proxy」與 git 歷史不符，
  以 git 真值為準。
- 取代方案評估：metrics.k8s.io（BZ5 已有 nodes get/list）只提供 CPU／
  記憶體用量，**無 fs.capacityBytes**——無法取代 stats summary 的磁碟
  容量欄位。故 nodes/proxy get 為必要最小權限。

### 2.3 重現（修復前）

backend pod（`backend-868f6c8cf4-z82p6`）內：

```
$ kubectl get --raw /api/v1/nodes/ip-172-31-8-178/proxy/stats/summary
Error from server (Forbidden): nodes "ip-172-31-8-178" is forbidden:
User "system:serviceaccount:hwyuan-portal:backend" cannot get resource
"nodes/proxy" in API group "" at the cluster scope
```

`kubectl auth can-i --list --as=system:serviceaccount:hwyuan-portal:backend`
确认無 nodes/proxy（注意：`kubectl auth can-i get nodes/proxy` 對 subresource
的輸出不可靠，以 `--list` 與實際請求為準）。

## 3. 修正（最小授權）

`platform/portal/rbac.yaml`（commit `ae57100`）：ClusterRole
`hwyuan-portal-backend` 僅新增一條規則：

```yaml
- apiGroups: [""]
  resources: ["nodes/proxy"]
  verbs: ["get"]
```

- **僅 get**：唯讀 kubelet proxy；無 write、無其他 subresource。
- 不动 `hwyuan-portal-nodeops`（BZ5 拆出的節點操作 CR，仍刻意不绑
  backend SA）、不动租戶 ns Role、不动 Kyverno GeneratingPolicy——
  BZ5 收窄設計全部保留。
- 残余風險（如實记录）：nodes/proxy get 可讀該節點 kubelet 的唯讀代理
  端點（/stats/summary、/metrics/cadvisor、/pods、/spec 等），屬節點
  遥測／拓扑資訊，不含 secret 與任何寫入操作；exec 仍须经 pods/exec
  subresource（租戶 ns Role 已收窄）。後端只讀 stats/summary 一端點。

## 4. 驗證（修復後）

| 項 | 結果 |
|---|---|
| ArgoCD platform-portal | Synced @ `ae57100e1488e7e5e184a63345e2086e320f9164` |
| live ClusterRole rules | `[""]｜["nodes/proxy"]｜["get"]` 已存在 |
| `auth can-i --list --as=backend` | `nodes/proxy [get]` |
| backend pod 內 `kubectl get --raw /api/v1/nodes/ip-172-31-8-178/proxy/stats/summary` | **200**，回完整 stats JSON（nodeName=ip-172-31-8-178） |
| backend pod 內真呼叫 `get_control_plane_status()`（同一 SA token、同一 kubectl 路徑） | `errors: []`；ip-172-31-8-178 ready=True、**volume_gb=61.3**、api_ok=True、etcd_ok=True；platform_pods=48 |
| pytest `tests/test_workpkg_w3.py`（control-plane 端點） | 17 passed |
| pytest 全套（backend） | **893 passed**（43.5s） |
| 前端節點頁 | API 資料契約已通（上表）；UI 完整登入驗證無法在 lab 執行——`lab/admin-token.txt` 已過期（17:35），X-Test-Sub 被 APP_ENV=production 封鎖（同 WORKPKG-UC 限制）。頁面仅渲染此 API 資料，無其他来源 |

## 5. 回滚方式

`git revert ae57100` → push main → Argo selfHeal 自动移除該規則；
stats summary 恢復 Forbidden（前端如實顯示錯誤，不影響其他功能）。

## 6. 残留事項

- 無（本工作包僅一條 RBAC 規則＋本文件）。
- 提示：`lab/admin-token.txt` 過期後，任何需 operator token 的 live 驗證
  都受限；建議 owner 刷新 token 或提供可重新簽發的方式。