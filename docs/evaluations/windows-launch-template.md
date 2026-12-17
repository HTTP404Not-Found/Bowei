# 評估：Windows 2022 Launch Template 與 AMI（任務 2.14）

> 版本：v0.1（2026-12-16）｜工作包 W｜依據：`plan/docs/tasks.md` 第 330–331 行 DoD。
> 本檔補充 `docs/windows/README.md` §3，聚焦 **Terraform 變數設計與 user-data 流程**（僅文件，不改 `hwyuan-infra` 任何檔案）。未呼叫任何 aws CLI。

## 1. 目的

定義 Windows Server 2022 專屬節點的 AMI 烘焙（Image Builder）與 Launch Template 設計，使 node-broker（2.18）能以參數化方式建立帶 `node.kubernetes.io/windows-build=10.0.20348` 標籤、已裝 RKE2 agent 的 Windows 節點。

## 2. 對應 DoD 逐條

DoD 原文：「Image Builder 烘焙 Windows Server 2022 AMI；user-data 啟用 Containers 功能並重開機、寫 `c:/etc/rancher/rke2/config.yaml`（`cni: calico`、`token-file`、taint）、等待 SSM 交付 token、`rke2.exe agent service --add`；節點 Ready 且帶 `node.kubernetes.io/windows-build=10.0.20348`」。

| DoD 項目 | 設計回應 |
|---|---|
| Image Builder 烘焙 AMI | Image Builder pipeline：base = AWS 官方 Windows Server 2022 AMI（us-west-2）【不確定：AMI ID 需實查 SSM Parameter `/aws/service/ami-windows-latest/Windows_Server-2022-English-Core-Base`】；component：啟用 Containers feature（DISM `Enable-WindowsOptionalFeature -Online -FeatureName Containers -NoRestart`【推定：Windows Server containers 功能名】）＋下載 rke2.exe；重開機由 Image Builder component 或首次開機 user-data 處理【未實測：官方 base AMI 是否預含 Containers】 |
| user-data 啟用 Containers＋重開機 | 若 AMI 已含 Containers（烘焙階段完成），user-data 跳過此步；若未含，user-data 第一段執行 DISM Enable＋`Restart-Computer`，第二段開機後繼續（PowerShell user data 不支援重開機後自動續跑【不確定：EC2 Windows user data 重開機後行為，可能需 SSM Document 分段】）→ **建議**：Containers 啟用放進 Image Builder，user-data 只做 rke2 部分，避開重開機續跑問題 |
| 寫 config.yaml | `c:/etc/rancher/rke2/config.yaml`：`cni: calico`、`server: https://<control-endpoint>:9345`、`node-taint: "hwyuan.io/os=windows:NoSchedule"`、`token-file` 指向 SSM 交付路徑（token 不進 user-data，避免外洩【全域規則：不含金鑰】） |
| 等待 SSM 交付 token | 流程：執行個體啟動 → SSM Agent online → node-broker（或 SSM Automation）`Send-Command` 寫入 CA/token 到 `c:/etc/rancher/rke2/token-file`【推定：RKE2 Windows agent join 流程，细節以 RKE2 官方 Windows 文件為準】 |
| `rke2.exe agent service --add` | user-data 尾段：`c:\bin\rke2.exe agent service --add --service-name rke2-agent --startup-directory "c:\etc\rancher" 【不確定：確切參數以 RKE2 Windows 文件為準】`；服務等待 token 檔案出現後才會 join（RKE2 agent 重試機制【推定】） |
| 節點 Ready＋windows-build 標籤 | 驗證：`kubectl get node -o jsonpath` 檢查 `node.kubernetes.io/windows-build=10.0.20348`（kubelet 自動打標【推定：此標籤由 kubelet 依 OS build 自動設置】） |

## 3. Terraform 變數設計（文件層，不改 hwyuan-infra）

建議 module `hwyuan-infra/modules/windows-node`（設計草案）：

