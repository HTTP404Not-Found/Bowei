# WORKPKG-W3｜admin 後端殘缺：UA10-B1/B2/B4/B5（2026-12-17）

## 範圍

補齊 UA10 規格化的四個後端缺口，並在前端 admin 頁呈現。V3 已做 B3（node sync）
與 B6（tenants）；本包**只做 B1/B2/B4/B5**，未觸碰 V4 的 terminal/restart/run-job
區塊（admin.py 的 apps 相關路由零改動，無衝突）。

| 缺口 | 內容 | 端點／欄位 |
|---|---|---|
| B1 | NodeOut 無 requests 欄位 | Node/cpu_requested_millicores、memory_requested_mb（sync 聚合） |
| B2 | 無 per-node pods 清單 | `GET /v1/admin/nodes/{node_id}/pods` |
| B4 | 無 ASG list 端點 | `GET /v1/admin/autoscaling/groups` |
| B5 | 無控制節點狀態端點 | `GET /v1/admin/control-plane` |

所有新端點皆 `require_operator`（非營運者 403）、唯讀不寫 AuditLog。

## 後端變更

### B1｜node requests 聚合
- `app/models.py`：`Node` 新增 `cpu_requested_millicores`、`memory_requested_mb`
  （Integer、default 0）。
- `app/schemas.py`：`NodeOut` 新增同兩欄（optional、預設 0，向後相容舊 client）。
- `alembic/versions/b7d2e9f4a1c6_nodes_requests_w3.py`：`add_column` ×2，
  `server_default="0"`；链尾接 V3 的 `c9e1a3b5d7f4`，`alembic heads` 單一头、
  scratch DB `upgrade head` 實跑驗證通過。
- `app/services/node_sync.py`：既有 `kubectl get pods -A -o json` 迴圈順路聚合各
  pod `spec.containers` 的 `resources.requests`（**不新增 kubectl 呼叫**；init
  container 不計）。summary 新增 `requests_available` 旗標——pods 查詢失敗時保留
  舊值（graceful，與 `usage_available`／`pod_counts_available` 一致）。

### B2｜per-node pods 清單
- `app/schemas.py`：`NodePodOut`（name／namespace／phase／cpu_millicores／
  memory_mb／app_id／tenant_id）。
- `app/services/node_sync.py`：`list_node_pods(db, node_name)` —
  `kubectl get pods -A --field-selector=spec.nodeName=<name> -o json`，即時查集群、
  不落 DB；含 Succeeded／Failed（phase 如實，前端自決顯示）。租戶解析兩級：
  pod label `hwyuan.uk/app-id` → `apps.tenant_id`；再 namespace → `tenants`；
  都查不到回 null（不猜測）。
- `app/routers/admin.py`：`GET /v1/admin/nodes/{node_id}/pods`；節點不存在 404；
  集群失敗／JSON 解析失敗 502（如實回報 detail）。

### B4｜ASG list
- `app/routers/admin.py`：`GET /v1/admin/autoscaling/groups` → `list[AsgOut]`，
  按 `asg_name` 排序；production `autoscaling_groups` 表目前 0 筆＝誠實空清單。
  單組 `GET/PATCH /{asg_name}` 保留。

### B5｜控制節點狀態
- `app/services/control_plane.py`（**新檔**）：`get_control_plane_status()` —
  即時查集群、不落 DB。筛 `node-role.kubernetes.io/control-plane` 節點；
  `ready`＝conditions Ready=True；`api_ok`／`etcd_ok`＝kube-system static pod
  `kube-apiserver-<node>`／`etcd-<node>` 存在且 Running；`volume_gb`＝
  `kubectl get --raw .../proxy/stats/summary` 的 `node.fs.capacityBytes`；
  `last_s3_snapshot` 一律 null（K8s API 無此資訊，AWS 侧）；`platform_pods`＝
  kube-system 全部 pod。各步失敗记入 `errors`（graceful degradation）。
  - **偏離 UA10 提案**：未用 `etcdctl member list`——backend pod 無 etcd 憑證、
    exec 需额外 RBAC；改以 static pod 健康作代理，已在 docstring 明記。
