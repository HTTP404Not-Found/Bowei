# 工作包 LM：1.13b② 相容性矩陣回填＋1.13c `enable_annotations` 白名單註記

- 日期：2026-12-16（Asia/Taipei）
- 執行者：WORKPKG-LM sub-agent
- 範圍：承接 `docs/WORKPKG-JU.md` §四.1（原建議包名 JK）之純文書工作——(1) 把 `plan/docs/project-brief.md`〈映像相容性矩陣〉中 1.13b 相關的 `[待實測]` 替換為 FR／HZ 實測結果；(2) 1.13c① `enable_annotations` 白名單註記落地；(3) 本檔。
- 產物與檔案變更：
  - **新增**：`docs/WORKPKG-LM.md`（本檔）
  - **修改（回填，上層已授權）**：`plan/docs/project-brief.md`——7 處（矩陣回填註記 1 處＋矩陣列 6 列）；JU 明言此回填需上層授權，本包即該授權之執行
  - **修改（註記追加，僅增不刪）**：`hwyuan-gitops/STATUS.md` §1.17a——補 IW 實測結果一句＋`enable_annotations` 白名單註記一條
  - **未改**：`STATUS-MATRIX.md`（依 JU 分工「矩陣檔由上層統一更新」；升列建議文字見 §三，供上層套用）
- 證據來源：`docs/WORKPKG-FR.md` §2.4／§2.6、`docs/WORKPKG-HZ.md` §2.2–2.3、`hwyuan-gitops/docs/WORKPKG-IW.md`、`docs/WORKPKG-AV.md`（runtime-rs 源碼查證）、`docs/WORKPKG-JU.md`

## 一、結論

1. **1.13b② 回填完成**：project-brief 相容性矩陣 6 列 `[待實測]` 已換成實測結果並附證據出處——linux/386→**不支持**（共享 Kata）、fuse／tun→**支援（功能實測通過）**、privileged→**支援（行為層實測）**、`vm.max_map_count` sysctl→**支援（客體核心獨立，須經 kernelTuning 注入）**、systemd→**有條件（設定層查證；功能實測未做）**、cgroup v1 排除理由→**客體已實測 cgroup v2 unified**。1.13b 唯一未達條款（JU §2.3②）由此解除；DoD ①② 皆達，1.13b 可升「完成（附 systemd-as-PID1 輕微殘留）」。
2. **1.13c `enable_annotations` 白名單註記已落地**：寫入 `hwyuan-gitops/STATUS.md` §1.17a——白名單屬 `configuration.toml` 層、依賴 1.12／WORKPKG-D，尚未執行；並註明 runtime-rs 源碼查證之白名單上限（`enable_iommu`／`kernel_params`／`kernel_verity_params`／`default_vcpus`／`default_memory`，無法覆蓋 hypervisor 設定）。1.13c 維持「部分」，但狀態註記不再是過時的「CEL 未實測、未 apply」。
3. 未實測列（linux/arm/v7、v6、`--init`、In-Place Resize 等）**維持 `[待實測]` 原樣**，不以推定冒充實測。

## 二、證據：回填明細（plan/docs/project-brief.md）

### 2.1 回填總表

| # | 列（原行號） | 回填前 | 回填後 | 證據 |
|---|---|---|---|---|
| 1 | linux/386（L151） | 有條件 `[待實測]`／需客體核心 IA32 相容 | **不支持**（共享 Kata），改專屬 x86；理由改載實測根因 | FR §2.6：客體 kernel `# CONFIG_IA32_EMULATION is not set`，`i386/busybox:1.36` exit 8；runc 對照組正常 |
| 2 | `vm.max_map_count` 等節點層級 sysctl（L168） | 支援 `[待實測]` | 支援（客體核心獨立，須經 kernelTuning／configuration 注入；宿主值不會傳入） | FR §2.6：客體改 262144 時宿主仍 1048576（同步 SSM 查證） |
| 3 | `/dev/fuse`、`/dev/net/tun`（L172） | 有條件 `[待實測]`／取決於客體核心 | 支援（功能實測通過）；理由改載 CONFIG 與實測手段 | HZ §2.2–2.3：bindfs／squashfuse 實際掛載（讀寫、umount 正常）；`ip tuntap` persist tap＋userspace `TUNSETIFF` ICMP 往返 3/3；客體 kernel `CONFIG_FUSE_FS=y`／`CONFIG_TUN=y`；裝置節點需 Pod 內 `mknod` |
| 4 | privileged（L173） | 支援 `[待實測]` | 支援（行為層實測）；理由改載宿主區塊裝置不可見之實錄 | FR §2.4：privileged Kata Pod `/dev` 僅客體標準裝置，`/dev/nvme*`／`xvd*`／`sd*` 皆 No such file；`privileged_without_host_devices` 鍵在 runtime-rs 4.4.0 不存在、行為等價（JU §2.1①備註） |
| 5 | systemd 當 PID 1（L175） | 有條件 `[待實測]` | 有條件（設定層查證通過；systemd-as-PID1 功能實測未做） | FR §2.6：客體 cmdline `systemd.unit=kata-containers.target`、cgroup v2 unified；未以 systemd 作 PID1 實測【殘留缺口，如實標註】 |
| 6 | 需要 cgroup v1 的映像（Out of scope 表，L124） | 推論，`[待實測]` | Kata 客體已實測 cgroup v2 unified；節點 RKE2 預設 cgroup v2 | FR §2.6：`stat -f /sys/fs/cgroup` 為 cgroup2、cmdline `cgroup_no_v1=all systemd.unified_cgroup_hierarchy=1` |

