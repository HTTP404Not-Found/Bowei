# 評估：Spot 共享池（任務 2.9）

> 版本：v0.1（2026-12-16）｜工作包 W｜依據：`plan/docs/tasks.md` 第 318–319 行 DoD。
> 本任務先前完全無文件（`docs/WORKPKG-R.md`、`docs/phase2-coverage.md` 均確認），本檔為首份設計評估。
> 狀態標記：【未實測】＝未在環境中驗證；【推定】＝建議值。未呼叫任何 aws CLI／kubectl。

## 1. 目的

在共享工作節點池引入 EC2 Spot 容量，降低平台運算成本（Spot 約比 On-Demand 便宜 50–90%【推定：依 AWS Spot 定價文件】），同時確保中斷時租戶 Pod 能自動遷移、不遺失狀態。DoD 要求「priority expander 優先 Spot；中斷時 Pod 遷移成功」。

## 2. 對應 DoD 逐條

DoD 原文：「priority expander 優先 Spot；中斷時 Pod 遷移成功」。

| DoD 項目 | 設計回應 |
|---|---|
| priority expander 優先 Spot | 既有 `hwyuan-gitops/platform/cluster-autoscaler/manifests.yaml` 使用 `--expander=least-waste`；改（或加）`--expander=priority`，以 priority expander 設定 Spot 節點池權重高於 On-Demand 池。priority expander 是 cluster-autoscaler 內建 expander（`--expander-priority-expander-config` ConfigMap）【推定：依 cluster-autoscaler 官方文件 expander 章節】 |
| 中斷時 Pod 遷移成功 | 三層防護：① Pod Disruption Budget（PDB）限制同時中斷數；② `cluster-autoscaler` 的 Spot 中斷偵測（通過 AWS SQS／EventBridge Spot Interruption Notice【不確定：確切整合方式需以官方 Spot 中斷文件為準】）；③ 租戶工作負載本身設計為無狀態或 PVC 持久化，中斷後由 kube-scheduler 重排到存活節點 |

## 3. 開源元件選型

| 元件 | 版本 | 來源 | 用途 |
|---|---|---|---|
| cluster-autoscaler | 與 K8s 版本對應（RKE2 v1.30+ → autoscaler 1.30.x【推定】） | https://github.com/kubernetes/autoscaler/tree/master/cluster-autoscaler | 節點伸縮；priority expander 為其內建 |
| Karpenter（替代方案） | v0.3x+（實作時取 stable） | https://karpenter.sh / https://github.com/aws/karpenter-provider-aws | 若 cluster-autoscaler 的 Spot 中斷處理不足，可評估 Karpenter 的 Spot-to-Spot consolidation 與中斷處理【未實測】 |
| aws-node-termination-handler | v1.x | https://github.com/aws/aws-node-termination-handler | 接收 Spot Interruption Notice（SQS），提前 cordon/drain 節點，是「中斷時 Pod 遷移成功」的實作主力 |
| descheduler | v0.3x+ | https://github.com/kubernetes-sigs/descheduler | 既有 `platform/descheduler/`；Spot 中斷後重平衡可重用 |

**選型結論**：主力＝cluster-autoscaler（priority expander）＋aws-node-termination-handler（中斷處理）；Karpenter 列為備選評估（其 NodePool spot 策略更彈性，但引入新元件與 Lab 可行性問題【未實測】）。

## 4. 混合池策略（mixed instance policy）

- **池劃分**：`shared-onf-demand`（既有，On-Demand）＋`shared-spot`（新）。On-Demand 池保底關鍵／有狀態工作負載；Spot 池承載可重試的批次與開發應用。
- **taint**：Spot 節點打 `hwyuan.io/spot=true:NoSchedule`【推定：命名沿用既有 `hwyuan.io/` 前綴】；僅 toleration 了 spot 的租戶工作負載（方案 tier 或 TrustLevel ≥ standard【推定】）可排入。
- **instance 選擇**：優先選擇多機型、多 AZ 的 Spot 容量池（如 m6i.large、m5.large、t3.large 混合【推定】），避免單一機型 Spot 容量不足導致擴不出節點；避開 xlarge 以上（Learner Lab explicit deny）。
- **擴縮策略**：cluster-autoscaler scale-down 延遲拉長（Spot 中斷頻繁，避免抖動【推定】）；priority expander 讓新 Pod 優先落 Spot 池。
- **與 node-broker 交互**（`docs/evaluations/load-aware-scheduling.md` 第 46 行提及）：node-broker 建立的專屬節點預設走 On-Demand；Spot 僅用於共享池。專屬節點（租戶包月）不進 Spot，避免租戶專屬節點被中斷【推定：服務條款需載明】。

