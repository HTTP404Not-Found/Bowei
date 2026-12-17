# WORKPKG-BG4｜1.11／2.10 殘缺清查＋收尾（2026-12-17）

> 範圍：STATUS-MATRIX 1.11（三台工作節點真 EC2，矩陣第 84 行）、2.10（EFS 跨 AZ 共享卷評估，矩陣第 172 行）。
> 環境：KUBECONFIG=`lab/kubeconfig.yaml`（RKE2 v1.37.3+rke2r1，5 節點全 Ready）；AWS_PROFILE=hwyuan（voclabs 角色），us-west-2。
> 原則：不改 STATUS-MATRIX.md（升等僅以建議呈現）；不刪不搬既有檔；測試产物即測即清；【推定】／【未實測】如實標記；不寫入任何憑證。
> 本套件**未對集群／AWS 做任何常設變更**；唯一寫入物為兩組臨時探測資源（SC＋PVC），全數刪除並複驗（§5）。

## 0. TL;DR

- **1.11 維持「部分」**：UA3 已實測部分成立（4 worker Ready、IMDSv2 required 5/5、`/dev/kvm` 實測），但三大缺口（shared-a/b/c ASG 程式碼＋apply、hop limit、attestor 標記）全屬 owner／infra 裁決——本套件另發現**兩處文件與 reality 不符**（hop 記載、attestor「未部署」），並給出逐項缺口表與 owner 行動清單（§1）。
- **2.10 核心 DoD 已達成**（UA14 §9：Kata 可用性＋效能＋跨 runtime RWX）；本套件**實測補關「動態 provisioning」缺口**：AP 模式（引用既有 FS）在 Lab **可行**（76 秒 ProvisioningSucceeded＋清理鏈全驗證），新建 FS 模式在 Lab **雙重被封**（driver v4 架構限制＋Org SCP explicitDeny）。
- **建議**：2.10「部分」→「完成」（§3）；1.11 維持「部分」（MX 裁決不变）。

## 1. 1.11 逐項缺口清查（DoD 原文 tasks.md:126–127 × live 實測 2026-12-17）

DoD：Terraform 建 `shared-a`／`shared-b`／`shared-c` 三 ASG（各綁一 AZ，1／1／3＋`ignore_changes`）＋Launch Template〈介面定義 13〉；三台 EC2 實際運作；節點內 `/dev/kvm`；IMDSv2 required、hop limit 1；三台皆由 node-attestor 標記 `pool=shared`。

| # | DoD 項 | live 狀態 | 證據 | 缺口歸屬 |
|---|---|---|---|---|
| 1 | shared-a/b/c 三 ASG（1/1/3＋ignore_changes） | ❌ 缺 | grep 全 `hwyuan-infra` 樹：`shared-a/b/c` 0 命中、`ignore_changes` 0 命中 | infra／owner（程式碼未寫） |
| 2 | Launch Template〈介面定義 13〉 | ❌ 缺（共享池） | 專屬池三 LT 已存在（UA3 §5：`lt-0a607f9d8f7fd8899` 等）；共享池 LT 無 | infra／owner |
| 3 | 三台 EC2 實際運作 | ◐ 形狀不符 | 4 worker 全 Ready（3×t3.large＋1×m8i.large），其中 worker-1/2/3 恰每 AZ 一台；但**全人工啟動**（`aws:autoscaling:groupName` tag 0 命中；providerID `rke2://`） | 既有節點可用；DoD 形狀需 ASG 生成 |
| 4 | 節點內 `/dev/kvm` | ◐ 4 分之 1 | 僅 `ip-172-31-6-23`（m8i.large）實測有（UA3 §4）；t3.large 不支援巢狀虛擬化 | owner（機型裁決） |
| 5 | IMDSv2 required | ✅ 5/5 | `HttpTokens=required`（describe-instances 實測，5 台全掛 `LabInstanceProfile`） | — |
| 6 | hop limit 1 | ❌ 全 5 台＝2 | `HttpPutResponseHopLimit=2`（live 實測）——**與 UA3 §4「4 worker＋KVM＝1」記載不符，以 live 為準**（§1.1） | owner 裁決 |
| 7 | 三台皆由 node-attestor 標 `pool=shared` | ❌ 未達 | 4 worker 有 `pool=shared` 标签但**非 attestor 產生**（attestor 實測 5/5 拒絕，§1.2） | infra／owner |

### 1.1 hop limit 文件矛盾＋承重分析

- UA3 §4 記載「4 worker＋KVM＝1（DoD）、控制＝2（偏差）」；live 實測（2026-12-17，5 -instance）**全 5 台 hop＝2**。本套件以 live 為準；UA3 記載與現況不符（成因未查：可能節點重建或記載誤值）。
- **hop＝2 是承重設定**：efs-csi-controller、cluster-autoscaler、ALB controller 皆無靜態 AWS 憑證 env→仰賴節點 IMDS（pod→IMDS 需 hop≥2）。若把 worker 降為 hop＝1，會斷掉 CA（跑在 worker-1）與 EFS CSI 的 AWS API 路徑。
- 介面定義 13 规定 hop＝1（設計 presuppose IRSA）；但 IRSA（1.2a）已實測「Lab 不可行」→ **hop＝1 與 IRSA 是同一套裁決**：要嘛接受 hop＝2 為 Lab 偏差（載明文件），要嘛先給 IMDS 依賴元件靜態憑證（ebs-csi-controller 的 secret-ref 模式即現成例）再降 hop。BG4 未擅自改 live hop（共享集群風險）。

