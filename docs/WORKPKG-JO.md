# 工作包 JO：2.9 Spot 共享池評估＋実作嘗試（WORKPKG-JO）

> 產生日期：2026-12-16。依據：`plan/docs/tasks.md` 2.9 DoD（「priority expander 優先 Spot；中斷時 Pod 遷移成功」）、`docs/evaluations/spot-shared-pool.md`（WORKPKG-W 設計評估）、`STATUS-MATRIX.md` 2.9 列、`docs/IAC-STATE.md`。
> 範圍聲明：本包僅做**唯讀查詢＋dry-run**（`aws ... --dry-run`、`kubectl apply --dry-run=client/server`）；未建立任何實際資源、未修改任何 repo 檔案（含 `hwyuan-gitops`）、未寫入任何金鑰。dry-run 後已確認無殘留（見證據 #11）。
> 狀態標記：【不確定】＝未驗證；【推定】＝參考值；【未實測】＝未在環境中驗證。

> **⚠️ 更正註記（12-17 第三輪，WORKPKG-RC3 實測覆核）**：本包結論 1 與證據 #4 的「`ec2:RunInstances` 全 deny（連 `--dry-run` 都拒絕）」**為誤判**。RC3 以 7 組 dry-run 矩陣證實：deny 僅針對 **Spot**（`--instance-market-options MarketType=spot` 触发 `Pvoclabs2` explicit deny）；**隨需 RunInstances 全部通過**（含不帶 subnet/SG/profile 的最簡形式、t3.large 等 JO 用過的全部參數組合）。證據 #9 的「三次失敗」實因 `aws autoscaling` CLI **無 `--dry-run` 旗標**（`Unknown options`），非 shorthand／授權問題；RC3 已實建 ASG＋LT 成功並完成 scale-out 與 CA 端到端驗證。證據表本文保留作為歷史記錄，判讀以 `docs/WORKPKG-RC3.md` §二為準。Spot 不可用的結論本身不變。

## 一、結論（三行）

1. **実作不可能**：Learner Lab 對 `ec2:RunInstances` 為 **explicit deny**（identity-based policy `Pvoclabs2`，連 `--dry-run` 都拒絕）→ 無法建任何 Spot（或 On-Demand）worker；`DescribeSpotPriceHistory`、`pricing:GetProducts` 亦被拒 → Spot 實際定價無法在帳號內複驗。
2. **設計已驗證（dry-run 通過）**：priority expander 改法（`--expander=least-waste`→`priority`＋新增 ConfigMap）經 `kubectl apply --dry-run=client` 與 `--dry-run=server` 全數通過（7 個物件）；既有 RBAC 已預留 `cluster-autoscaler-priority-expander` ConfigMap 名稱，**不需改 RBAC**。
3. **前提缺口仍在**：cluster-autoscaler 未部署到叢集、帳號內 **0 個 ASG**、5 台節點全為手工建立之 On-Demand 实例 → 2.9 實作的先決條件（節點 ASG 化＋autoscaler 部署）在 Lab 被封鎖，本任務本質屬正式環境任務（與 WORKPKG-W §7 判斷一致，且本包以實測證據補強）。

## 二、證據（2026-12-16 實測，AWS_PROFILE=hwyuan／us-west-2）

