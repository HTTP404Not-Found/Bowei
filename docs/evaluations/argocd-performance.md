# 評估：Argo CD 效能調校（任務 2.11）

> 版本：v0.1（2026-12-16）｜工作包 W｜依據：`plan/docs/tasks.md` 第 322–323 行 DoD（`[待實測]`）。
> 本檔為獨立評估文件，補充並取代 `docs/evaluations/phase2-remaining.md` §四 的摘要（該節保留不動，以本檔為準）。
> 狀態標記：【未實測】＝未在環境中驗證；【推定】＝建議值。未呼叫任何 aws CLI／kubectl。

## 1. 目的

驗證 Argo CD（1.1 bootstrap，單實例 application-controller＋repo-server）在 2,000 個 Application 規模下的同步延遲與資源消耗，必要時啟用 controller sharding，為正式帳號容量規劃提供數據。目標規模來自 plan 的租戶數假設【不確定：2,000 為 DoD 指定值】。

## 2. 對應 DoD 逐條

DoD 原文：「2,000 個測試 Application 壓測；必要時開 controller sharding」。

| DoD 項目 | 設計回應 |
|---|---|
| 2,000 個測試 Application 壓測 | 用 ApplicationSet matrix generator 或自寫 Python generator，產生 2,000 個指向本地 Gitea dummy repo 的 Application，分散到測試 namespace（如 `stress-ns-0`…`stress-ns-19`，每 ns 100 個【推定】）；量測：全量首次 sync wall clock、單 App 變更→sync 完成 P50/P95、controller/repo-server CPU/記憶體、etcd/API 壓力 |
| 必要時開 controller sharding | 調校順序：① `--status-processors`／`--operation-processors`（controller 參數【推定：名稱依 Argo CD 官方文件】）＋repo-server replicas；② 開 sharding：`ARGOCD_CONTROLLER_SHARDING=true`＋Application 打 `sharding-key` label，跑 2 個 controller 副本【推定：起起步 shard=2】；③ 瓶頸在 Git 拉取→repo-server 副本＋timeout 調整；瓶頸在 etcd→減少 per-app resource 數 |
| 判定門檻【推定，需與 plan 負責人確認】 | 2,000 App 全量 sync ＜ 30 分鐘；穩態變更延遲 P95 ＜ 60 秒；controller 記憶體 ＜ 4 GiB |

## 3. 開源元件選型

| 元件 | 版本 | 來源 | 用途 |
|---|---|---|---|
| Argo CD | v2.x / v3.x（stable manifest 隨時間漂移；壓測需鎖定同版本，記錄 commit【不確定：當前版本號】） | https://github.com/argoproj/argo-cd / https://argoproj.github.io/argo-cd/ | 被測系統 |
| ApplicationSet controller | 與 Argo CD 同版 | https://argoproj.github.io/argo-cd/operator-manual/applicationset/ | 批量產生 2,000 App |
| 壓測 generator | 自寫 Python（kubernetes client） | — | 產生＋監控 2,000 App |
| Prometheus（既有 kube-prometheus-stack） | 既有 | — | 量測 controller/repo-server 資源指標 |

## 4. 部署方式

- **壓測環境**：Lab 4 節點叢集（1 控制＋3 工作）。已知風險：單控制節點（`docs/evaluations/three-control-nodes.md`）＋etcd 在 large 級機型上，2,000 App 的 list-watch 壓力可能先壓垮 etcd 而非 Argo CD【未實測】；若 Lab 承載不了，降级策略：① 減少 per-app resource（每 App 1 個 ConfigMap）；② 正式帳號複測。
- **Argo CD 安裝**：`lab/ARGOCD-BOOTSTRAP.md`＋`argocd-bootstrap.sh` 尚未執行（等叢集恢復）；壓測前需先完成安裝。
- **Git 來源**：本地 Gitea（`code.hwyuan.uk`【推定】）dummy repo，避免外部網路變量。
- **平台側落地**：調校後的 values/patch 寫 `hwyuan-gitops/platform/argocd/`（目前僅 placeholder）；本任務不改 repo 程式碼，僅文件＋manifests 設計。

## 5. 壓測步驟（細部）