### 1.2 node-attestor 現況（更正「未部署」舊記載）

- **已部署且運行中**（UA3／MX／runbook v1.2 所述「未部署」已過時）：static/mirror pod `node-attestor-ip-172-31-8-178` 於控制節點常駐（起 2026-12-17T05:41:54Z；WORKPKG-W2「0.28 ✅ 真實部署」記載正確）。
- **但全數拒絕**：日誌每 60s 一輪，5 節點全 `critical/invalid-provider-id`——providerID `rke2://ip-172-31-…` 不符 `aws:///<zone>/<instance-id>`；告警每輪送 SNS `node-attestor-alerts`。**未施加 startup taint、未寫任何 attestation 标签**（live：4 worker 有 `pool=shared`、無 `attestation…/status` 标签）。
- **因果鏈**：attestor 通過需 (a) providerID `aws://…`（需 external CCM——架構 v0.4 之 `cloud-provider-name: external`，Lab 未部署）＋(b) 節點屬 ASG／LT 或登錄表（S3 `hwyuan-node-broker/registrations.json`）＋(c) AMI／tag 比對。現有人工節點三者皆不成立→ **DoD 第 7 項须待「共享池 ASG 程式碼＋apply＋external CCM」後才可能達成**。
- runbook `attestor-reject-node.md` v1.2（2026-12-16）「Lab 未部署 node-attestor」屬時序差（attestor 2026-12-17 上線）；建議 owner 回填，本套件不改他包 runbook。

### 1.3 Owner 行動清單（1.11 殘餘，皆非 BG4 可解）

1. 依介面定義 13 撰寫 shared-a/b/c ASG＋LT Terraform（spec 含三處 `[待確認]`：機型 `m8i.xlarge`、根磁碟大小（依 1.11a）、max 值；BG4 不代寫，避免臆造未定參數，且 MX 裁決此屬 hwyuan-infra／owner）。
2. hop limit 配套裁決（IRSA 不可行→載明 hop＝2 偏差，或先遷移靜態憑證再降 hop＝1）。
3. 是否部署 external CCM（`aws://` providerID 之前提，attestor 通過之必要條件）。
4. worker 機型裁決（t3.large 無巢狀虛擬化；共享池若需 KVM→m8i 家族，有成本效應）。
5. 回填 runbook 之 attestor 部署狀態。

## 2. 2.10 逐項缺口清查（DoD 原文 tasks.md:320–321 × UA14 §9 × BG4 實測）

DoD：EFS CSI 在 Kata 內的可用性與效能；作為「AZ 故障時資料仍可用」的方案選項。

| # | DoD／評估項 | 狀態 | 證據 |
|---|---|---|---|
| 1 | Kata 內可用性 | ✅ 實測 | UA14 §9：`kata-ua14-test` RC＋virtiofs 挂载，读写成功 |
| 2 | Kata 內效能 | ✅ 實測 | UA14 §9 表：順序寫 123.6 MB/s≈runc、fsync 同数量級 |
| 3 | 跨 runtime RWX 共享 | ✅ 實測 | UA14 §9：Kata 寫→runc 讀同一檔 |
| 4 | 動態 provisioning（方案完整性） | ✅ **BG4 實測補關** | §2.1；詳 `docs/evaluations/efs.md` §10 |
| 5 | 成本模型 | ◐【推定】，API 無從驗證 | §2.2 |
| 6 | AZ 故障時資料仍可用（方案選項） | ◐ 代理證據 | §2.3（真模擬 Lab 不可行） |

### 2.1 動態 provisioning 實測（本套件新測；driver v4.0.0，image 實查 `aws-efs-csi-driver:v4.0.0`）

| 模式 | SC parameters | 結果 |
|---|---|---|
| A．新建 FS | 僅 provisioner、無 parameters | ❌ `InvalidArgument: Failed to resolve filesystem Id — one of fileSystemId, fileSystemIdConfigRef, or fileSystemIdSecretRef must be specified`（`filesystem_id_finder.go:23`）→ **driver v4 已移除「新建檔案系統」模式** |
| B．引用既有 FS（無 provisioningMode） | 僅 `fileSystemId` | ❌ `Missing provisioningMode parameter` |
| C．引用既有 FS＋Access Point | `fileSystemId`＋`provisioningMode: efs-ap`＋`directoryPerms: "700"` | ✅ **~76s ProvisioningSucceeded**，PVC Bound；driver 於 `fs-03c0dd792405db57b` 建立 AP `fsap-0d26f26e0f0e9d3a2`（PosixUser uid/gid 50000、rootDir `/pvc-7bdce958-…`） |

