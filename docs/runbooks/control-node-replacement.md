# Runbook：控制節點替換（control-node-replacement）

> 版本：v1.2（2026-12-16，工作包 JJ 驗證修正——SSM profile `hwyuan`（learner-lab 已不存在）、etcdctl 路徑改 exec static pod、NLB／ASG／DiskPressure／Argo CD 現況註記；前版 v1.1 工作包 AG 補完）
> 摘要：控制節點實例故障時，確認 ASG 自動補替、資料卷掛回、user-data 自動判斷（cluster-reset／S3 還原／新建叢集）經 SSM 觀察日誌至節點 Ready 的完整流程，含驗證、回滾與失敗處理。
> 適用：任務 3.11（server 替換）｜依據：architecture.md 架構圖 8（控制節點開機與自動復原）、介面定義 6、tasks.md 0.22–0.24
> 標記約定：【未在 Lab 實測】＝該步驟未在 Lab 叢集驗證過，合理推測以【推定】標示；【待確認】＝需營運者或設計文件定案。
> **Lab 可實測性：部分可實測。** Lab 無 ASG／Terraform 控制節點（5-node 手動部署——WORKPKG-JJ 複驗 2026-12-16；`aws autoscaling describe-auto-scaling-groups` 回傳空，帳號內無任何 ASG），「ASG 自動補替」路徑無法測；但「SSM 登入＋journalctl 觀察 rke2-server＋kubectl 驗證」路徑可測（Lab 實例 `i-089739bd5c907ece9`、SSM profile `hwyuan`、region `us-west-2`——WORKPKG-JJ 修正 2026-12-16：舊 profile `learner-lab` 已不存在於 `~/.aws/config`，SSM send-command 以 `hwyuan` 實測成功；見 `docs/KUBECONFIG-AND-ACCESS.md`）。

## 情境

控制節點（單一 RKE2 server＋全部平臺元件）的 EC2 實例故障、被終止或健康檢查失敗。
常見來源：ASG 自動補替、人工終止異常實例、AZ a 故障（另見 etcd-restore.md）。

## 影響

- 控制節點停機期間，**已在跑的租戶服務持續可用**（工作節點經內部 NLB `rke2-reg.internal.hwyuan.uk` 快取 kubelet 連線）。
- 停機期間無法部署新應用、無法執行 API 寫入；入口網站顯示維護頁。
- 目標：控制節點在 30 分鐘內自動恢復【待確認：目標值出自 project-brief 第 306 行，尚無實測依據】。

## 前置條件

