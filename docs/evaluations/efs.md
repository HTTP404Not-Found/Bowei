# 評估：EFS 跨 AZ 共享卷（任務 2.10）

> 版本：v0.1（2026-12-16）｜DoD（tasks.md 第 320–321 行）：EFS CSI 在 Kata 內的可用性與效能；作為「AZ 故障時資料仍可用」的方案選項。
> 狀態標記：【未実測】＝未在環境中驗證；【推定】＝建議值，與實際不符時以實際為準。

## 1. 目的

評估 Amazon EFS（NFS，跨 AZ、高可用）经 EFS CSI driver 挂入 Kata Pod 的可行性与效能，作为「AZ 故障时资料仍可用」的持久化方案选项，与现有节点本地存储／EBS 方案比较。

## 2. 背景事实

- EFS：NFSv4 文件系统，跨多 AZ、按用量计费、无需预置容量；挂载点为 Region 级 DNS【推定：依 AWS 文件之一般认知】。
- EFS CSI driver 支援静态／动态 provisioning；挂载走 NFS 客户端【推定】。
- Kata 内挂载网络文件系统：Kata Pod 的 storage 需经 VM 内 NFS 客户端或 virtiofs 传递；EFS 在 Kata 内的可用性为本评估核心问题【未実測】。
- 效能特性：EFS 为网络文件系统，延迟高于 EBS；适合共享读、一般读写，不适合高 IOPS 数据库【推定】。

## 3. 方案比较表

| 面向 | EBS（现状） | EFS via CSI |
|---|---|---|
| 跨 AZ 可用性 | 否（AZ 级资源） | 是（Region 级，AZ 故障仍可读【推定】） |
| 多 Pod 共享读写 | 否（RWO） | 是（RWX，NFS 语义） |
| Kata 内挂载 | 已验证路径【推定】 | 【未実測】：需确认 VM 内 NFS 挂载与权限 |
| 效能 | 高（块设备） | 中低（网络 FS，延迟较高）【推定】 |
| 成本模型 | 预置 GB·月 | 按用量 GB·月＋无预置【推定】 |
| 隔离风险 | 低 | 中：NFS 挂载需限制 mountOptions，防逃逸到共享文件系统【推定】 |
| 多租户控制 | namespace 级 PV | 需 per-tenant 子目录或 per-tenant 文件系统＋安全组限制【推定】 |

## 4. 建议

- 【推定】将 EFS 定位为「共享／跨 AZ 容灾」选项而非默认存储：
  - 预设持久化仍走 EBS（效能与隔离成熟）。
  - 提供「共享卷」或「跨 AZ 容灾卷」方案选项时，采用 EFS＋CSI，并在条款中载明 NFS 语义（文件锁、延迟）与多租户安全组限制。
- 多租户安全：每个租户 namespace 用独立 EFS access point（root 目录＋UID/GID 映射）或独立文件系统，配合安全组只允许该租户节点挂载【推定】。
- Learner Lab：EFS 建立与 CSI 在 Academy 环境的可行性【未実測】。

## 5. 验证计划（未执行）

1. 在测试节点装 EFS CSI driver，建立测试文件系统与 PVC。
2. 在 Kata Pod 内挂载并跑 fio／dd 量测顺序与随机读写、延迟。
3. 模拟 AZ 故障（或至少验证跨 AZ 挂载点可达性）。
4. 验证多 Pod 并发读写与文件锁行为。
5. 记录与 EBS 的成本对比模型。

## 6. 未验证事项汇总（全部【未実測】）

1. EFS CSI 在 Kata Pod 内的挂载可用性（本评估核心问题）。
2. Kata 内 NFS 效能数据。
3. EFS access point 与多租户隔离的实际配置细节。
4. Learner Lab 是否允许建立 EFS。
5. 成本数字（需实测与用量模型）。

## 7. 结论状态

本文件为评估设计，无实测数据；任务 2.10 标记 `[待実測]`，维持未完成状态，待 §5 验证计划执行后回填。

## 8. 更新（2026-12-16 晚，WORKPKG-OC 對照回填：WORKPKG-CB 跨 AZ E2E 實測）

CB 已完成 EFS CSI 跨 AZ 實測（§5-3 與 §6-1 部分狀態更新；原文保留未改）：