另於矩陣節首（L138 後）新增一條回填註記：說明回填日期、環境（m8i.large＋NestedVirtualization KVM、Kata 4.4.0 runtime-rs）、證據檔與「未實測列維持原樣」原則，並指向本檔。

### 2.2 刻意未回填之 `[待實測]`（無 1.13b 證據，維持原樣）

| 列 | 原因 |
|---|---|
| linux/arm/v7、v6（L153） | Lab 無 Graviton 實測 |
| `--init`（L171，shareProcessNamespace） | FR／HZ 未測 |
| In-Place Pod Resize（L110） | 未測 |
| GPU `[待確認 機型]`（L179）、從 0 擴容（L308）、rebalance 門檻（L357）、R13 Calico WireGuard、R18 descheduler 等 | 非 1.13b 範疇，無對應實測 |

### 2.3 回填未含之相鄰事項（避免範圍蔓延，列於未解事項）

- Memory emptyDir `sizeLimit` 在 Kata 失效之缺陷列冊（JU §四.7：建議寫入 known-issues／project-brief R 風險表）——属風險表而非相容性矩陣，未動。
- `docs/phase0-baseline.md` §0.2 機型敘述更正（JU §四.5）——非本包範圍。

## 三、1.13c `enable_annotations` 白名單註記

### 3.1 已落地位置：`hwyuan-gitops/STATUS.md` §1.17a（追加，未改既有文字之外的內容）

追加兩點：
1. CEL 段落末補 IW（2026-12-16）tenant ns 實測結果：CREATE 帶 `io.katacontainers.config.hypervisor.vsock` 被拒、UPDATE annotate 被拒、對照組放行；Kata 4.x 前綴疑點排除（官方文件確認仍用 `io.katacontainers.config.*`）。
2. 新增註記一條：**1.13c① `enable_annotations` 白名單屬 Kata `configuration.toml` 層，依賴 1.12／WORKPKG-D 落地，尚未執行**（IW 未解事項 1）；源碼查證（WORKPKG-AV）：runtime-rs 的 `enable_annotations` 僅能開 `enable_iommu`／`kernel_params`／`kernel_verity_params`／`default_vcpus`／`default_memory`，**無法**用 annotation 覆蓋 hypervisor 設定——落地時以此為上限，並一併補 runtime-rs 執行層複核。

### 3.2 供上層套用之 `STATUS-MATRIX.md` 1.13c 列註記文字（本包未改矩陣檔）

> 1.13c 現況欄「CEL 未實測、未 apply」已過時（IW 2026-12-16 起）。建議替換為：
> 【IW 2026-12-16】VAP `tenant-kata-annotations-and-svc` 已 apply 並實測拒（tenant ns CREATE／UPDATE 帶 `io.katacontainers.*` annotation 雙路徑被拒、對照組放行；CEL warning 不影響行為）；Kata 4.x 前綴疑點排除。【LM 註記】剩 `enable_annotations` 白名單（configuration.toml 層，隨 1.12／WORKPKG-D；runtime-rs 白名單上限＝enable_iommu／kernel_params／kernel_verity_params／default_vcpus／default_memory，源碼查證 WORKPKG-AV）＋runtime-rs 執行層複核。

### 3.3 供上層套用之 1.13b 列「剩」項更新（本包回填後）

> JU §三 1.13b 列建議註記末句「剩：結果回填 project-brief 相容性矩陣（純文書）」已完成（WORKPKG-LM 2026-12-16，6 列回填）；建議改寫為：「剩：systemd-as-PID1 功能實測（輕微殘留）」。狀態可由 JU 建議之「部分」再議「完成（附殘留）」。

## 四、未解事項

1. **systemd-as-PID1 功能實測**（FR 殘留）：矩陣已如實標「有條件（功能實測未做）」；若欲升完全支持需另測（privileged Kata Pod 內以 systemd 映像作 PID1）。
2. **`enable_annotations` 白名單落地**：依賴 1.12 configuration.toml（WORKPKG-D 責任範疇）；本包僅註記，未改任何 Kata 設定。
3. **Memory emptyDir sizeLimit 缺陷列冊**（JU §四.7）與 **phase0-baseline 機型敘述更正**（JU §四.5）：仍待對應責任包。
4. **STATUS-MATRIX.md 升列**：1.13b／1.13c 之矩陣狀態與註記更新由上層統一執行（§3.2、§3.3 已備妥可直接套用文字）。
5. 回填文字之環境語境：所有實測來自 Lab（NV 虛擬實例內 L1、m8i.large、Kata 4.4.0 runtime-rs、guest kernel 6.18.62）；正式環境（bare metal 或不同 Kata 版本）之結論需重驗，矩陣註記已附證據包出處可供追溯。

## 五、合規聲明

- 未刪除、未搬移任何檔案；既有檔案僅做「追加／替換」級修改：`plan/docs/project-brief.md`（回填，上層授權范围内）、`hwyuan-gitops/STATUS.md`（註記追加）。`STATUS-MATRIX.md` 未改。
- 未寫入任何金鑰；引用內容皆為既有證據檔之量測結果與文件查證。
- 所有回填判定均附證據檔出處；未實測項維持 `[待實測]` 或如實標註「未做」，不以推定冒充實測。

—— 工作包 LM 完（2026-12-16）。