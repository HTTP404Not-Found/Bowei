# Runbook：Windows 節點故障（windows-node-failure）

> 版本：v1.2（2026-12-16，工作包 JJ 驗證修正——Windows 節點 selector 複驗（No resources found，與 Phase 2 一致）；前版 v1.1 工作包 AG 補完）
> 摘要：租戶專屬 Windows Server 2022 節點故障（實例終止、agent 停止、kubelet 失聯）的處理流程：區分實例故障 vs agent 故障、重啟或經 node-broker 替換實例、確認 Windows 容器運行時與監控恢復，含回滾與失敗處理。
> 適用：任務 3.11（Windows 節點故障）｜依據：architecture.md 介面定義 5（Windows 2022 節點池）、元件清單、風險 R10、tasks.md 2.21、3.4
> 適用階段：**Phase 2**（Windows 專屬節點池尚未上線時，本 runbook 僅作為預演與未來參考）。
> 標記約定：【未在 Lab 實測】／【待確認】需在 Windows 節點池實際啟用後驗證回填。
> **Lab 可實測性：不可實測。** Windows 節點池屬 Phase 2 且尚未上線（WORKPKG-R：2.13–2.21 全部未開始；Lab 無 Windows 節點、Calico for Windows 未驗證、Lab 集群實際用 rke2-canal）。本 runbook 僅能預演指令語法（`kubectl get nodes -l kubernetes.io/os=windows`、SSM／EC2 指令），實際回填待 2B 上線。**WORKPKG-JJ 複驗 2026-12-16**：`kubectl get nodes -l kubernetes.io/os=windows` → No resources found（預演語法有效、結果為空，與 Phase 2 未上線一致）。

## 情境

租戶專屬 Windows Server 2022 節點（`kubernetes.io/os=windows`、`node.kubernetes.io/windows-build=10.0.20348`）故障：實例終止、agent 服務停止、kubelet 失聯，或 Windows 容器工作負載異常。
Windows 節點只有 **process 隔離**（風險 R10），且 Calico for Windows 不支援 WireGuard 與 host endpoint 政策，故障排查路徑與 Linux 不同。

## 影響

- 該租戶的 Windows 應用中斷（專屬節點＝單一租戶專屬，不影響其他租戶）。
- 排程到該節點的 Windows Pod 變為 Pending／Unknown；HPA 不會自動補（專屬節點不參與自動增減，project-brief 第 73 行）。
- 監控與日誌代理在 Windows 節點的部署方式【待確認：architecture.md 第 79 行尚未定案；WORKPKG-R 2.20 的 windows_exporter DaemonSet 方案未定案】：故障期間該節點可能**無監控數據**，排查依賴 EC2 層與 Windows 事件日誌。

## 前置條件

- Windows 節點池已上線（Phase 2B；目前未上線，本 runbook 為預演）。
- 本機 kubeconfig（production 對應 kubeconfig）。
- SSM Agent 已裝在 Windows 實例（或 EC2 Instance Connect 可用）；Windows 授權方案（BYOL 或含授權 AMI）已定案（decisions.md）。
- node-broker 的 Windows 分支已實作（WORKPKG-R 2.18：目前未實作，阻塞替換流程）。
- 知道該租戶的專屬節點 Launch Template 與 AMI 版本（0.20a Image Builder 管線產）。

## 處理步驟

1. **確認節點狀態**：
   ```bash
   kubectl get nodes -l kubernetes.io/os=windows
   kubectl describe node <windows-node>   # 看 conditions、taints
   kubectl get pods -A --field-selector spec.nodeName=<windows-node> -o wide
   ```
   節點 NotReady 超過 node-monitor grace period 後，雲端控制器會標記；確認實例本身狀態：
   ```bash
   aws ec2 describe-instances --instance-ids <instance-id> \
     --query 'Reservations[].Instances[].State.Name'
   ```
   預期輸出：State 為 `running`（實例活著）或 `terminated`（需替換）。
2. **區分實例故障 vs agent 故障**：
   - 實例 running 但節點 NotReady：經 SSM（Windows 實例需 SSM Agent）或 EC2 Instance Connect 登入，檢查 rke2 agent 服務：
     ```powershell
     Get-Service -Name "rke2-agent"   # 服務名以實際安裝為準【待確認：Windows 版 rke2 安裝後的服務名，2B 上線後回填；推定為 rke2-agent 或含 rancher 字樣】
     Get-WinEvent -LogName Application -MaxEvents 50
     ```
   - 實例已終止：屬硬體／ASG 外事件，直接走替換流程（步驟 4）。