| # | 探針 | 指令（摘要） | 結果 |
|---|---|---|---|
| 1 | 憑證狀態 | `aws sts get-caller-identity` | ✅ OK：assumed-role `voclabs/user3871534=...@live.asia.edu.tw`，帳號 175827184138。**憑證已恢復**（與 WORKPKG-W 時點「憑證撤銷中」不同） |
| 2 | 既有節點 | `aws ec2 describe-instances` | 5 台 running：t3.large×4＋m8i.large×1（us-west-2a/b/c）；`InstanceLifecycle`／`InstanceMarketOptions` 皆空 → **全部 On-Demand、無 Spot** |
| 3 | ASG 現況 | `aws autoscaling describe-auto-scaling-groups` | **0 個 ASG**（節點非 ASG 管理，與 IAC-STATE「全部 CLI 手工建立」一致） |
| 4 | Spot 實作探針 | `aws ec2 run-instances --instance-market-options '{"MarketType":"spot"}' --dry-run`（m5.large、t3.large 各一次） | ❌ `UnauthorizedOperation`：**explicit deny** in `policy/Pvoclabs2` on `ec2:RunInstances`（dry-run 亦被拒 → 連評估性探索都不允許） |
| 5 | Spot 定價探針 | `aws ec2 describe-spot-price-history` | ❌ explicit deny（`Pvoclabs2`）→ 帳號內無法複驗 Spot 價格 |
| 6 | 定價 API | `aws pricing get-products --service-code AmazonEC2` | ❌ `AccessDeniedException` |
| 7 | Launch Template 對照探針 | `aws ec2 create-launch-template ... --dry-run` | ✅ `DryRunOperation: Request would have succeeded` → **建 LT 是允許的**；對比 #4 可知封鎖點具體在「啟動实例」而非一般 EC2 操作 |
| 8 | Spot Fleet 探針 | `aws ec2 request-spot-fleet --dry-run` | ❌ `InvalidSpotFleetRequestConfig: IamFleetRole is invalid`；且 Lab 不能建 IAM role（IAC-STATE 前提）→ 雙重阻塞 |
| 9 | ASG 建立探針 | `aws autoscaling create-auto-scaling-group --dry-run` | ⚠️ **inconclusive**：CLI 語法錯誤 3 次（`--launch-template` shorthand 未被接受），依「同一步驟失敗 3 次即停手」規則停手；未觸及授權層，故「Lab 是否允許建 ASG」**未驗證**（見未解決事項 1） |
| 10 | 叢集現況 | `kubectl get nodes`（kubeconfig：`lab/kubeconfig.yaml`） | ✅ 叢集可達：5 節點 Ready（1 台 `SchedulingDisabled`），RKE2 **v1.37.3+rke2r1**；`kube-system` 內**無 cluster-autoscaler Deployment、無 NTH**（僅 rke2-coredns-autoscaler，非同一物） |
| 11 | priority expander 設計 dry-run | 於 scratch 複製 `hwyuan-gitops/platform/cluster-autoscaler/manifests.yaml`，改 `--expander=priority`＋前置 ConfigMap（§四），`kubectl apply --dry-run=client` 與 `--dry-run=server` | ✅ 兩輪皆 7 物件全過（configmap／sa／clusterrole／role／2×binding／deployment）；複查 `kubectl get cm/deploy cluster-autoscaler*` → **NotFound，無殘留** |
| 12 | Spot 定價參考（外部） | instances.vantage.sh（2026-12-16 更新） | t3.large：On-Demand **$0.0832/hr** vs Spot **$0.028/hr**（約 66% 折價）【推定：為全球基準價，us-west-2 可能略有差異；帳號內複驗被拒見 #5】 |
| 13 | 版本落差 | repo manifest vs 叢集 | repo `manifests.yaml` L161 pin `cluster-autoscaler:v1.35.0`，叢集為 v1.37.3 → 實作時需升級【推定：autoscaler 應跟隨 K8s minor 版本】 |
| 14 | IAM 服務角色 | `aws iam list-roles` | 帳號內有 `LabRole`（trust 文件含 autoscaling 字样）與 `EMR_AutoScaling_DefaultRole`；無专用 ASG service role【不確定：LabRole 能否作為 ASG 服務角色啟動实例】 |

## 三、実作可行性評估（「若 Lab 允許」之判定）

| 路徑 | 判定 | 依據 |
|---|---|---|
| A．直接建 Spot 实例（run-instances spot） | ❌ 不可能 | 證據 #4：explicit deny `Pvoclabs2` |
| B．Spot Fleet | ❌ 不可能 | 證據 #8：需 `IamFleetRole`，Lab 不能建 IAM role |
| C．ASG＋Spot 池 | ❌／【不確定】 | 證據 #3（0 ASG）、#9（dry-run inconclusive）、#14；即使 ASG 可建，其擴縮最終仍需啟動实例权限，Lab 內難驗證 |
| D．priority expander 設計＋manifest dry-run | ✅ 完成（未 apply） | 證據 #11；本包交付 §四，未改 repo／未動叢集 |
| E．NTH（中斷處理） | ❌ Lab 阻塞 | 需 SQS 隊列＋IAM role（WORKPKG-W §7.1 已判；本包未重複探測） |

