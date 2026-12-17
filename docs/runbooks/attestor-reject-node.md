# Runbook：attestor 拒絕節點（attestor-reject-node）

> 版本：v1.2（2026-12-16，工作包 JJ 驗證修正——providerID 格式、SNS topic 名稱、`rke2 token list` 指令存在性、5-node 現況；前版 v1.1 工作包 AG 補完）
> 摘要：node-attestor 驗證新節點失敗（保留 startup taint）時的處理流程：確認拒絕事件、核對 EC2 來源（ASG／Launch Template／AMI／租戶 tag）、判定偽造與否、終止問題實例、檢查 bootstrap token、恢復租戶服務，含驗證與回滾。
> 適用：任務 3.11（attestor 拒絕節點）｜依據：architecture.md 介面定義 5（node-attestor 驗證項目）、架構圖 5（租戶專屬節點生命週期）、tasks.md 0.28
> 標記約定：【未在 Lab 實測】＝該步驟未在 Lab 叢集驗證過，合理推測以【推定】標示；【待確認】＝需營運者或設計文件定案。
> **Lab 可實測性：部分可實測。** Lab 未部署 node-attestor（手動 5-node 部署——WORKPKG-JJ 複驗 2026-12-16：1 控制＋4 工作節點，全 Ready），完整「拒絕→taint→終止」流程不可測；但 `kubectl describe node` 看 taint、`describe-instances` 核對來源、SSM 看日誌等指令格式可在 Lab 實測。startup taint 名稱為 K8s 標準格式，可用 Lab 節點驗證指令語法。SNS topic 實際名稱為 `hwyuan-platform-alerts`／`hwyuan-abuse-alerts`（WORKPKG-JJ 實測，abuse-alerts 有 email＋SQS 訂閱）。

## 情境

node-attestor（static pod，跑在控制節點）驗證新節點失敗，節點被保留 startup taint、無法排程租戶 Pod。
驗證項目：providerID 對應實例存在且 running；所屬 ASG 或 node-broker 紀錄；Launch Template ID 與版本；AMI ID；專屬節點的租戶 tag 與訂閱一致。**任何一項不符**就保留 taint、通知 SNS、由 node-broker 終止實例。

可能原因：節點遭竄改（偽造 ASG／Launch Template）、node-broker 紀錄不一致、AMI 被替換、bootstrap token 外洩導致非授權節點加入。

## 影響

- 被拒絕的節點**不會吸到任何 Pod**（startup taint `startup-taint.cluster-autoscaler.kubernetes.io/unverified=true:NoSchedule` 仍在）。
- 若是租戶專屬節點被拒：該租戶的應用回到共享池或 Pending，需在節點替換後恢復。
- 若是偽造節點（風險 R13 情境）：表示有非授權來源嘗試加入叢集，需提高警戒並檢查 bootstrap token。

## 前置條件