## 5. 中斷處理流程

1. AWS 發出 Spot Interruption Notice（2 分鐘預警【推定：依 AWS 文件，實際時窗依 notice 類型】）→ EventBridge／SQS。
2. aws-node-termination-handler（DaemonSet，限 Spot 池）收到 notice → cordon 節點＋drain Pod（尊重 PDB 與 `terminationGracePeriodSeconds`）。
3. cluster-autoscaler 偵測 cordon/drain → 在存活池（On-Demand 或其他 Spot 機型）補節點。
4. kube-scheduler 把被驱逐的 Pod 重排；有 PVC 的 Pod 依賴 EBS CSI 的 volume 重新 attach（跨 AZ 時需注意 volume 綁定 AZ【未實測】）。
5. 租戶視角：無狀態 Pod 自動恢復；有狀態（PVC）Pod 若 volume 在原 AZ 而新節點在他 AZ，可能 temporarily unavailable【未實測】——此為已知限制，寫入文件。

## 6. 部署方式（K8s manifests）

- `hwyuan-gitops/platform/cluster-autoscaler/`：
  - 改 `manifests.yaml`：`--expander=priority`＋priority ConfigMap（spot 池權重 100、ondemand 池權重 10）【推定：權重值】。
  - 既有 `least-waste` expander 註記為備選（文件記錄取捨原因）。
- 新增 `hwyuan-gitops/platform/aws-node-termination-handler/`：DaemonSet manifests（nodeSelector 限 Spot taint）＋SQS 隊列 IAM 設定（正式帳號；Lab 不能建 IAM role → 阻塞）。
- 租戶侧：方案模板（2.22）加「spot 容許」旗標；generic-app chart 加 spot toleration 分支【推定】。

## 7. 風險與限制

1. **Learner Lab 阻塞**：不能建 IAM role → NTH 的 SQS 存取、Spot 中斷 notice 訂阅在 Lab 無法驗證；Lab 憑證已撤銷（explicit deny）；xlarge explicit deny → Spot 池僅能用 large 級機型，容量選擇受限。
2. **Spot 容量不確定**：us-west-2 特定機型 Spot 容量隨時間波動【未實測】；混合機型策略是緩解手段，非保證。
3. **中斷頻率**：共享池租戶工作負載若長期待在 Spot，中斷造成的重啟 may annoy 租戶【推定】→ 解法：PDB＋無狀態設計要求寫入服務條款＋spot 方案定價折讓。
4. **與 Kata 交互**：Kata guest 內 Pod 的中斷 drain 行為與一般 Pod 相同（kubelet 層），但 Kata VM 的 graceful shutdown 時間較長【未實測】。
5. **成本驗證依賴**：Spot 折價金額的「費用計入帳單」驗證依賴 opencost（1.44，未開始）。

## 8. 預期實作步驟（每步 ≤4h）

1. （4h）cluster-autoscaler priority expander manifests 改寫＋kustomize 渲染驗證＋文件。
2. （4h）NTH DaemonSet manifests＋SQS/EventBridge 設計文件（正式帳號 apply 另列）。
3. （4h）Spot 池 taint/toleration 設計＋generic-app chart 分支（文件層）。
4. （4h）中斷演練脚本與步驟文件（Lab 恢復後：手動 Send Spot Interruption【不確定：Lab 是否有權限】或實際標記執行個體終止）。
5. （4h）驗收報告回填。

## 9. 驗收方式

1. cluster-autoscaler 日誌顯示 priority expander 生效：新 Pod 觸發擴容時優先選 Spot 池節點群組。
2. 中斷演練：對一台 Spot 節點發送中斷信號（或實際回收）→ NTH cordon/drain → Pod 在他節點重建成功 → `kubectl get pods -o wide` 顯示遷移完成。
3. 有 PVC 的 Pod 中斷後還原成功（或記錄為已知限制：AZ 綁定導致延遲）。
4. 成本：Spot 池節點單價低於 On-Demand 池（帳單或 pricing API 比對【未實測】）。
5. Lab 阻塞期間的替代驗收：manifests 渲染通過＋NTH 官方文件流程比對＋dry-run 文件，標【未實測】。

