# 工作包 KH：2.13–2.16 Windows 系列可行性再評估（ECR 可 push 後）＋WORKPKG-KH.md

> 產生日期：2026-12-16（Asia/Taipei）。依據：`STATUS-MATRIX.md` 2.13–2.16 列、`docs/WORKPKG-BO.md`、`docs/evaluations/windows-{image-import,launch-template,ecr-pull}.md`、`docs/windows/2.1{3,4,6}-*.md`。
> 範圍聲明：本包僅新增本檔；**未修改任何其他檔案**；未刪除或搬移任何檔案；未寫入任何金鑰（ECR token 僅於程序變數內使用，不落檔、不入 Git）。
> 環境：`AWS_PROFILE=hwyuan`（Learner Lab，account 175827184138，us-west-2）；Lab 集群 5 節點 Ready（v1.37.3+rke2r1，全 linux/amd64，無 Windows 節點）。
> 方法聲明：本包為**真實 Lab 實作測試**（非純文件評估）——所有結論均有 aws CLI／docker／registry API 實測證據；同一步驟失敗 3 次即停手規則已遵守（crane 失敗 2 次後改用替代路徑，未第 3 次重試）。

## 一、結論摘要

| 任務 | 再評估結論 | 一句話理由 |
|---|---|---|
| **2.13 Windows 映像匯入** | ✅ **可在 Lab 實作——且本包已完成實作** | servercore＋nanoserver 已實際從 MCR 匯入 ECR `mirror-public/`，digest 完整保留；且 MCR 現行 ltsc2022 映像**已無 foreign layer**，BO 包的 repackage 設計可簡化 |
| **2.14 Launch Template 與 AMI** | ⚠️ **部分可實作，完整 DoD 遭 IAM 阻塞** | Launch Template 建立與 EC2 啟動（含 Windows AMI）權限实测存在（DryRun 通過）；但 Image Builder、IAM role 建立均 AccessDenied → AMI 烘焙與 SSM token 交付不可行 |
| **2.15 Calico on Windows**（範圍外，附帶確認） | ❌ 狀態不變 | 無 Windows 節點＋集群為 canal；本包未測 |
| **2.16 Windows ECR 拉取** | ⚠️ **機制層全數就緒，Windows 端驗證仍阻塞** | ECR push/pull 实測通過、token 12h 实測確認、方案 A 上游 Windows 二進位**確認存在**、LabRole 已含 ECR 唯讀；缺的是 Windows 節點本体（依赖 2.14） |

**總判定：2.13 是三者中唯一可在 Lab 完整実作且本包已做畢的一项；2.16 万事俱备只欠 Windows 节点；2.14 被 IAM 挡死在 AMI／role 环节。**

## 二、实测證據（2026-12-16，全部可重現）

### 2.1 ECR 數據面（push／pull）已解凍

| # | 動作 | 結果 |
|---|---|---|
| E1 | `aws ecr describe-repositories`（us-west-2） | ✅ 10 個既有 repo 可讀 |
| E2 | `aws ecr create-repository platform-helpers/kh-probe` | ✅ 建立成功（push 權限存在） |
| E3 | `docker login`＋`docker push`（alpine 3.45MB→kh-probe:latest） | ✅ Login Succeeded、Pushed |
| E4 | `docker pull` kh-probe:latest | ✅ 拉取成功 |
| E5 | `aws ecr get-authorization-token` expiresAt − now | ✅ **精確 12.00 小時**（BO 包【推定】→【实測】） |

**重要地物理解发现（踩坑記錄）**：本帳號 ECR 端點為 **us-west-2**，非 us-east-1。用 us-east-1 端點時 `get-authorization-token` 回傳的 token 在 registry API 層被判 `DENIED: Your Authorization Token is invalid.`（HTTP 400）——token 為區域綁定。BO／W 包文件若未標明 region，後續 agent 會重踩。

### 2.2 MCR 與 Windows 映像結構（2.13 前置不確定項解清）