```hcl
variable "windows_ami_id"        { type = string }   # Image Builder 產出 AMI；預設留空由 data source 查 latest base
variable "windows_instance_type" { type = string
  default = "m6i.large" }   # Lab 僅 large 級（xlarge explicit deny）；正式環境可放寬【推定】
variable "rke2_version"          { type = string
  default = "" }            # 與 server 同版；空字串＝跟隨 2.2 版本鎖
variable "server_endpoint"       { type = string }   # https://<ep>:9345
variable "subnet_id"             { type = string }
variable "security_group_id"     { type = string }   # 需含 HNS/VXLAN 所需埠【不確定：Windows CNI 埠需求以 Calico 文件為準， VXLAN 4789/udp＋kube-proxy 等】
variable "windows_build_label"   { type = string
  default = "10.0.20348" }  # 驗證用
```

- Launch Template（`aws_launch_template`）：user_data 為 base64 PowerShell script（模板變數注入 server_endpoint、rke2 下載 URL）；`iam_instance_profile` 用 node-broker 指定的 per-node role（**Lab 不能建 IAM role → 阻塞**，見風险）。
- Image Builder（`aws_imagebuilder_image_pipeline` 等，可選 module）：component 文件放 `hwyuan-infra` 外的 docs 引用，避免本包改檔。

## 4. user-data 流程（PowerShell，伪码）

```
1. (可選，若 AMI 未含 Containers) Enable Containers → Restart
2. 下載 rke2.exe（固定 URL 或 mirror-public 镜像【推定】）→ c:\bin\
3. 寫 c:/etc/rancher/rke2/config.yaml（cni: calico、server、taint、token-file 路徑）
4. 回圈等待 token 檔案（由 SSM Send-Command 外部交付；最多等待 N 分钟【推定：30】）
5. rke2.exe agent service --add
6. 上報狀態（SSM Send-Command 回傳或 CloudWatch【推定】）
```

## 5. 風險與限制

1. **Learner Lab IAM 受限**：不能建 IAM role → per-node instance profile、SSM Send-Command 交付 token 的角色链在 Lab 不可行；Lab 只能用既有 `LabInstanceProfile`＋手動 token 交付驗證流程【未實測】。
2. **xlarge explicit deny**：Windows 節點僅 large 級；Windows workload 記憶體需求較高（每容器 ~數百 MB overhead【推定】），large 級可跑但規模受限。
3. **憑證撤銷**：explicit deny 期間無法建 AMI／執行個體，全部【未實測】。
4. **Image Builder／SSM 在 Lab 可用性**【未實測】（README §3 已列）：若被拒，退路＝官方 base AMI＋纯 user-data 流程。
5. **授權**：Windows Server 授權模式（per-core vs 自帶授權）未定案（README §0），烘焙 AMI 的授權合規需法遵确認【不確定】。
6. **SSM token 交付安全**：token 经 SSM 通道传输，不落 user-data／Git【全域規則】；SSM parameter store 存放時注意加密【推定】。

## 6. 預期實作步驟（每步 ≤4h）

1. （4h）SSM 查官方 Windows 2022 AMI ID＋確認是否預含 Containers（Lab 恢復後，或正式帳號）。
2. （4h）Image Builder pipeline＋component 文件撰寫（Terraform module 草案，僅 docs）。
3. （4h）user-data PowerShell script 完整稿＋RKE2 Windows 官方文件比對。
4. （4h）Launch Template Terraform 草案＋SG 埠需求查証（Calico Windows 文件）。
5. （4h）Lab 實測：建一台 Windows 節點→SSM 交付 token→agent join→Ready＋標籤驗證（阻塞解除后）。

## 7. 驗收方式

1. Image Builder pipeline 成功產出一台 Windows Server 2022 AMI（含 Containers feature，DISM 查詢證據）。
2. Launch Template 经 node-broker 建立執行個體 → SSM token 交付 → `rke2.exe agent service --add` 成功。
3. `kubectl get node <node> -o jsonpath='{.metadata.labels.node\.kubernetes\.io/windows-build}'` 输出 `10.0.20348`。
4. 節點带 `hwyuan.io/os=windows:NoSchedule` taint；Ready 状態。
5. token 未出現在 user-data／Git／任何日誌明文中（grep 驗證）。