1. 安裝 Argo CD（單實例、記錄版本與 values）。
2. 部署壓測用 namespace×20＋dummy repo×20（每 repo 一個含 2–3 資源的 chart【推定】）。
3. generator 建立 2,000 Application（分批，每批 200，記錄每批建立時間）。
4. 觸發全量 sync（`argocd app sync` 批次或 wait-all script），記錄 wall clock。
5. 穩態測試： randomly 修改 100 個 App 的 revision，記錄 sync 延遲分佈。
6. 收集 Prometheus 指標：controller/repo-server CPU、memory、GC、API 錯誤率。
7. 若未達門檻 → 調 processors → 重測 → 開 sharding → 重測；每輪記錄。
8. 產出「實測結果」節回填本檔＋`platform/argocd/` 調校 values。

## 6. 風險與限制

1. **叢集恢復阻塞**：Lab 叢集 API timeout（憑證撤銷事件），壓測完全無法開始【未實測】。
2. **Lab 規模不足**：etcd/API 可能先成為瓶頸，壓測結果外推到正式帳號有限【推定】。
3. **sharding 對 bootstrap 鏈的影響**：root-app／platform Application 在 sharding 開啟後的行為需驗證（分片是否漏管【未實測】）。
4. **AppSet 產生 2,000 App 的 API 壓力**：一次性大量 create 可能觸發 etcd 寫入瓶頸【未實測】。
5. **xlarge explicit deny**：控制節點僅 large 級，記憶體可能限制 controller 副本數【推定】。
6. **所有調校參數均【推定】**：processors 值、shard 數、timeout 需以實測回填，本檔數字不作為承諾。

## 7. 預期實作步驟（每步 ≤4h）

1. （4h）generator script 寫成＋dummy repo 準備＋kustomize 渲染驗證。
2. （4h）Argo CD 安裝（叢集恢復後）＋baseline 量測（無調校）。
3. （4h）2,000 App 建立＋全量 sync 壓測＋數據收集。
4. （4h）調 processors＋重測。
5. （4h）開 sharding＋重測＋比對。
6. （3h）報告回填＋`platform/argocd/` values 落地。

## 8. 驗收方式

1. 壓測報告存在：含 2,000 App 全量 sync 時間、P50/P95 延遲、資源指標圖。
2. 若啟用 sharding：2 個 controller 副本各自管轄的 Application 數均衡（label 分佈查詢）。
3. 判定門檻達成（或明確記錄「Lab 規模不足，需正式帳號複測」的結論）。
4. `platform/argocd/` 有調校後的 values/patch，kustomize 渲染通過。
5. 本檔「實測結果」節回填，所有【推定】數值被實測值取代或標註「Lab 不适用」。

## 9. 實測結果回填（WORKPKG-IG 評估＋WORKPKG-KX 500 App 壓測，2026-12-16；WORKPKG-MY 對照）

> 來源：`docs/WORKPKG-IG.md`（2.11 效能評估，含多處事實修正）、`docs/WORKPKG-KX.md`（500 App 壓測，dummy ApplicationSet list generator）。

1. **環境現況修正（IG）**：Argo CD v2.13.3 已安裝且 idle 健康（controller 2m CPU／24Mi）；評估時 0 個 Application（GitOps repo 源未接）——§2「2,000 App 全量 sync」之前提（repo 接線）為后续工作。
2. **500 App 壓測完成（KX）**：list generator 500 elements 建立 500 個 dummy Application（label `hwyuan.uk/stress=kx`），**apply→全部生成約 20–26 秒**；controller 全程無 OOM、無 error log、無重啟。
3. **controller 處理時間（KX，`argocd_app_reconcile` metrics）**：首輪 558 次 reconcile 平均 **1.39s**；穩態（含 180s resync 波）1,058 次平均 **0.93s**；**P50＜1s、P95＜4s**（le=4 累計 97.1%）。500 App 全量首次 refresh＋status 處理約 **2 分鐘內收斂**——遠低於 §4.1 之 2,000-App＜30min 門檻外推值。
4. **資源（KX）**：controller 記憶體 baseline 25Mi → 處理峰值 **844Mi**（cAdvisor working set）、RSS 470→554MB、goroutines ~1,125——**遠低於＜4GiB 門檻**；清理後 RSS 未立即回落（Go runtime 特性）。集群承載：壓測 worker CPU 瞬時 92%、控制面記憶體 65–69% 未惡化。
5. **§6 推定之修正（KX）**：「etcd／apiserver 先成為瓶頸」在 **500 App 規模下未成立**——瓶頸預留在 2,000 App 或更多 cluster／更大 tree 時。
6. **DoD 差距（任務 2.11 维持「部分」之理由）**：① DoD 指定 **2,000** 個測試 Application，本輪僅 500（KX 判定：「500 App 壓測」✅、2,000 在 Lab 可執行性提高但未跑）；② **metrics 長期抓取（ServiceMonitor）仍未接入**（IG §4.2-3 缺口）；③ 本壓測為「同一 repo/path × 500」的輕 git 負載模型（KX §五 KX-1），不等於 2,000 個獨立 repo 之真實負載；④ sharding 未觸發（500 App 規模無瓶頸，「必要時開 sharding」之條件未成立）。