| # | 動作 | 結果 |
|---|---|---|
| E6 | `curl https://mcr.microsoft.com/v2/` | ✅ 200（MCR 可達） |
| E7 | `windows/servercore:ltsc2022` manifest list | ✅ amd64/windows，os.version `10.0.20348.6019`，digest `sha256:0b20e2a6…` |
| E8 | servercore amd64 manifest 層檢查 | ✅ **2 層均為普通 `application/vnd.docker.image.rootfs.diff.tar.gzip`（1,448MB＋753MB），無 foreign layer** |
| E9 | `windows/nanoserver:ltsc2022` manifest | ✅ 单层普通 gzip（122.8MB），無 foreign layer |

**結論：BO 包 2.13 设计的「foreign layer repackage」在现行 MCR ltsc2022 映像上已無必要**（Microsoft 已改为完整layer直供）。`crane cp`／docker pull-push／blob 级复制三种路徑皆可直接使用，无需自写转换逻辑。

### 2.3 2.13 實際 Lab 實作（本包完成項）

| # | 動作 | 結果 |
|---|---|---|
| E10 | 建 ECR repo `mirror-public/windows/nanoserver`＋`docker pull --platform windows/amd64`＋push | ✅ **nanoserver:ltsc2022 匯入成功**，ECR 內 digest `sha256:c977d401…`（與來源一致），122,797,810 bytes |
| E11 | servercore：`docker pull --platform windows/amd64` | ❌ Linux docker daemon 解包失敗（`failed to extract layer … Program Files (x86) … no such file or directory`，overlayfs 无法承载 Windows NTFS 路径）——**工具限制，非权限问题** |
| E12 | crane v0.20.6／v0.19.1 `crane cp` | ❌ 皆 SIGSEGV（本主机 Go runtime 环境问题，2 次后依规则停手） |
| E13 | `ctr images pull`（containerd socket） | ❌ 无 root、socket permission denied（放弃） |
| E14 | **Python registry API blob 级复制**（MCR 匿名拉 blob → ECR bearer-token 上传 → 原始位元組 PUT manifest） | ✅ **servercore:ltsc2022 匯入成功**：3 blobs（config＋2 層，共 2.2GB）全数上传；ECR 內 manifest digest `sha256:0b20e2a6…` **與來源完全一致**（注意：必須推原始位元組，`json.dumps` 重序列化會改变 digest——第一次尝试即因此产生 `53aad020…` 差异，重推原始位元组后修正） |
| E15 | `aws ecr describe-images` 两 repo 最終驗證 | ✅ servercore 2,201,041,137 bytes／nanoserver 122,797,810 bytes，皆带 ltsc2022 tag |

**2.13 DoD 對照**：「image-importer 可把 MCR 的 Windows Server 2022 映像（servercore、nanoserver）匯入 `mirror-public/`；處理 Windows 映像的層與 manifest 特性」——
- 匯入 servercore＋nanoserver：✅ 已実作完成（E10、E14、E15）
- 處理層與 manifest 特性：✅ 实測確認現行映像無 foreign layer，manifest（含 manifest list 與 os.version `10.0.20348.6019`）完整保留
- 残留缺口：image-importer **operator 本體**（`hwyuan-operators/image-importer/`，crane-based，`paths.py` 已支援 `windows/amd64`）未部署到集群、其 Pod 內 crane 行为未验证（本主机 SIGSEGV 未必在 Pod 重現）；Windows containerd 實際拉取运行未验证（無 Windows 節點，属 2.14/2.21 范围）

### 2.4 2.14 權限邊界實測

| # | 動作 | 結果 |
|---|---|---|
| E16 | `aws iam create-role kh-probe-deny-test` | ❌ **AccessDenied**（no identity-based policy allows iam:CreateRole）→ 建不了 instance profile／per-tenant role |
| E17 | `aws imagebuilder list-workflows` | ❌ **AccessDenied** → Image Builder AMI 烘焙不可行 |
| E18 | `aws ec2 create-launch-template --dry-run` | ✅ **DryRunOperation（请求would succeed）→ Launch Template 建立权限存在** |
| E19 | `aws ec2 run-instances --dry-run`（真实 Windows Server 2022 base AMI `ami-0d26c1da6f8036179`＋t3.small） | ✅ DryRunOperation → **EC2 启动（含 Windows AMI）权限存在**（授权模式为另问题，见未解决事项） |
| E20 | `describe-images` Windows_Server-2022* | ✅ 377 个 AMI 可讀 |
| E21 | `LabInstanceProfile` | ✅ 存在，绑定 `LabRole`；LabRole 挂载 `AmazonSSMManagedInstanceCore`＋`AmazonEC2ContainerRegistryReadOnly`＋EKS worker/cluster policies |