3. **agent 故障且可修復**：重啟 rke2 agent 服務、確認 `c:/etc/rancher/rke2/config.yaml`（`server`、`token-file`、`cni: calico`、`node-name`、`node-taint`）未被改動；kubelet 重新註冊後節點恢復 Ready。
   ```powershell
   Restart-Service -Name "rke2-agent"   # 服務名同上【待確認】
   Get-Content c:\etc\rancher\rke2\config.yaml
   ```
   ⚠️ Windows 節點的 bootstrap token 流程：token 由 node-broker 經 SSM Run Command 交付、註冊後立即刪除；若 token 已刪而 agent 重啟失敗，需走步驟 4 重建。
4. **替換實例**（node-broker 流程，對應架構圖標 5 的 `Ready → Launching: 健康檢查失敗，替換實例`）：
   ```bash
   # 1) drain（Windows 節點用 update-no-schedule 或直接終止，由 node-broker 決定）
   kubectl drain <windows-node> --ignore-daemonsets --delete-emptydir-data
   # 2) 終止舊實例（需營運者確認）
   aws ec2 terminate-instances --instance-ids <instance-id>
   # 3) node-broker 以限定 Launch Template 啟動新 Windows 2022 實例
   #    （Windows 授權：BYOL 或含授權 AMI，依 decisions.md 的方案定價）
   # 4) 新實例經 attestor 驗證（Windows AMI ID、Launch Template、租戶 tag 一致）
   ```
   預期輸出：新節點出現在 `kubectl get nodes -l kubernetes.io/os=windows` 且逐步 Ready。【未在 Lab 實測】【推定：整段依賴 node-broker Windows 分支（2.18 未實作），上線前此流程只能人工執行】
5. **確認 Windows 容器運行時**：新節點上確認 Windows Containers 功能已啟用、containerd 正常（`c:/etc/rancher/rke2/config.yaml` 與 rke2 agent 服務安裝完整）；RuntimeClass `windows-2022` 可用。
   ```bash
   kubectl get runtimeclass windows-2022
   ```
   預期輸出：RuntimeClass 存在；節點帶對應 taint／標籤。
6. **恢復租戶應用**：專屬節點重建後，租戶的 Windows Pod 排回新節點；確認映像以 digest 參照從 ECR 拉取成功（Windows 映像大，注意拉取時間與 ECR 儲存）。

## 驗證

- `kubectl get nodes -l kubernetes.io/os=windows`：新節點 Ready，帶 `os=windows:NoSchedule` 與租戶 taint。
- attestor 已設定受限標籤：`node-restriction.kubernetes.io/pool=dedicated`、`node-restriction.kubernetes.io/tenant=<租戶>`。
- 租戶的 Windows Pod Running；`kubectl exec` 進容器確認應用正常。
- Windows 節點上的監控／日誌代理恢復上報【待確認：部署方式（windows_exporter DaemonSet 等）未定案，2.20 後回填】。
- 租戶網站／服務可存取；記錄中斷時間。

## 回滾

- **新實例仍有問題**（attestor 拒絕、agent 起不來）：
  1. 終止問題實例，檢查 Launch Template／AMI（0.20a 管線的 Windows AMI 版本）；
  2. 回到步驟 4 重試；連續失敗時升級給營運者排查 AMI 與授權問題。
- **租戶應用在新節點上異常**（映像不相容、os.version 不符）：
  - 確認映像 `os.version` 為 `10.0.20348.*`；不符的映升本就應被拒絕部署（架構圖標 2 的 Reject 路徑）；
  - 請租戶更換映像版本，或（Phase 3 視需求）評估 Windows 2025 節點池（project-brief 第 127 行）。
- **不要**把 Windows 工作負載排到 Linux 共享池——Windows 映像只能在 Windows 節點執行；排錯時確認 nodeSelector／RuntimeClass 設定正確。

## 失敗處理

- **SSM 連不上 Windows 實例**：改用 EC2 Instance Connect（需預先授權 key pair【待確認：Learner Lab 無 key pair，production 需規劃】）或 EC2 Console 的 System Log 看開機狀態。
- **attestor 拒絕新 Windows 節點**：照 attestor-reject-node.md 處理（核對 Windows AMI ID 與 Launch Template）；連續拒絕表示 AMI 管線有問題，升級給營運者。
- **Windows Pod 排不回新節點**：確認 nodeSelector／toleration／RuntimeClass 三者齊備；缺 tolration 時 Pod 會停在 Pending（`kubectl describe pod` 看 events）。
- **監控無數據**（Phase 2 已知缺口）：排查依賴 EC2 層（CloudWatch、SSM）與 Windows 事件日誌；監控缺口回填依賴 2.20 定案。