- AWS CLI 已設定可描述／操作控制節點所在帳號與 Region（production 用營運帳號；Lab 用 `--profile hwyuan --region us-west-2`——WORKPKG-JJ 修正 2026-12-16，舊 `learner-lab` profile 已不存在）。
- SSM 權限：控制節點掛含 `AmazonSSMManagedInstanceCore` 的 instance profile，可 `aws ssm start-session`。
- 知道控制節點 ASG 名稱與資料卷（gp3，Terraform 以 tag 標記）的 tag 規則。
- 本機已有可用 kubeconfig（Lab：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`，chmod 600；節點上原始檔為 `/etc/rancher/rke2/rke2.yaml`）。
- 若需人工介入 rke2：備份用的 server token 可經 Secrets Manager 取得（**不得貼入日誌／聊天／issue**）。

## 處理步驟

1. **確認 ASG 已自動補替**（控制節點 ASG 固定 1/1/1，只綁可用區 a）：
   ```bash
   aws autoscaling describe-auto-scaling-groups --auto-scaling-group-names <control-asg> \
     --query 'AutoScalingGroups[0].Instances'
   aws ec2 describe-instances --instance-ids <新實例 ID> \
     --query 'Reservations[].Instances[].State.Name'
   ```
   預期輸出：Instances 陣列恰有 1 個元素且 `LifecycleState=InService`；實例狀態 `running`。若 ASG 仍在 `Pending:Wait`，看活動記錄：`aws autoscaling describe-scaling-activities --auto-scaling-group-name <control-asg> --max-records 5`。
2. **確認新實例掛回同一個 etcd 資料卷**（Terraform 以 tag 標記的 gp3 卷，user-data 依 tag 掛載到 `/var/lib/rancher/rke2`）：
   ```bash
   aws ec2 describe-volumes --filters Name=attachment.instance-id,Values=<新實例 ID>
   ```
   預期：資料卷 `State=attached`，且 volume ID 是**原資料卷 ID**（不是新卷）；裝置路徑掛在 `/var/lib/rancher/rke2`。
3. **觀察 user-data 的自動判斷邏輯**（架構圖 8）：
   - 資料卷**有**資料 → 執行 `rke2 server --cluster-reset`（私有 IP 已變，以本機資料重設為單一成員）【未在 Lab 實測】【推定：RKE2 官方 cluster-reset 流程會把 etcd 成員重設為本機單一節點並清除舊 member ID；因私有 IP 變化，需搭配 `--node-external-ip`／tls-san 或 NLB 固定位址才不影響工作節點連線。Lab 無此資料卷機制，未驗證腳本行為】；
   - 資料卷**是空的**但 SSM 初始化旗標存在 → 走「從 S3 快照 `--cluster-reset-restore-path` 還原」（見 etcd-restore.md）【未在 Lab 實測】【推定：旗標存在時 user-data 會略過 cluster-reset 改走 restore 路徑，實際旗標名稱以 Terraform user-data 腳本為準】；
   - 資料卷空且旗標不存在 → 建立新叢集（此路徑會遺失所有 Kubernetes 物件，屬最後手段）。
4. **經 SSM 通道登上看日誌**（kubectl 與緊急維護只經 SSM port forwarding）：
   ```bash
   aws ssm start-session --target <新實例 ID>          # Lab 加 --region us-west-2 --profile hwyuan（WORKPKG-JJ 修正 2026-12-16）
   # 另開終端機做 port-forward 後：
   journalctl -u rke2-server -f
   ```
   預期輸出：日誌出現 `Started container ...`、etcd `ready led cluster`、apiserver `Serving securely on...`；無 `cluster-reset` 錯誤堆疊。Lab 實測對應指令見 `docs/KUBECONFIG-AND-ACCESS.md` §2（send-command／start-session 已驗證可用）。
5. **等待節點 Ready 與平臺元件恢復**：
   ```bash
   export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml   # production 換成對應 kubeconfig
   kubectl get nodes
   kubectl -n kube-system get pods | grep -v Running
   ```
   預期輸出：控制節點 `Ready`（`control-plane,etcd` 角色）；kube-system 無非 Running/Completed 的 Pod。Lab 歷史例外：DiskPressure 可能造成 Pod Evicted（見 `lab/CLUSTER-STATUS.md`），需先 `crictl rmi --prune` 清 disk。**WORKPKG-JJ 複驗 2026-12-16**：5 節點全部 DiskPressure=False，舊例外記錄已過時。

## 驗證

- `kubectl get nodes`：控制節點 `Ready`，工作節點自動重新連上（不需改設定，因一律經內部 NLB 固定位址連線）。**【未在 Lab 實測】**Lab 無內部 NLB `rke2-reg.internal.hwyuan.uk`（域名不解析——WORKPKG-JJ 實測 2026-12-16），NLB 架構屬 production 設計。
- etcd 單一成員健康：
  ```bash
  # WORKPKG-JJ 修正（2026-12-16）：節點上 /var/lib/rancher/rke2/bin/etcdctl 不存在（SSM 實測 bin 目錄只有
  # containerd、crictl、ctr、kubectl、kubelet、runc），需 exec 進 etcd static pod（static pod 內無 sh，不可用 sh -c 包一層）：
  kubectl -n kube-system exec <etcd-static-pod，如 etcd-ip-172-31-8-178> -- etcdctl \
    --endpoints=https://127.0.0.1:2379 \
    --cacert=/var/lib/rancher/rke2/server/tls/etcd/server-ca.crt \
    --cert=/var/lib/rancher/rke2/server/tls/etcd/server-client.crt \
    --key=/var/lib/rancher/rke2/server/tls/etcd/server-client.key endpoint health
  ```
  預期輸出：`is healthy`。etcd-restore.md 已以同格式 `endpoint status` 實測通過（WORKPKG-BQ）；本指令格式與之對齊。
- 平臺元件（Argo CD、Traefik、監控）全部 Healthy（Lab 尚未部署 Argo CD，此項於 production 驗證）。
- 停機期間已部署的測試網站仍可存取（tasks.md 0.23 DoD）。
- 記錄實際 RTO，回填 project-brief 可用性目標。

## 回滾

- 本 runbook 本身是「替換」動作，若新實例持續失敗：
  1. 停止 ASG 補替迴圈：`aws autoscaling set-desired-capacity --auto-scaling-group-name <control-asg> --desired-capacity 0`（**需營運者確認後執行**）。
  2. 確認原資料卷完好（不要刪除、不要建立新卷）。
  3. 改走 etcd-restore.md（從 S3 快照還原）或排查 user-data／AMI 問題。
- 嚴禁：在資料卷仍 attached 到舊實例時強行掛到新實例（AZ 不同時無法掛載，且可能造成雙掛）。

## 失敗處理

- **新實例起不來（SSM 連不上）**：查 `aws ec2 describe-instance-status` 與 Console 的 System Log；常見為 AMI 損壞或 subnet IP 耗盡。
- **cluster-reset 失敗**：不要重試超過 2 次；保留資料卷現況（先做 EBS 快照），改走 etcd-restore.md。
- **節點 Ready 但工作節點連不上**：確認內部 NLB `rke2-reg.internal.hwyuan.uk` 後端健康檢查；新控制節點私有 IP 變化時，NLB target 需更新（Terraform 應自動處理【推定】）。**【未在 Lab 實測】**此 NLB 於 Lab 不存在（WORKPKG-JJ 實測 2026-12-16：域名不解析、無對應 private zone），此失敗處理僅屬 production 情境。
- **平臺元件 CrashLoop**：先看 events（`kubectl -n kube-system describe pod <pod>`），多為憑證或版本不相容，逐項對照升級記錄。