- 本機 kubeconfig（Lab：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`）。
- AWS CLI 可 `describe-instances`（核對 providerID 來源）；終止實例需額外權限且**需營運者確認**。
- SSM 權限可上控制節點看 attestor 日誌。
- SNS 訂閱（`platform-alerts`／`abuse-alerts`）可讀拒絕通知。

## 處理步驟

1. **確認拒絕事件與原因**（attestor 會通知 SNS `platform-alerts`／`abuse-alerts`）：
   ```bash
   export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
   kubectl get nodes   # 找到未 Ready 或帶 startup taint 的節點
   kubectl describe node <節點名> | grep -A5 Taints
   ```
   預期輸出：Taints 段含 `startup-taint.cluster-autoscaler.kubernetes.io/unverified=true:NoSchedule`。
   經 SSM 到控制節點看 attestor 日誌：
   ```bash
   aws ssm start-session --target <控制節點實例 ID>
   # static pod 日誌路徑【未在 Lab 實測】【推定：RKE2 static pod 日誌經 kubelet 寫至 /var/log/pods/ 下；attestor 若為自架 deployment 則用 kubectl logs。以實際部署方式為準，0.28 上線後回填】
   ls /var/log/pods/ | grep -i attest
   ```
2. **核對該節點的 EC2 來源**：
   ```bash
   kubectl get node <節點名> -o jsonpath='{.spec.providerID}'
   # WORKPKG-JJ 註記（2026-12-16）：Lab 無外部 CCM，providerID 實為 rke2://ip-172-31-x-x 格式（非 aws:///<zone>/<instance-id>），
   # Lab 比對時改用私有 IP：aws ec2 describe-instances --filters Name=private-ip-address,Values=<IP>
   aws ec2 describe-instances --instance-ids <providerID 中的 instance-id> \
     --query 'Reservations[].Instances[].{State:State.Name,LT:LaunchTemplateId,AMI:ImageId,Tags:Tags}'
   ```
   逐項比對：ASG 名稱、Launch Template ID 與版本、AMI ID（0.20a 管線產的版本號）、專屬節點的租戶 tag。
   預期輸出：State=`running`；LT／AMI／tag 與 node-broker 紀錄（或訂閱資料）一致。任何一項不符即進入步驟 3。
3. **判定是否偽造**：
   - 不符項目是「設定漂移」（如 AMI 更新、LT 版本）→ 修正節點定義或重啟節點，屬誤報；
   - 實例不存在／不屬任何 ASG／tag 與訂閱不符 → **偽造或不授權節點**。
4. **偽造節點處理**（node-broker 自動終止；人工介入時）：
   ```bash
   aws ec2 terminate-instances --instance-ids <instance-id>
   ```
   預期輸出：`TerminatingInstances` 含該實例且 `CurrentState.Code=32`（shutting-down）。
   ⚠️ 終止屬破壞性操作，**需營運者確認後執行**。
5. **檢查 bootstrap token**（專屬節點流程）：確認 `rke2 token list` 中沒有過期未刪的 token；node-broker 應在節點註冊後立即 `rke2 token delete`（架構圖 5）。若 token 可能外洩，撤銷全部 token 並重新核發。
   ```bash
   # 在控制節點上：
   rke2 token list
   ```
   預期輸出：無殘留 token（正常狀態應為空或僅含有效短期 token）。【已實測指令存在——WORKPKG-JJ 2026-12-16 經 SSM 於控制節點確認】`rke2 token` 子指令為 create／delete／generate／list／rotate（`rke2 token list` 有效）；token 檔案路徑 `/var/lib/rancher/rke2/server/token` 存在（98B）。
6. **恢復租戶服務**：節點終止後，確認該租戶應用被 descheduler／CA 重新排到健康節點；專屬方案租戶則重建節點（node-broker 重新走 Launching→Deliver→Joining→Attest 流程）。

## 驗證

- `kubectl get nodes`：無殘留未驗證節點；被終止實例的 Node 物件自動刪除（aws-ccm 行為）。
- 該租戶的 Pod 在健康節點上 Running；專屬節點租戶收到新節點且 attestor 已標記 `node-restriction.kubernetes.io/tenant=<租戶>`。
- SNS 收到處理完成通知；abuse 事件（若判定為attack）已記錄。

## 回滾

- 若判定為**誤報**（合法節點被拒）：
  1. 修正不相符的設定（重新以正確 Launch Template／AMI 啟動，或更新 node-broker 紀錄）；
  2. 不要用人工方式直接移除 startup taint 或手動加受限標籤——那些標籤**只有 attestor 能設定**（NodeRestriction），手動繞過會破壞信任模型【未在 Lab 實測】【推定：NodeRestriction admission 限制 kubelet 只能改自己節點的特定標籤；營運者 kubeconfig 技術上可能有權 patch taint，但「有權限」≠「應做」——手動移除會繞過驗證、讓未信任節點吸到 Pod。結論：即使技術上可行，程序上禁止，除非營運者書面批准並記錄】。
- 若已終止合法節點：由 node-broker 重建（專屬節點）或等 CA 補位（共享池），並確認租戶服務恢復。

## 失敗處理

- **attestor 本身故障（日誌看不到、無 SNS 通知）**：先確認 static pod／deployment 狀態（`kubectl -n kube-system get pods | grep attest`）；attestor 掛掉時節點會停在 taint 狀態但不會自動終止，需人工執行本 runbook 步驟 2–4。
- **providerID 解析不到 instance-id**：節點可能未經 CCM 註冊（外部節點手動加入情境），直接看 Node 物件的 annotations 與 events（`kubectl describe node`）找來源線索。
- **終止後 Node 物件殘留**：等 CCM 回收（預設數分鐘）；殘留超過 10 分鐘【推定值】再人工 `kubectl delete node <節點名>`（需確認實例已終止）。
- **判定為偽造但終止失敗（instance 已不存在）**：表示節點早已消失，只剩 Node 物件；直接刪除 Node 物件並提高 bootstrap token 警戒（步驟 5）。
