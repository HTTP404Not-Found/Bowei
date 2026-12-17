# 工作包 JI：3.6 AZ 故障混沌演練（監測模式）— cordon 一台 node 觀察後恢復

> 執行日期：2026-12-16｜執行者：subagent（工作包 JI）
> 範圍：僅本檔＋唯叢集操作（cordon/uncordon）。**未改** `docs/phase3/chaos-tests.md`、`phase3-chaos-az.sh`、其他檔案。
> 安全限制遵守：**只做了 cordon/uncordon**；未停止任何 EC2 執行個體、未重啟任何節點、未 drain。

---

## 1. 目標與方法

任務 3.6（AZ 故障混沌）在 Lab 的可行近似：以 `kubectl cordon` 模擬「某 AZ 的節點不可排程／不可用」（監測模式），觀察服務是否仍可用，再 `uncordon` 恢復。

**目標節點選擇**：`ip-172-31-30-184`（hwyuan-worker-2，us-west-2b）——Lab 中 **us-west-2b 唯一節點**，cordon 它即在排程層面等同「AZ b 故障」，且與 `phase3-chaos-az.sh` 的 `TARGET_AZ=us-west-2b` 預設一致。

**選此節點的風險評估**：該節點承載 28 個 Running pod（含 argocd-server、external-secrets、kyverno、hwyuan-portal backend/frontend、loki-0、opencost 等）。cordon **不驅逐**既有 pod（僅加 `node.kubernetes.io/unschedulable:NoSchedule` taint、禁止新排程），因此對其他子代理正在運行的 workload 無中斷風險；觀察窗口壓短至 ~5 分鐘以減少對集群其他測試（descheduler 每 2 分鐘一輪）的干擾。

## 2. 執行時序（UTC，2026-12-16）

| 時間 | 動作 | 結果 |
|---|---|---|
| 09:19:23 | T0 基線記錄：4 個 NodePort（30080/30081/30090/30082）經控制節點公網 IP `16.147.49.51` 全 200；worker-2 上 28 個 Running pod；全集群 127 pods、5 節點 Ready | ✅ |
| 09:19:47–48 | **T1 `kubectl cordon ip-172-31-30-184`**；確認 `spec.unschedulable=true`、taint `node.kubernetes.io/unschedulable:NoSchedule` 已加上（timeAdded 09:19:48Z） | ✅ |
| 09:19:5x | API 寫入測試：建立 `ji-sched-test` pod → **被排到 `ip-172-31-6-23`（避開 cordoned 節點）**，Running；測試後已刪除 | ✅ |
| 09:20:31–09:24:27 | 監測迴圈：8 個取樣（~30 秒間隔），每輪測 4 個 NodePort（公網）＋Ready 節點數＋cordoned 節點上 Running pod 數 | 見 §3 |
| 09:24:3x | 確認監測期間**無新 pod 排入** worker-2（creationTimestamp > 09:19:48Z 者為 0）；descheduler 期間跑了 3 輪（09:20/09:22/09:24）均 Complete，**無 Evicted 事件** | ✅ |
| 09:24:50 | **T2 `kubectl uncordon ip-172-31-30-184`**；`unschedulable` 恢复 `<none>`、taint 清空 | ✅ |
| 09:25:05 | T3 恢復驗證：5 節點全 Ready；4 個 NodePort 全 200；worker-2 上 28 pod 仍 Running；demo（nginx 3/3、whoami 2/2）與 hwyuan-portal（backend/frontend 1/1）deploy 狀態正常 | ✅ |

**故障模擬時長（cordon→uncordon）：約 5 分鐘（09:19:48Z → 09:24:50Z）。**

## 3. 監測數據（cordon 期間，09:20:31–09:24:27）

| 取樣（UTC） | 30080 | 30081 | 30090 | 30082 | Ready 節點 | worker-2 上 Running pods |
|---|---|---|---|---|---|---|
| 09:20:31 | 200 | 200 | 200 | 200 | 5 | 28 |
| 09:21:05 | 200 | 200 | 200 | 200 | 5 | 28 |
| 09:21:39 | 200 | 200 | 200 | 200 | 5 | 28 |
| 09:22:13 | 200 | 200 | 200 | 200 | 5 | 28 |
| 09:22:46 | 200 | 200 | 200 | 200 | 5 | 28 |
| 09:23:20 | 200 | 200 | 200 | 200 | 5 | 28 |
| 09:23:53 | 200 | 200 | 200 | 200 | 5 | 28 |
| 09:24:27 | 200 | 200 | 200 | 200 | 5 | 28 |

**32/32 取樣全 200、零失敗**；cordoned 節點上 pod 全程 0 驅逐、0 重啟。