- **實測成功**：EFS `fs-03c0dd792405db57b`＋3 個 mount target（us-west-2a/b/c）、SG `sg-09a06c67c2ab55763`（TCP 2049）；EFS CSI helm 5.0.0（driver v4.0.0）；PVC `efs-cb-test/efs-cb-pvc`→`efs-cb-pv`（RWX/100Gi/Retain）Bound。
- **跨 AZ 驗證（§5-3）→ 已達成**：跨節點跨 AZ 雙向讀寫通過（writer `ip-172-31-0-41`／reader `ip-172-31-38-199`）。
- **仍未實測（§6-1／2 核心）**：Kata Pod 内挂载可用性與 fio／dd 效能——DoD「Kata 内的可用性与效能」未達；動態 provisioning 未測；成本模型未記錄（3 個 mount target 約 $0.08／hr each，推定）。
- **§7 狀態更正**：原文「無實測數據……維持未完成状态」——跨 AZ E2E 部分已有實測；任務 2.10 维持「部分」（矩陣 v11、WORKPKG-MC #8 降等判定不變）。

## 9. 追記：UA14 Kata 內可用性與效能實測（2026-12-16／17；WORKPKG-UA14）

DoD 核心「EFS CSI 在 Kata 內的可用性与效能」（原 §6-1／§6-2）已由 UA14 補測完成：

**方法**：`efs-cb-test` ns 內建 Kata Pod（alpine:3.20）挂既有 `efs-cb-pvc`（→ `efs-cb-pv`，`fs-03c0dd792405db57b`）。因共用 `RuntimeClass/kata` 会排到無 KVM 之 t3.large（實測 Kata VM QMP 拒绝連線、啟動失敗），改自建 `RuntimeClass/kata-ua14-test`（handler `kata-qemu-runtime-rs`）＋nodeSelector 钉住 `ip-172-31-6-23`（m8i.large，有 `/dev/kvm`）→ Pod 成功 Running。**运维發現**：Kata 工作负载必须避开無 KVM 節點，共用 RC 排程需加 nodeSelector 或 taint。

**可用性（§6-1）→ 已實測✅**：
- Kata guest 內挂载类型為 **virtiofs**（非 guest 內 NFS；`/proc/mounts` 無 nfs 條目）；`df` 容量顯示 `8.0E`（virtiofs 不回報真實容量之特性，需載明）。
- 寫入、讀取、讀取既有跨節點檔案（`writer-from-nodeA.txt`）全數成功。

**效能（§6-2）→ 已實測**（同 PVC、同量測脚本，Kata vs runc 對照組）：

| 量測項 | Kata（m8i.large） | runc 基線 | 備註 |
|---|---|---|---|
| 順序寫 256M（dd conv=fsync） | 2.07s／**123.6 MB/s** | 2.10s／121.7 MB/s | 相當 |
| 順序讀 256M | **1.5 GB/s** | 8.0 GB/s | runc 側為 page-cache 命中，非純 EFS 頻寬 |
| 4K×2000 seek 寫 | **41.3 MB/s** | — | 僅 Kata 側 |
| 20×dd 4K fsync | **1150 ms**（≈57.5ms/次） | 1679 ms | host 端計時，含 kubectl exec 往返開銷 |
| 100×建檔＋sync | **3218 ms**（≈32ms/次） | 2296 ms | 同上限制 |

**跨 runtime RWX 共享 → 已實測✅**：Kata Pod 写入標記檔（`/data/ua14-cross-pod.txt`）後，runc Pod 直接讀到同一內容 → 同一 EFS PV 在 kata 與 runc runtime 間共享可行（runc 側挂载為 nfs4 vers=4.1）。

**清理**：測試 Pod×2、`RuntimeClass/kata-ua14-test`、EFS 上全部 UA14 測試檔已删除；既有 `writer-from-nodeA.txt`／`reader-from-nodeB.txt` 保留。

**仍未實測**：動態 provisioning（既有 PV 為静态）、成本模型（3 mount target 約 $0.08/hr each，推定）、AZ 故障模擬（Lab 無法終止 AZ）。延遲數據含 exec 往返開銷，為上限估计。