## 10. 實測結果回填（WORKPKG-UA14 2,000 App 壓測，2026-12-16 20:30–20:45 UTC）

> 方法學與 KX 完全一致（同 repo `argocd-example-apps`／path `guestbook`、無 automated sync、單副本 controller），故可與 §9-3／§9-4 之 500 App 數據纵向比較；KX-1（輕 git 負載）限制同样適用。

1. **壓測設計**：ApplicationSet `argocd/ua14-stress-2000`（list generator 2000 elements：`ua14-stress-0000`…`ua14-stress-1999`；labels `hwyuan.uk/stress=ua14`）。baseline（20:30:44Z）：controller 891m CPU／1017Mi；節點 `ip-172-31-38-199` 98% CPU／4543Mi（58%）。
2. **生成速度**：apply（20:31:54Z）→ **2000/2000 App 全數生成於 ~110 秒**（t+60s=132、t+70s=512、t+90s=1353、t+110s=2000）。對照 KX 500 App ~20–26s：生成 throughput 随规模線性递减但未崩潰。
3. **資源峰值（§2 門檻「controller 記憶體＜4GiB」→ 達成✅）**：controller working set 峰值 **1312Mi**（t+60s，CPU 1014m）——遠低於 4GiB，也**遠低於 KX 由 500 App（844Mi）線性外推之 ~3.3GiB**（2000 個相同 path 之 App 物件較輕）。節點峰值 68% CPU／56% 記憶體，未惡化。全程無 OOM、無重啟（controller 既有 3 次歷史重啟發生於壓測前，屬環境噪音，與本輪無關）。
4. **Reconcile 效能（`argocd_app_reconcile` metrics，集群內 alpine probe pod 抓取）**：busy 窗口（t1→t2，~180s）**2065 次 reconcile、平均 0.381s**；分佈 **P50≤0.5s、P95≤1.0s、P99≤2.0s**（bucket 邊界）。穩態窗口（t2→t3）237 次、平均 0.274s；cumulative 15915 次。對照 KX 500 App 首輪平均 1.39s → **2000 App 規模下 reconcile 反而更快**（相同 path 之快取效應）。
5. **穩態（20:43:11Z，生成後 ~11 分鐘）**：controller 111m CPU／705Mi、goroutines 1166、RSS 799MB；2000 App 全部 `OutOfSync/Missing`（無 automated sync，如設計）。5 分鐘窗口 error log 43 行，樣本皆屬既有平台 App（`platform-metrics-server` 等），**未見壓測相關错误**。
6. **級聯刪除**：`kubectl delete applicationset ua14-stress-2000` → t+15s 剩 509、t+30s 剩 179、**t+45s 歸零**（2000 App 級聯清理 <45s）；集群回到 31 個平台 App，controller 788Mi。
7. **門檻對照（§2）**：① controller 記憶體 1312Mi＜4GiB ✅；② 穩態變更延遲 P95≤1.0s＜60s ✅（以 reconcile 延遲為代理指標）；③ **2,000 App 全量 sync＜30min → 未測**：刻意不设 automated sync（避免 2000 個 guestbook Deployment 灌爆 5 節點 Lab 集群，與 KX 相同之有意偏離）；以生成＋reconcile throughput 替代驗證控制面承載。
8. **sharding**：未觸發——記憶體與 CPU 皆無瓶頸，「必要時開 sharding」之條件未成立（與 KX 判定一致，且 2000 App 實測強化此結論）。
9. **ServiceMonitor（§9-6② 缺口）**：仍未接入；本輪 metrics 以集群內 probe pod `wget` 抓取（`kubectl port-forward` 在本環境失敗 exit -1）。
10. **清理確認**：ApplicationSet、2000 App、probe pod 全數删除；`efs-cb-test` 無殘留；無 `ua14` 相关 runtimeclass；PV/PVC 狀態正常。
11. **判定**：DoD「2,000 個測試 Application 壓測」**已執行且控制面承載門檻達成**；殘留缺口＝全量 sync wall clock（刻意偏離）、ServiceMonitor 長期抓取、獨立 repo 負載模型（KX-1）。本工作包不改 STATUS-MATRIX.md，矩陣判定由 owner 依本節證據更新。