## 10. 追記：WORKPKG-JO 實作嘗試結果（2026-12-16 17:28，WORKPKG-MY 對照）

> **⚠️ 更正（12-17 第三輪，WORKPKG-RC3）**：下方第 1、3 點中「`ec2:RunInstances` 全 deny（連 `--dry-run` 都拒絕）」與「節點 ASG 化在 Lab 被封鎖」**為誤判**。RC3 七組 dry-run 矩陣證實：deny 僅針對 **Spot**；**隨需 RunInstances、建 LT、建 ASG、ASG scale-out 全部允许**，且 CA 已 apply 到 lab 集群完成端到端 scale-up 實測。Spot 不可用與定價無法複驗的結論不變。詳見 `docs/WORKPKG-RC3.md`。

1. **実作不可能（實測確認）**：Learner Lab 對 `ec2:RunInstances` 為 **explicit deny**（identity policy `Pvoclabs2`，連 `--dry-run` 都拒絕）→ 無法建任何 Spot（或 On-Demand）worker；`DescribeSpotPriceHistory`、`pricing:GetProducts` 亦被拒 → Spot 實際定價無法在帳號內複驗（§7 成本驗證依賴維持【未實測】）。
2. **priority expander 設計已 dry-run 驗證**：`--expander=least-waste`→`priority`＋新增 ConfigMap 改法經 `kubectl apply --dry-run=client` 與 `--dry-run=server` 全數通過（7 個物件）；既有 RBAC 已預留 `cluster-autoscaler-priority-expander` ConfigMap 名稱，**不需改 RBAC**。
3. **前提缺口仍在**：cluster-autoscaler 未部署到叢集、帳號內 **0 個 ASG**、5 台節點全為手工建立之 On-Demand 实例 → 實作先決條件（節點 ASG 化＋autoscaler 部署）在 Lab 被封鎖。
4. **判定（WORKPKG-MY）**：DoD「priority expander 優先 Spot；中斷時 Pod 遷移成功」兩項均未達（設計層 dry-run 通過屬替代驗收§9-5 範疇）→ 任務 2.9 维持「部分」；本質屬正式環境任務（與本檔 §7 及 WORKPKG-W 判斷一致，JO 以實測證據補強）。

## 11. 追記：UA14 live 複驗（2026-12-17；WORKPKG-UA14）

UA14 於 live 環境複驗 RC3 結論並補查 CA 現況：

- **Spot 仍被拒（可重現）**：`aws ec2 run-instances --dry-run`＋`--instance-market-options '{"MarketType":"spot"}'` → `UnauthorizedOperation`：`explicit deny in an identity-based policy: arn:aws:iam::175827184138:policy/Pvoclabs2`（與 RC3 P3 矩陣一致）。
- **隨需控制組通過**：同一指令不加 market option → `DryRunOperation: Request would have succeeded` → deny 僅鎖定 Spot market option，隨需路徑暢通（RC3 結論維持）。
- **ASG 盤點**：`aws autoscaling describe-auto-scaling-groups` → **0 個**（RC3 測試資源已清理、無殘留）。
- **live CA 現況（本輪新發現）**：`kube-system/cluster-autoscaler` 1/1 Running，image `registry.k8s.io/autoscaling/cluster-autoscaler:v1.37.0`，resources 100m/600Mi；但 args 為 **`--expander=least-waste`**（`--cloud-provider=aws`、`--node-group-auto-discovery=asg:tag=k8s.io/cluster-autoscaler/enabled,k8s.io/cluster-autoscaler/hwyuan-lab`、`--balance-similar-node-groups`、`--skip-nodes-with-local-storage=false`）→ **§2 DoD「priority expander 優先 Spot」在 live 并未配置**：JO 之 priority 改法僅止於 dry-run 設計驗證（§10-2），从未 apply。
- **DoD 逐條狀態**：① priority expander 優先 Spot → live 為 least-waste、且帳號內 0 ASG、Spot 無法啟動 → **未達**；② 中斷時 Pod 遷移 → 無法測試（任何 Spot 实例都開不出來，中斷演練前提不存在）→ **未測**。
- **判定**：任務 2.9 维持「部分」。本質阻塞點不变：Learner Lab `Pvoclabs2` explicit deny 锁死 Spot；隨需 ASG 路徑虽通，但「Spot 共享池」之成本主張（§1 Spot 折價 50–90%）在 Lab 内**無法取得任何實測依據**，屬正式環境任務。