**判定**：DoD 核心「Kata 內可用性與效能」**已達成**（可用：virtiofs 正常读写；效能：順序寫與 runc 相当、fsync 延遲同数量級）；本工作包不改 STATUS-MATRIX.md，矩陣判定由 owner 依本節證據更新。

## 10. 補記：BG4 動態 provisioning 實測與缺口收尾（2026-12-17；WORKPKG-BG4）

BG4 就 §9 三項「仍未實測」之①（動態 provisioning）完成實測補關，並核查②③（原文保留未改）：

**動態 provisioning 實測（driver v4.0.0，image 實查 `aws-efs-csi-driver:v4.0.0`）→ 已補關 ✅**：

| 模式 | SC parameters | 結果 |
|---|---|---|
| A．新建檔案系統 | 僅 provisioner、無 parameters | ❌ `InvalidArgument: Failed to resolve filesystem Id — one of fileSystemId, fileSystemIdConfigRef, or fileSystemIdSecretRef must be specified`（provisioner `filesystem_id_finder.go:23`）→ driver v4 已移除「新建 FS」模式 |
| B．引用既有 FS（無 provisioningMode） | 僅 `fileSystemId` | ❌ `Missing provisioningMode parameter` |
| C．引用既有 FS＋Access Point | `fileSystemId`＋`provisioningMode: efs-ap`＋`directoryPerms: "700"` | ✅ **~76s ProvisioningSucceeded**，PVC Bound；driver 於 `fs-03c0dd792405db57b` 建立 AP `fsap-0d26f26e0f0e9d3a2`（PosixUser uid/gid 50000、rootDir `/pvc-7bdce958-…`） |

- **清理鏈驗證**：刪 PVC（reclaimPolicy=Delete）→PV 自動刪除→AP 自動刪除（`describe-access-points`→`[]`）；測試 SC／PVC／PV／AP 零殘留（2026-12-17 複驗）。
- **IAM 層（simulate-principal-policy，LabRole）**：`efs:CreateFileSystem/CreateMountTarget/DeleteFileSystem/DeleteMountTarget/DescribeFileSystems/DescribeMountTargets` 全 **explicitDeny**（Org SCP，`AllowedByOrganizations=false`）→模式 A 雙重被封（driver v4＋SCP）；資料面 `elasticfilesystem:ClientMount/ClientWrite/ClientRootAccess` allowed；`CreateAccessPoint/DeleteAccessPoint` 實測可用（模式 C 成功即證）。
- **結論**：動態 provisioning 在本 Lab **可行**——限「引用既有 FS＋AP 模式」；新建 FS 模式 Lab 不可行（driver 架構限制＋SCP）。靜態 PV（§8／§9）與 AP 模式 SC 皆為支援路徑。

**成本模型（§9-2）→ 仍【推定】，API 無從驗證**：`aws pricing get-products` 回 `AccessDeniedException`（本 Lab 角色 voclabs 無 `pricing:GetProducts` 許可）→無法經官方 API 取價。CB 推定（3 mount target 約 $0.08/hr each）保留【推定】；FS 存储用量實測 18,432 bytes（KB 級，2026-12-17 複驗）→存储成本趨近 0【推定】。建議 owner 對公開定價頁核實 mount target 計費。

**AZ 故障模擬（§9-3）→ Lab 不可行，代理證據既有**：Lab 無法終止 AZ；刪單一 mount target 會擾動共享基礎設施（且 LabRole 對 `DeleteMountTarget` 為 SCP explicitDeny）→BG4 未做破壞性測試。代理證據：§8 跨 AZ E2E（AZ-a 寫→AZ-c 讀）＋3 mount target 跨 3 AZ 全 available（2026-12-17 實查）＋EFS Region 級架構。真 AZ 故障模擬屬 owner／付費環境事項。

**判定**：§9 三項「仍未實測」——動態 provisioning 已實測補關（模式 C 可行／模式 A Lab 被封）、成本模型維持【推定】（API 遭拒，載明）、AZ 故障模擬有代理證據（真模擬屬 owner）。2.10 DoD 核心各項（Kata 可用性＋效能＋跨 runtime RWX＋「AZ 故障時資料仍可用」方案選項評估）均已具實測或代理證據；**建議矩陣整合者評估將 2.10 由「部分」升為「完成」**（本節不改 STATUS-MATRIX.md）。詳見 `docs/WORKPKG-BG4.md`。