- **清理鏈驗證**：刪 PVC（reclaimPolicy=Delete）→PV 自動刪除→AP 自動刪除（`describe-access-points`→`[]`，2026-12-17 複驗 0 殘留）。
- **IAM 層（simulate-principal-policy，LabRole）**：`efs:CreateFileSystem/CreateMountTarget/DeleteFileSystem/DeleteMountTarget/DescribeFileSystems/DescribeMountTargets` 全 **explicitDeny**（Org SCP，`AllowedByOrganizations=false`）→模式 A 雙重被封（driver v4＋SCP）；資料面 `elasticfilesystem:ClientMount/ClientWrite/ClientRootAccess` allowed；`CreateAccessPoint/DeleteAccessPoint` 實測可用（模式 C 成功即證）。
- **結論**：動態 provisioning 在本 Lab **可行**——限「引用既有 FS＋AP 模式」；新建 FS 模式 Lab 不可行。靜態 PV（CB／UA14）與 AP 模式 SC 皆為支援路徑。UA14 §9 列之「動態 provisioning 未實測」缺口就此補關。

### 2.2 成本模型（§9 缺口②）

- `aws pricing get-products`→`AccessDeniedException`（voclabs 角色無 `pricing:GetProducts`）→**官方 API 無從驗證定價**。
- CB 推定（3 mount target 約 $0.08/hr each）保留【推定】；FS 存储用量實測 18,432 bytes（KB 級，2026-12-17 複驗）→存储成本趨近 0【推定】。mount target 是否另計費無法於 Lab 內查證→建議 owner 對公開定價頁核實。此項非 DoD 明文要求，不阻礙升等。

### 2.3 AZ 故障模擬（§9 缺口③）

- Lab 無法終止 AZ；刪單一 mount target 會擾動共享基礎設施（且 LabRole 對 `DeleteMountTarget` 為 SCP explicitDeny）→BG4 不做破壞性測試。
- 代理證據已足：CB §8 跨 AZ E2E（AZ-a 節點寫→AZ-c 節點讀）＋3 mount target 跨 3 AZ 全 available（2026-12-17 實查）＋EFS Region 級架構（資料跨 AZ 備援）。真 AZ 故障模擬屬 owner／付費環境事項。

## 3. 升等建議（供矩陣整合者；本套件不改 STATUS-MATRIX.md）

- **2.10：「部分」→「完成」建議**。理由：DoD 核心兩項（Kata 可用性＋效能）已實測✅（UA14 §9）；「AZ 故障時資料仍可用」方案選項評估證據齊（跨 AZ E2E＋3 MT＋動態 provisioning 補關）；殘餘二項（成本模型【推定】、真 AZ 模擬）為 Lab 環境限制而非評估缺口，且已載明。矩陣證據欄可附：`docs/evaluations/efs.md` §10（BG4 動態 provisioning 實測）。
- **1.11：維持「部分」**。理由：MX 裁決不变——三大缺口（ASG 程式碼＋apply、hop、attestor 標記）全屬 hwyuan-infra／gitops／owner 裁決；本套件提供逐項缺口表（§1）與 owner 行動清單（§1.3），並更正兩處文件與 reality 之不符（§1.1 hop、§1.2 attestor）。

## 4. 變更檔案

- 新增：`docs/WORKPKG-BG4.md`（本檔）。
- 追加：`docs/evaluations/efs.md` §10（BG4 動態 provisioning 實測與缺口收尾；原文 §1–§9 未改）。
- 未改：STATUS-MATRIX.md、tasks.md、architecture.md、runbook、terraform、集群／AWS 任何常設配置。

## 5. 驗證（即測即清，零殘留）

- 探測資源清理並複驗（2026-12-17）：PVC `bg4-dyn-probe`／`bg4-dyn-probe2`／`bg4-ap-probe` 已刪；SC `bg4-dyn-sc`／`bg4-ap-sc` 已刪；PV 隨 Delete 政策自動刪除；EFS AP `fsap-0d26f26e0f0e9d3a2` 隨 PVC 刪除自動清除（`describe-access-points`→0）；`/tmp/bg4-*.yaml` 全數刪除。
- `kubectl get pvc,sc -A | grep bg4`→0 命中；`kubectl get pv` 無 bg4／Available 殘留。
- 既有資源未觸碰：`efs-cb-pv`／`efs-cb-pvc`、`efs-cb-sc`、3 個 mount target、全部集群工作負載（本套件僅唯讀＋臨時探測）。
- 所有實測數據來自 2026-12-17 live 指令（kubectl／aws CLI／IAM simulate）；推定值皆已標【推定】。

## 6. 殘餘與交接

- 1.11 之 owner 行動五項（§1.3）——屬 infra／owner，非本套件範圍。
- 2.10 升等建議（§3）——待矩陣整合者／owner 採納。
- 成本模型公開定價核實——owner（pricing API 遭拒）。
