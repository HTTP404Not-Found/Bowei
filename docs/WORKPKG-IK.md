# WORKPKG-IK — 3.5 混沌測試：控制節點安全演練（cordon 10 分鐘 → 觀察 → uncordon）

> 日期：2026-12-16（UTC；本地 CST 16:48–16:58）｜執行者：subagent（工作包 IK）
> 範圍：只新增 `docs/WORKPKG-IK.md`（本檔）。未修改任何其他檔案；未刪除或搬移任何檔案；未寫入任何金鑰。
> 依據：`docs/phase3/chaos-tests.md` §3.5、`hwyuan-operators/tests/chaos-control-node.sh`、`docs/WORKPKG-AY.md`（前一輪 SSM 重啟法）。
> 環境：`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`；RKE2 5 節點（control `i-089739bd5c907ece9`／`ip-172-31-8-178`＋worker×4，含新节点 `ip-172-31-6-23`），`v1.37.3+rke2r1`，us-west-2。

## 結論

1. **安全演練完成，全程零失敗**：cordon 控制節點 10 分 07 秒（08:48:04Z→08:58:10Z），其間 17 個取樣（~36 秒／次）全部通過——控制節點維持 Ready、`/readyz` 全程 ok、4 個租戶 NodePort（30080／30081／30082／30090）经 5 個節點公網 IP 共 20 條探測路徑全程 200、控制節點上 17 個 pod 零驱逐。uncordon 後所有檢查恢復正常，API 寫入測試通過。
2. **遵守限制**：未停止或重啟任何執行個體、未使 API server 不可用；cordon 僅標記 `unschedulable`，本身可隨時無损復原，符合「只做安全演練」要求。
3. **方法定位**：本輪以 cordon 作為「控制節點隔離」的**非破壞性代理演練**，驗證的是「控制節點自排程隔離後，租戶服務與控制面健康度不受影響」。3.5 DoD 的強度判準（真實停機下的 API 中斷時間、RTO、計費／事件補齊、Argo CD 對齊）**仍無法在本限制下驗證**（與 WORKPKG-AY 結論一致：需停 EC2，任務禁止）→ 3.5 維持「部分」，本輪為補強證據而非完成。
4. **附带發現（印證 BL-057）**：既有文件與腳本引用的租戶 URL（`44.247.27.229:30080` 等）全數失效（curl 000）；`kubectl get nodes` 顯示的 control EXTERNAL-IP 仍是舊值 `44.247.27.229`，AWS 實值為 `16.147.49.51`——與 `docs/WORKPKG-GG.md` §2／BL-057 記載一致。本包受範圍限制未更新那些檔案，僅記錄。

## 一、演練設計與限制遵守

| 項目 | 內容 |
|---|---|
| 選擇理由 | 任務允許「cordon 10 分鐘→觀察→uncordon」或「模擬 6443 不通後復原」；cordon 完全非破壞性、可逆，且不動 API server |
| 对象 | `ip-172-31-8-178`（唯一控制節點，role=control-plane,etcd） |
| 觀察項 | 節點 Ready 狀態、`kubectl get --raw=/readyz`、租戶 NodePort 可達性（控制節點 4 port＋各 worker 30080）、控制節點上 pod 數（驱逐偵測） |
| 禁止項遵守 | 未 `stop-instances`／未 reboot、未 restart rke2-server、未中斷 6443；全程只用 `kubectl cordon/uncordon`＋唯讀查詢＋租戶 URL curl＋測試 namespace 建立／刪除 |
| 探測位址 | 以 `aws ec2 describe-instances --profile hwyuan` 實查之公網 IP：control `16.147.49.51`；worker `44.243.159.68`／`184.35.219.188`／`34.212.27.127`／`54.184.57.55`（不採信 kubectl 顯示的舊 EXTERNAL-IP） |

## 二、執行時序與證據（UTC）

### 基線（08:46–08:48Z）

- 5 節點全 Ready；`/readyz`＝ok；全叢集 120 pods；控制節點上 17 pods（含 kube-apiserver／etcd static pod、CSI node、canal、coredns、monitoring 等）。
- 探測 20/20 OK（5 IP × 4 NodePort 全 200）。
- 控制節點既有 taint：`node-role.kubernetes.io/control-plane:NoSchedule`（一般 workload 本来就不排其上）。

### Cordon（08:48:04Z）

```
node/ip-172-31-8-178 cordoned
kubectl get node ip-172-31-8-178 -o jsonpath='{.spec.unschedulable}' → true
```

### 觀察窗口（08:48:04Z–08:58:04Z，17 取樣）

每个取樣（實際週期 ~36 秒＝30 秒 sleep＋探測开销）檢查四項，**17/17 全 OK、0 失敗**：

| 取樣 | 時間 | node Ready | readyz | control 4 port | worker 30080×4 | 控制節點 pods |
|---|---|---|---|---|---|---|
| #1 | 08:48:04Z | True | ok | 4/4 | 4/4 | 17 |
| #5 | 08:50:27Z | True | ok | 4/4 | 4/4 | 17 |
| #10 | 08:53:25Z | True | ok | 4/4 | 4/4 | 17 |
| #17 | 08:57:35Z | True | ok | 4/4 | 4/4 | 17 |