## 4. 判準對照（`docs/phase3/chaos-tests.md` §3.6）

| 判準 | 本輪結果 |
|---|---|
| #1 入口網站（經 NLB）HTTP 200 | 🟡 部分驗證：Lab 無 NLB（NodePort 直連）；portal frontend 30090 全程 200。NLB 健康檢查剔除故障 AZ 仍**無法測**（與既有「不做」理由 #4 一致） |
| #2 副本 ≥ 2 無狀態服務 200 | 🟡 部分驗證：cordon 模式下既有副本不被驅逐、服務不中斷（必然結果，驗證價值有限）。**真 AZ 故障**下 whoami（2 副本：2a＋2c）可跨 AZ 承接；nginx（3 副本：2a/2b/2c 各一）亦可。但 hwyuan-portal backend/frontend 為**單副本且都在 worker-2（2b）**→ 真 AZ b 故障會中斷，印證 chaos-tests.md「拓撲感知缺失／副本未分散」的限制 |
| #3 控制節點重建（S3 快照） | **不做**（任務限制：不得真停機；控制面在 2c，非本輪目標 AZ） |
| #4 RTO 記錄 | 本輪為 cordon 監測模式，**服務零中斷 → 应用層 RTO ≈ 0 秒（8 取樣內）**；此值反映「排程隔離」而非「節點真死」，不等於正式環境 EBS 應用 RTO，**不回填** chaos-tests.md 的 RTO 表 |

## 5. 關鍵發現

1. **zone label 已存在**（與 `chaos-tests.md` §3.6「已知限制 #3：4 節點 zone label 全空」記載不符——該記載已過期）：實測 `topology.kubernetes.io/zone` 全有值：worker-1=us-west-2a、worker-2=us-west-2b、worker-3/worker-kvm/control=us-west-2c。Lab 實際為 **3 AZ 分佈**（2a/2b 各 1 節點、2c 3 節點），非單一 AZ。
2. **cordon 的驗證價值邊界**：cordon 只擋「新排程」，不觸發既有 pod 驅逐 → 服務可用性是「設計上必然」；本輪真正验证到的是：(a) 排程隔離生效（新 pod 避開 cordoned 節點）、(b) 監測期間無意外驅逐（descheduler 3 輪跑過、無 Evicted）、(c) 恢復路徑干净（uncordon 後 taint 清空、節點立即回到可排程）。
3. **公網 IP 已變**：`chaos-tests.md`／`phase3-chaos-az.sh` 引用的 `44.247.27.229`、`184.35.35.55` 已失效；控制節點现公網 IP 為 **`16.147.49.51`**（EIP 列表無 44.247.27.229）。腳本與文件中的基線 URL 需更新（本包範圍外，未改）。
4. **正式環境演練前置**（更新 chaos-tests.md §3.6「若未來要在正式環境演練」清單）：zone label 已補（發現 #1），尚缺：副本跨 AZ 分散（topologySpreadConstraints／podAntiAffinity，尤其 hwyuan-portal 單副本）、NLB 前置、`TARGET_AZ` 參數需改為實際多 AZ 對稱拓撲。

## 6. 修改檔案清單

| 檔案 | 動作 |
|---|---|
| `docs/WORKPKG-JI.md` | 本檔（新增） |

其餘皆未改。叢集操作僅 `cordon`／`uncordon` `ip-172-31-30-184` 各一次＋建立並刪除測試 pod `ji-sched-test`（已清理）。

## 7. 未解決事項（留待主 agent／後續）

1. **真 AZ 故障演練**（停 AZ b/c 全部節點）未做：任務限制不得真停 EC2；且 hwyuan-portal 單副本在 2b、控制面在 2c，真打掉會中斷其他子代理依賴的元件（argocd-server、external-secrets、kyverno 都在 worker-2）。需先做副本分散＋NLB，再於正式多 AZ 環境執行 `phase3-chaos-az.sh`。
2. **EBS 應用 RTO／控制節點 RTO 實測值**：仍為「不做」（與 chaos-tests.md 既有評估一致）；本輪 0 中斷數據不足以回填 RTO 表。
3. `phase3-chaos-az.sh` 與 `chaos-tests.md` 中的舊公網 IP（44.247.27.229／184.35.35.55）與「zone label 全空」記載已過期，建議主 agent 更新（超出本包寫入範圍）。
4. descheduler（每 2 分鐘、LowNodeUtilization）在 Lab 長期運行，可能與其他子代理的節點級測試交互；本輪未发现衝突，但正式混沌演練前應考慮暫停或保護關鍵 namespace。