**判定：「用 Spot 建一台 worker 試」在 Lab 不可行**（路徑 A/B/C 全阻塞），依任務指示「不行就寫清楚」——本節與第二節即為書面記錄。DoD 兩項之 Lab 內可達程度：「priority expander 優先 Spot」→ 設計與 dry-run 已驗證（D）；「中斷時 Pod 遷移成功」→ 需真实 Spot 中断事件，Lab 內**不可驗證**（A/E 阻塞）。

## 四、priority expander 設計（交付物；未 apply 到 repo／叢集）

既有 `hwyuan-gitops/platform/cluster-autoscaler/manifests.yaml` 之 RBAC（L93）**已預留** `cluster-autoscaler-priority-expander` 之 resourceNames，故只需兩處變更：

**變更 1**（L179）：
```diff
-            - --expander=least-waste
+            - --expander=priority
```

**變更 2**：新增 ConfigMap（priority expander 由 cluster-autoscaler 直接讀取同名 ConfigMap，无需挂载）：
```yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: cluster-autoscaler-priority-expander
  namespace: kube-system
  labels:
    k8s-addon: cluster-autoscaler.addons.k8s.io
    k8s-app: cluster-autoscaler
data:
  priorities: |-
    100:
      - .*spot.*
    10:
      - .*
```
（權重 100／10 與 regex 為【推定】設計值：Spot 池 ASG 名稱含 `spot` 者優先，其餘 fallback；正式值待 ASG 命名定案。）

**apply 前提（皆為 Lab 阻塞項）**：① 節點 ASG 化（IAC-STATE 建議之 `modules/ec2`＋Launch Template——LT 建立權限已驗證可用，證據 #7）；② `--node-group-auto-discovery` 之 `REPLACE_CLUSTER_NAME` 佔位符替為真集群標籤；③ autoscaler 版本 v1.35.0→與 v1.37.3 對齊（證據 #13）；④ 经 Argo CD Application 部署（kustomization 已就緒）。

## 五、未解決事項（移交後續）

1. **ASG 建立權限未驗證**：`create-auto-scaling-group --dry-run` 因 CLI 語法 3 次失敗停手（證據 #9）。下一工作包建議改用 `--cli-input-json` 或先查 `aws autoscaling create-auto-scaling-group help` 之 `--launch-template` 正確 shorthand 再測一次。
2. **LabRole 可否作 ASG 服務角色**啟動实例【不確定】（證據 #14）——若可，路徑 C 或可解，需實測。
3. **Spot 實際定價**無法帳號內複驗（#5、#6 被拒）；本包僅引用外部參考值（#12，【推定】）。正式環境實作時以 `DescribeSpotPriceHistory` 或 billing 數據驗收（WORKPKG-W §9.4）。
4. **cluster-autoscaler 版本落差**（v1.35.0 vs 叢集 v1.37.3）與 **NTH 部署**（SQS＋IAM role）仍待 Lab 解鎖或移正式帳號。
5. **先決任務鏈**：節點 ASG 化（屬 IAC-STATE 缺口，EC2 完全不在 Terraform 內）→ autoscaler 部署 → Spot 池 taint/toleration（WORKPKG-W §4）→ 中斷演練。2.9 在矩陣上維持「部分」直至演練完成。
6. `STATUS-MATRIX.md` 2.9 列之證據欄更新（補本包 dry-run 與 explicit deny 實測）與 `docs/evaluations/spot-shared-pool.md` v0.1→v0.2 修訂（補「凭證已恢復、RunInstances explicit deny 實測」）不在本包範圍，建議主代理結案時同步。

## 六、驗收 self-check

1. **WORKPKG-JO.md 存在且含結論／證據／未解決事項**：✅ 本檔 §一／§二／§五。
2. **「若 Lab 允許」之判定明確**：✅ §三判定「不可行」，證據 #4（explicit deny）為決定性；可行部分（D）已以 dry-run 驗證（#11）。
3. **dry-run 範圍遵守**：✅ 全部 AWS 呼叫為唯讀或 `--dry-run`；kubectl 僅 `--dry-run=client/server`，且複查無殘留（#11）。
4. **未改任何 repo 檔案、未寫入金鑰**：✅（設計 diff 僅記錄於本檔 §四）。