（完整 17 列見演練日誌 `cordon-drill.log`，存於 agent scratch，非倉庫檔案；每列格式 `sample#N OK: node_ready=True readyz=ok control=4/4 worker=4/4 pods_on_node=17`。）

### Uncordon（08:58:10Z）與復原驗證

```
node/ip-172-31-8-178 uncordoned
```

- 5 節點全 Ready、`/readyz`＝ok、探測 20/20 OK。
- 控制節點上 pod 數 17（與基線相同，**零驱逐、零重建**）；全叢集 121 pods（基線 120，+1 非本演練所留——本演練測試 ns 其後才建立；差异屬其他子代理活動，僅記錄）。
- API 寫入測試：`kubectl create ns ik-cordon-drill-test` OK→`kubectl delete ns` OK（已清理）。

### 演練總覽

| 項目 | 值 |
|---|---|
| cordon 起始 | 2026-12-16T08:48:03Z |
| uncordon 完成 | 2026-12-16T08:58:10Z（窗口 10 分 07 秒） |
| 取樣數／失敗數 | 17／0 |
| 租戶服務中斷 | 0 秒（20 條路徑 ×17 取樣全 200） |
| API 中斷 | 0 秒（readyz 全程 ok；cordon 不影响 API） |

## 三、觀察與解讀

1. **cordon 對本 Lab 的實質影響極小**：控制節點本就有 `control-plane:NoSchedule` taint，一般 pod 不會排其上；cordon 额外標記 `unschedulable` 後，DaemonSet（canal、CSI node、node-exporter）與 static pod（apiserver／etcd／scheduler／CM）依設計**不受 cordon 影響、不被驱逐**——這正是「租戶服務持續可用」的机制核心，本輪實測印證：17 pods 全程 Running。
2. **NodePort 由所有節點 kube-proxy 提供**：cordon 控制節點後，经 worker 公網 IP 的 NodePort 探測全 200，證明租戶流量路徑不依賴控制節點的排程狀態。
3. **與 WORKPKG-AY 輪次的互補**：AY 驗證「rke2-server 重啟＋租戶服務連續性」（但發現重啟不終止控制面容器）；本輪 IK 驗證「控制節點排程隔離＋租戶服務連續性」。兩輪合計覆蓋了不中斷 API 前提下可安全演練的全部面向。
4. **3.5 DoD 判準對照**：
   - #1 租戶服務持續可用（停機期間）→ 以 cordon 代理演練**通過**（弱化了「停機」強度）。
   - #2 RTO ≤30 分鐘 → **未驗證**（無真實停機；cordon 無恢復時間可言）。
   - #3 計費／事件無缺口、#4 Argo CD 對齊 → **未驗證**（需真實中斷窗口＋計費 DB／Argo 狀態比對）。
   - 入口網站維護頁 → Lab 未部署，維持「未驗證」（與 chaos-tests.md 既有記載一致）。

## 四、附带發現：節點位址失效（BL-057 印证）

- `docs/phase3/chaos-tests.md` 與 `chaos-control-node.sh` 内的租戶 URL（`44.247.27.229:30080`、`184.35.35.55:30081`、`34.221.146.47:30090`）实测全 FAIL（curl 000）——執行個體重新啟動後公網 IP 已變且非 EIP。
- `kubectl get nodes` 的 control EXTERNAL-IP 仍顯示舊值 `44.247.27.229`；AWS 實值 `16.147.49.51`（kubeconfig server 同）。與 `docs/WORKPKG-GG.md` BL-057 記載完全一致。
- 本輪演練已改用 `aws ec2 describe-instances` 實查位址。**未更新既有文件／腳本**（範圍限制：只寫本檔）；建議文件治理包依 GG §2 統一註記處理。

## 五、產出與修改檔案

| 檔案 | 动作 |
|---|---|
| `docs/WORKPKG-IK.md` | 本檔（新增） |
| 演練腳本＋日誌（`cordon-drill.sh`、`cordon-drill.log`） | 存 agent scratch（`~/.hermes/profiles/mian/cache/scratch/`），非倉庫檔案；未刪除或搬移任何既有檔案 |

未改：`docs/phase3/chaos-tests.md`、`STATUS-MATRIX.md`、`hwyuan-operators/tests/chaos-control-node.sh`（範圍限制）。

## 六、未解決事項

1. 3.5 判準 #2–#4（真實停機 RTO、計費／事件補齊、Argo CD 對齊）需 EC2 停機演練，任務限制「不得真停」→ 維持未驗證；需營運者＋使用者雙重確認後執行（路徑見 `chaos-control-node.sh` DRY_RUN=0 與 `docs/runbooks/etcd-restore.md`）。
2. 入口網站維護頁（DoD）需 1.5/1.6 部署後才能測；Lab 無 → 未驗證。
3. `chaos-tests.md` §3.5 實測記錄與 `chaos-control-node.sh` 内建 IP 已失效，本包未更新（範圍外）；回填本輪 cordon 演練記錄亦超出「只寫 WORKPKG-IK.md」範圍，留待主 agent 裁決。
4. 全叢集 pod 數基線 120→演練後 121：差異非本演練所為（其他子代理活動），僅記錄、未追查。