- `app/schemas.py`：`ControlPlaneNodeOut`／`ControlPlaneOut`。
- `app/routers/admin.py`：`GET /v1/admin/control-plane`。

### 測試
`tests/test_workpkg_w3.py`（新檔）：B1 聚合／pods 失敗保留舊值／NodeOut 回新欄位；
B2 200／403／404／502／租戶著色兩級解析；B4 空清單＋排序＋403；B5 ready／
api_ok／etcd_ok／volume／stats 失敗 graceful／無 control-plane 節點回 []。
沿用既有 fake runner＋`get_principal` override 模式，離線不打真集群。

## 前端變更

- `frontend/lib/api.ts`：
  - `ApiNode` 新增 `cpu_requested_millicores?`／`memory_requested_mb?`（B1）。
  - 新增 `ApiNodePod`＋`fetchNodePods(nodeId)`（B2）；`fetchAsgs()`（B4）；
    `ApiControlPlane*` 型別＋`fetchControlPlane()`；`ApiNodeSyncSummary` 加
    `requests_available?`（B1）。
- `frontend/app/admin/page.tsx`（B5）：控制節點區由「靜態示意·無後端端點」佔位
  改為 `GET /v1/admin/control-plane` 即時資料——節點表（Ready／API／etcd／資料卷／
  S3 快照一律 —）、kube-system 平台元件統計（未 ready 清單、重啟合計）、errors
  如實顯示、重新整理按鈕；loading／error／empty／data 四態，無示意值。
- `frontend/app/admin/nodes/page.tsx`（B1／B2／B4）：
  - 節點卡「要求 CPU／記憶體」改顯示 NodeOut 真實 requests 加總（0＝「無 requests
    資料」，如實）。
  - 容器方塊可點擊→載入 `fetchNodePods` 明細表（Pod／Namespace／Phase／CPU／Mem／
    租戶；依 tenant_id 分色，null＝平台／系統 pod 不著色），再點收合。
  - ASG 表進頁即 `fetchAsgs()` 全清單自動載入（list 錯誤如實顯示）；逐名查詢＋
    PATCH 保留。
- `runSync` 訊息加 `requests_available=false` 提示（保留舊值）。

## 驗證

- `pytest tests/ -q` → **768 passed**（含 test_workpkg_w3.py 新檔）。
- `alembic heads` → 單一头 `b7d2e9f4a1c6`；scratch sqlite `upgrade head` 全鏈成功，
  `PRAGMA table_info(nodes)` 確認兩新欄存在。
- 前端 `tsc --noEmit` → 0 錯誤；`next build` → 成功。
- **真集群 smoke**（KUBECONFIG=lab/kubeconfig.yaml）：
  - `get_control_plane_status()`：`ip-172-31-8-178` Ready=True、api_ok=True、
    etcd_ok=True、volume 61.3 GiB；kube-system 47 pods；errors=[]。
  - `list_node_pods('ip-172-31-0-41')` → 37 pods（含 phase／requests；無 app-id
    label 者 app_id=null 如實）；控制節點 25 pods。
  - `sync_nodes()`：`{created:5, pod_counts_available:true, requests_available:true,
    errors:[]}`；五節點 requests 均有真實值（例：ip-172-31-0-41 cpu_req=1600m／
    mem_req=1804MB）。

## 未做／注意

- **未部署**：production pod 仍是 V3 镜像；需重建 backend image（含 alembic
  upgrade）＋ frontend build 後才生效。
- **未改**：STATUS-MATRIX.md、rbac.yaml（W3 所需 pods/nodes/metrics 權限已覆蓋）、
  main.py。
- 租戶 namespace 命名在 codebase 有兩種記錄（`t-<username>` vs `tenant-<id>`）；
  `list_node_pods` 兩級解析查不到即回 null，不猜測。
- production 集群内 ServiceAccount 對 `pods get -A -o json` 的實際綁定未實測
  （本機 kubeconfig 已驗證可跑）。
- B4 list 走 DB 表（production 0 筆＝空清單），未接 AWS 真 ASG 狀態（與既有
  單組 GET/PATCH 一致）。
