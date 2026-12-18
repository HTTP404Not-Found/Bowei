# WORKPKG-QA3 probe：後台「CPU 20% 2.8/14 vCPU」來源（唯讀定位）

## 數字來源鏈
- 前端 `frontend/app/admin/page.tsx` L185-194、L307-308：`totalCpu=Σ cpu_capacity_millicores`、`usedCpu=Σ cpu_used_millicores`，**對 `nodes` 全部列加總，無 status 過濾**。
- 資料來源：`GET /v1/admin/nodes`（backend `app/routers/admin.py` L87-91：`db.query(Node).order_by(Node.name).all()`，**回傳含 status=removed 在內的所有列**）。
- `node_sync.py`：capacity 用 k8s `status.capacity`（非 allocatable）；used 用 `metrics.k8s.io`（metrics-server 實際用量，非 requests）。集群看不到的節點只標 `status=removed`、**保留舊 capacity/usage 值**（L260 只更新 cluster 內节点）。

## 實測（backend pod /data/app.db，7 列）
| name | status | cap_m | used_m |
|---|---|---|---|
| 0-41 / 38-199 / 8-178 | active | 2000 | 454/364/706 |
| 10-44 / 5-33 / 6-23 | active | 2000 | 111/116/80 |
| **30-184** | **removed** | **2000** | **1200（stale，节点已不在集群）** |

- Σ capacity＝7×2000＝**14000m → 「14 vCPU」✓（含 stale 30-184）**；Σ memory＝54592MB→「53 GiB」✓。
- 集群實際（kubectl）：6 節點 capacity 共 12 vCPU、allocatable 1610m（8-178 僅 1600m）。14≠12，差額正是 removed 的 30-184。
- Σ used＝3031m≈3.0 vCPU（截圖 2.8，數值隨時間微變）；3031/14000≈21.6%≈「20%」✓。

## 結論
1. 「CPU 使用率 20%」是 **metrics-server 實際用量 ÷ capacity**，與 scheduler 的 requests% （KVM 86/84/75%）不同維度，兩者不矛盾。
2. 「14 vCPU／53 GiB」**含已 removed 的 stale 節點 30-184**（admin API 未過濾 status，前端未過濾）。剔除後應為 12 vCPU；used 亦含其 stale 1200m。
3. 修法方向（未執行）：`list_nodes` 或前端加 `status != 'removed'` 過濾；或 sync 時清掉 removed 節點 usage。

【不確定】截圖 2.8 與目前 DB 3.0 的差異（backend 13 分鐘前重啟、同步週期 60s）。