**2.14 判定**：LT 本体＋EC2 启动可在 Lab 做（E18、E19），但完整 DoD 的 Image Builder 烘焙 AMI（E17 ❌）与 IAM role／SSM token 交付（E16 ❌）被挡。可行替代路徑：跳过 Image Builder，直接用公開 Windows 2022 base AMI＋Launch Template＋既有 `LabInstanceProfile`（含 SSM core）啟動節點——但需先拍板授權模式與 Lab 費用（見五-3）。

### 2.5 2.16 機制層實測

| # | 動作 | 結果 |
|---|---|---|
| E22 | ECR push／pull | ✅（E3、E4）——BO 包「Lab ECR push 冻結」阻塞**已解除** |
| E23 | token 有效期 | ✅ 12.00h 实測（E5）→ 6h 轮替缓冲合理【推定→实測】 |
| E24 | 上游 credential-provider Windows 二进位查證 | ✅ **awslabs/amazon-ecr-credential-helper v0.13.0 官方发布 `windows-amd64/docker-credential-ecr-login.exe`**（S3 release bucket `amazon-ecr-credential-helper-releases.s3.us-east-2.amazonaws.com/0.13.0/windows-amd64/`；GitHub releases 本身无 assets，需从 release notes 的 S3 連結取）→ **方案 A 出局假设推翻，方案 A 可行、无需自行交叉编译** |
| E25 | 集群节点 ECR 拉取 | ✅ `hwyuan-portal` backend／frontend Pod 正由私有 ECR（digest 引用）运行中；ns 内已有 `ecr-pull` dockerconfigjson secret（133min 前建） |
| E26 | LabRole 权限 | ✅ 含 `AmazonEC2ContainerRegistryReadOnly` → **节点级 ECR 拉取权限已存在**（Linux 节点实证；未来 Windows 节点若用同一 profile 则同理【推定】） |

**2.16 判定**：DoD 两条（「Windows 版 ecr-credential-provider 可用」或「控制器 6h 轮替 imagePullSecret」；「私有 ECR 映像可拉」）——
- 私有 ECR 映像可拉：✅ Linux 侧已实证（E25）；Windows 侧待节点
- 方案 A：二进位存在已确认（E24），但 Windows kubelet 上执行未测（無节点）
- 方案 B：CronJob 设计完备（BO 包），未部署；per-tenant ECR role 仍被 E16 挡（但 Lab 单账号下 LabRole 已可覆盖拉取，per-tenant 隔离属永久帐号环境需求）

## 三、對 BO 包（WORKPKG-BO.md）设计的修正項

1. **2.13 repackage 設計可降級為備選**：现行 MCR ltsc2022 无 foreign layer（E8、E9），直接复制即可；repackage 逻辑仅在未来 Microsoft 改回 foreign layer 时才需要。
2. **2.13 工具链选型修正**：BO 包以 crane 为匯入主力——本主机 crane SIGSEGV（E12）、Linux docker 对 servercore 解包失败（E11）；**可靠路徑为 blob 级 registry API 复制（E14）或集群 Pod 内 crane（待验证）**。image-importer operator 若要支援 Windows 匯入，建议加 blob-level fallback。
3. **Region 標明**：所有 ECR 操作必须 `--region us-west-2`（E 段踩坑记录）。
4. **2.16 方案决策树更新**：README §5「先查方案 A 二进位，不存在即采方案 B」——查证结果为**存在**（E24），故方案 A 重新成为首选候选；方案 B 保留为退路（两者不互斥：A 用于节点 kubelet、B 用于无 instance-profile 凭据的场景）。
5. **2.14 阻塞描述更新**：「Lab 不能建 IAM role」仍成立（E16），但「完全不能建 EC2 资源」不成立——LT 与 RunInstances 权限存在（E18、E19），Image Builder 被拒（E17）。

## 四、本包产生的资源（留存登记）

| 资源 | Region | 用途 | 处置建议 |
|---|---|---|---|
| ECR `mirror-public/windows/servercore:ltsc2022` | us-west-2 | 2.13 实作成果（2.2GB） | **保留**（2.19／2.21 依赖） |
| ECR `mirror-public/windows/nanoserver:ltsc2022` | us-west-2 | 2.13 实作成果（122.8MB） | **保留**（同上） |
| ECR `platform-helpers/kh-probe:latest` | us-west-2 | push 探针（alpine，3.45MB） | 可留可清（清理属删除动作，本包未做） |
| `/tmp/crane`、`/tmp/crane-v0.19.1` | 本机 | crane 探针二进制 | 暂存 scratch，可随环境清理 |

未修改集群任何资源（仅 kubectl 只读查询）。

## 五、未解决事项（移交后续）

1. **image-importer operator 集群部署与 Pod 内 crane 验证**【未執行】：operator 代码在 `hwyuan-operators/image-importer/`（crane-based、paths.py 支援 windows/amd64），但集群无部署；本主机 crane SIGSEGV 是否在 Pod 内重现需实测。若重现，建议 operator 加 blob-level 复制 fallback（本包 E14 脚本可作参考实现，存于 scratch）。
2. **Windows 节点仍缺**：2.14 完整 DoD（Image Builder AMI、SSM token、rke2.exe agent 注册、节点 Ready 带 `windows-build=10.0.20348`）与 2.15／2.16 Windows 端、2.19–2.21 全被此阻塞。替代路徑（E19：直接 LT＋公开 AMI＋LabInstanceProfile 启动）权限上可行，但——
3. **授权模式未拍板**（README §0 遗留）：Windows Server per-core 授权 vs 自带授权；Lab 启动 Windows 实例的许可与费用影响需决策者确认，本包未启动任何实例（仅 DryRun）。
4. **per-tenant ECR 隔离**：Lab 单账号下 LabRole 全域 ECR 唯读（E26），无租户隔离；隔离需永久帐号环境建 per-tenant role（E16 证明 Lab 不可建）。
5. **MCR `iis:ltsc2022` tag**：manifest list 查询回传非预期结构（无 `manifests` 键），可能 tag 不存在或需不同 Accept；2.21 五映像测试矩阵前需先实查确认 tag。
6. **ECR pull secret 轮替**（结案报告 v5 遗留 #4）：`hwyuan-portal/ecr-pull` secret 为手工建立，12h token 过期后需刷新或改 IRSA（Lab 不可建 role→IRSA 不可行）；方案 B 轮替控制器（BO 包设计）仍未部署。
7. **xlarge explicit deny 与其他 Lab SCP 边界**：本包未测（与 2.13–2.16 无直接关联，维持既有记录）。

## 六、验收 self-check

1. **WORKPKG-KH.md 已产出**：✅ 本档（结论／证据／BO 修正／资源登记／未解决事项六节）。
2. **2.13–2.16 每项有再评估结论**：✅ 第一节表格＋第二节 E1–E26 证据。
3. **实作为主、非纯文件**：✅ 2.13 两映像已实际汇入 ECR 并验证（E10、E14、E15）；push／pull／token／IAM／LT／ImageBuilder 均实測。
4. **范围限制**：✅ 仅新增本档；未改 STATUS-MATRIX、docs/windows/、hwyuan-* 任何 repo；未删除或搬移任何档案。
5. **无金钥**：✅ 本档无 token／密码明文；ECR 登录密码仅存在于程序变量（已即用即弃）。
6. **失败 3 次停手规则**：✅ crane 失败 2 次（v0.20.6、v0.19.1）后改用 Python blob 复制，未重试第 3 次；docker servercore 解包失败 1 次后改道。
7. **不确定标记**：✅ 未实测项一律标【未執行】／【推定】。
