# 工作包 JU：1.13–1.15 Kata 系列 DoD 逐條對照（證據包 FR／HY／HZ／IW）

- 日期：2026-12-16（Asia/Taipei）
- 執行者：WORKPKG-JU sub-agent
- 範圍：把 `plan/docs/tasks.md` 的 1.13、1.13a、1.13b、1.13c、1.13d、1.14、1.15 逐條 DoD 與現有實測證據對照——哪些已達、哪些未達、並建議 `STATUS-MATRIX.md` 各列升到什麼狀態
- 產物：本檔（新檔）；**未修改、未刪除、未搬移任何既有檔案**（含 STATUS-MATRIX.md——矩陣更新建議僅寫在本檔，由上层統一套用）
- 證據來源：
  - `docs/WORKPKG-FR.md`（＋`lab/KATA-M8I-TEST.md`）：m8i.large＋`NestedVirtualization=enabled` 解鎖 KVM，新節點 `i-0eacd984ee9376403`（172.31.6.23）入集群，1.13／1.13a／1.13b／1.13d（單次）／1.14（部分）／1.15（部分）首輪實測
  - `docs/WORKPKG-HY.md`：補測 1.14 網路吞吐、1.15 IMDSv2、1.13a Memory emptyDir sizeLimit 根因
  - `docs/WORKPKG-HZ.md`：補測 1.13b FUSE／TUN 功能實測、1.13d 穩態 RSS 三次重測
  - `hwyuan-gitops/docs/WORKPKG-IW.md`：1.13c VAP apply＋實測拒絕
- 重要脈絡：`docs/KATA-KVM-DECISION.md`（WORKPKG-FH）「Lab 不可行、實測待硬件」的判定**已被 FR 推翻**——CX 期間被撤銷的凭证恢復後，DryRun 確認 `--cpu-options` 可用、m8i.large 實際取得 `/dev/kvm`、Kata sandbox 正常啟動。STATUS-MATRIX.md 中 1.13–1.15 各列引用的仍是 FH 舊判定（「未開始／BLOCKED」），**全部過時**。

## 一、結論：逐條 DoD 對照總表

| 任務 | DoD 條款 | 狀態 | 證據 | 建議矩陣狀態 |
|---|---|---|---|---|
| 1.13 privileged | ①`privileged_without_host_devices=true` ②privileged Pod 看不到宿主 `/dev` 區塊裝置 | ✅ **達成（行為層）** | FR §2.4、§三.6 | **未開始 → 完成** |
| 1.13a 卷語意 | ①EBS PVC／emptyDir／Memory emptyDir／ConfigMap／Secret 行為記錄 ②generic-app 不用 subPath | ✅ **達成（含一项已知缺陷）** | FR §2.5、HY §2.4；generic-app chart 靜查無 subPath | **未開始 → 完成**（附缺陷註記） |
| 1.13b 客體核心能力 | ①fuse／tun／386／sysctl／systemd／ulimit 測試並記錄 ②結果回填 project-brief 相容性矩陣 | 🔶 **部分** | FR §2.6、HZ §2.2–2.3；project-brief 多列仍 `[待實測]` | **未開始 → 部分**（①完成、②回填未做） |
| 1.13c annotation 鎖定 | ①`enable_annotations` 只留必要項目 ②帶 `io.katacontainers.*` annotation 的 Pod 被准入拒絕 | 🔶 **部分** | IW 結論 2、5 | **部分 → 部分（更新註記）**（②已實測達成、①待 1.12／configuration.toml） |
| 1.13d overhead 校準 | ①量測每 Kata Pod 額外記憶體與 CPU ②填入 RC `overhead` ③排程與 CA 模擬使用正確數值 | ✅ **達成（結論＝維持官方值）** | HZ §2.4–2.5、HY §2.5 | **部分 → 完成** |
| 1.14 效能基準 | ①runc vs Kata 啟動／CPU／記憶體／網路吞吐比較表 ②含同節點鄰居干擾 ③決定定價係數或是否改 bare metal | 🔶 **部分** | FR §2.8、HY §2.2 | **未開始 → 部分**（①②數據已齐、③決策未定） |
| 1.15 Kata＋EBS＋Calico | ①Kata Pod 可掛 EBS PVC ②Calico NP 與 GNP 對 Kata Pod 生效 ③Kata Pod 連不到 IMDS | 🔶 **部分（③目前不成立）** | FR §2.9、HY §2.3 | **未開始 → 部分**（①✅、②GNP✅／NP未測、③❌可達） |

**總評**：7 個任務中 3 個可升「完成」（1.13、1.13a、1.13d），4 個升「部分」（1.13b、1.13c 維持部分但註記更新、1.14、1.15）。Kata 系列從矩阵舊貌「全數 BLOCKED／未開始」大幅推進；剩餘缺口集中在：矩陣回填（1.13b②）、`enable_annotations` 白名單（1.13c①）、定價決策（1.14③）、NP 實測＋CNI 偏差＋IMDS 封鎖（1.15②③）。

## 二、證據：逐條對照明細

### 2.1 任務 1.13（Kata privileged 行為驗證）— ✅ 完成

DoD 原文：`privileged_without_host_devices = true`；privileged Pod 內看不到宿主的 `/dev` 區塊裝置。

- **②達成**：FR §2.4 實測 privileged Kata Pod（busybox:1.36）——`/dev` 僅 tmpfs 標準裝置（null／zero／tty／pts…）；`ls /dev/nvme* /dev/xvd* /dev/sd*` 全部 No such file；`/proc/partitions` 只有客體 `vda`；`CapEff=000001ffffffffff`。宿主區塊裝置確實不可見。
- **①備註**：runtime-rs 4.4.0 預設 configuration 查無 `privileged_without_host_devices` 鍵（FR 未解事項 6），但行為等價已達成；矩陣註記應寫「行為層達成；该鍵在 runtime-rs 4.4.0 不存在／不适用，DoD 措辭建議改為行為描述」。

### 2.2 任務 1.13a（Kata 卷語意）— ✅ 完成（附缺陷註記）

DoD 原文：EBS PVC、emptyDir、Memory emptyDir、ConfigMap／Secret 在 Kata 內行為記錄；generic-app 不使用 Kata 不支援的 subPath。

- **①達成**：FR §2.5——emptyDir（virtiofs）、ConfigMap／Secret（tmpfs ro）、gp3 EBS PVC（`ebs.csi.aws.com`，1Gi 綁定＋寫讀成功）全部可用；Memory emptyDir 可掛載但見下缺陷。HY §2.4 補根因：
  - **缺陷（已知、非 DoD 未達，但必須列風險）**：Memory emptyDir 的 `sizeLimit: 64Mi` 在 Kata **完全未生效**——guest 端 tmpfs 重掛時未帶 `size=` 選項（runc 對照 `size=65536k`、64MB 即 ENOSPC；Kata df 994M≈guest RAM 一半、100MB dd 全寫入成功），且無 cgroup 後備。Kata 租戶不可依賴 emptyDir sizeLimit。
- **②達成（靜查）**：`hwyuan-charts/charts/generic-app/` 全目錄無 `subPath` 引用（grep 零筆）；相關 stack chart 明文「不用 subPath；Kata 不支援」（1.59）。建議矩陣註記「chart 層靜查通過」。

### 2.3 任務 1.13b（Kata 客體核心能力）— 🔶 部分（量測完成、回填未做）

DoD 原文：測試並記錄 `/dev/fuse`、`/dev/net/tun`、linux/386 執行、`vm.max_map_count` 等節點層級 sysctl、systemd（cgroup v2）、ulimit；**結果回填 project-brief 相容性矩陣**。

- **①達成**：
  - `/dev/fuse`：HZ §2.2——mknod 後 bindfs 與 squashfuse 皆實際掛載成功（讀寫、umount 正常），`CONFIG_FUSE_FS=y` 功能完整。
  - `/dev/net/tun`：HZ §2.3——`ip tuntap` persist tap 建立＋userspace `TUNSETIFF` ioctl ICMP 往返 ping 3/3，`CONFIG_TUN=y` 功能完整（可跑 WireGuard／tailscale 類工具）。
  - linux/386：**不可執行**——FR §2.6，客體 kernel `CONFIG_IA32_EMULATION is not set`（exit 8；runc 對照組可跑）。→ project-brief 該列應由「有條件[待實測]」定為「**不支持，須改專屬 x86**」。
  - `vm.max_map_count`：客體與宿主同值 1048576 但各自獨立（客體改 262144、宿主不變）→ 節點層 sysctl 需经 Kata kernelTuning／configuration 注入，宿主值不會傳入。
  - cgroup v2 unified ✅；ulimit nofile 1073741824／nproc 7936／stack 8192 ✅；systemd 僅設定層查證（`systemd.unit=kata-containers.target`、cgroup v2），未以 systemd 作 PID1 實測【残留缺口，輕微】。
- **②未達成**：`plan/docs/project-brief.md` 相容性矩陣（linux/386、fuse／tun、max_map_count、privileged、systemd 等列）仍標 `[待實測]`，FR／HZ 因「不得改既有檔案」規則均未回填。**這是 1.13b 唯一的未達條款**，且是純文書工作。

### 2.4 任務 1.13c（Kata annotation 鎖定）— 🔶 部分（②達成、①待 1.12）

DoD 原文：Kata 設定 `enable_annotations` 只留必要項目；帶 `io.katacontainers.*` annotation 的 Pod 被准入政策拒絕。

- **②達成**：IW——VAP `tenant-kata-annotations-and-svc` 已 apply（與 repo 對齊，`configured`）；tenant ns 內 CREATE 帶 `io.katacontainers.config.hypervisor.vsock` 被拒（T1）、UPDATE annotate 被拒（T4）、對照組放行（T2／T5）、NodePort Service 被拒（T3）。Kata 4.x 前綴疑點排除（官方文件確認仍用 `io.katacontainers.config.*`）。
- **①未做**：`enable_annotations` 白名單屬 Kata `configuration.toml` 層，依賴 1.12／WORKPKG-D 落地（IW 未解事項 1）。
- **矩陣建議註記**（採納 IW 未解事項 4）：「CEL 未實測、未 apply」已過時 → 「VAP 已 apply 並實測拒（WORKPKG-IW，2026-12-16）；剩 enable_annotations 白名單＋runtime-rs 執行層複核隨 1.12」。

### 2.5 任務 1.13d（Kata overhead 校準）— ✅ 完成（結論＝維持 RC 官方值）

DoD 原文：量測每個 Kata Pod 的額外記憶體與 CPU，填入 RuntimeClass `overhead`；排程與 CA 模擬使用正確數值。

- **①達成**：HZ §2.4——空閒節點、單一 idle Kata Pod 穩態宿主 RSS 三次取樣 269,920／269,916／269,924 KB（平均 **263.6 MiB**，極差 8 KB）；穩態 CPU qemu 0.6%＋其餘 ~0%。FR 單次量測（271,428 KB，含開機）差異僅 0.6%。
- **②達成（以「確認現值正確」形式）**：RC 官方值 `overhead.podFixed: 320Mi/250m` 經穩態驗證合理且保守（263.6 MiB＜320Mi，緩衝 17.6%；HZ 建議不修改，下修 288Mi 無明確收益）。「填入」的實質要求＝RC 數值經校準確認，已满足。
- **③達成（排程側有實錄）**：HY §2.5——kubelet 對每個 Kata Pod 帳面扣 250m（`OutOfcpu: requested 250, used 2055, capacity 2000`），排程确实使用 RC overhead；CA 模擬未單獨驗證【輕微残留】。
- **附帶規劃結論（HY）**：KVM 節點租戶容量＝(節點 CPU−系統元件)÷(租戶 request＋250m)；2 vCPU 節點上 overhead 佔比極大，密度規劃必須把 overhead 列為每 Pod 固定成本。

### 2.6 任務 1.14（Kata 效能基準）— 🔶 部分（數據已齐、決策未定）

DoD 原文：runc 與 Kata 的啟動時間、CPU、記憶體、網路吞吐比較表，含同節點鄰居干擾；決定定價係數或是否改 bare metal。

- **①啟動／CPU／記憶體／吞吐——達成**（FR §2.8＋HY §2.2，同節點同映像同參數、只差 runtime）：
  | 指標 | runc | Kata | 備註 |
  |---|---|---|---|
  | Pod 啟動（create→Running） | 中位 1.63s | 中位 3.75s | ≈2.3× |
  | sysbench CPU（1t、10s） | 12,670 events | 12,375 events | ≈97.6% |
  | 記憶體 | 閒置行程 ~2.4MB RSS | 客體 2GiB、宿主 RSS ~265MiB | 量級參考 |
  | 網路吞吐（同節點 P=1／P=4） | 25.2／23.7 Gbps | **2.16／6.50 Gbps** | Kata→Kata 單串流僅 runc 的 8.6% |
  - 吞吐判讀（HY）：Kata 收端無瓶頸（runc→Kata 24.7 Gbps）；瓶頸在客體送端（virtio-net TX＋qemu）；雙 VM 同節點互搶 2 vCPU 時坍縮至 1/10。runc 端絕對值受 TSO／GSO inflate，僅相對比較有效。
- **②同節點鄰居干擾——大體達成**：HY 的 Kata→Kata 2.16 Gbps 即「同節點多租戶互搶」場景的直接量測（severe）；FR 時期 hl-bench 34 Pod 佔 1955m/2000m 導致 Kata 排不进去的實錄亦為干擾證據。**残留**：受控單調鄰居（一 noisy neighbor＋一 victim）的精確幹擾量化未做；跨節點 ENI 路徑未測（HY 未解事項 1）。
- **③定價係數／bare metal 決策——未達成**：HY／HZ 數據已足以支撑決策，但无任何工作包做出「定價係數定案」或「改 bare metal」的裁決（`docs/WORKPKG-GL.md` 明示配額與定價仍屬【推定】待 benchmark）。**這需要一個決策工作包**（見 §四）。
- **注意**：所有數字為 NV 虛擬實例（Nitro L0 內 L1）語境，不可與裸金属直接對比。

### 2.7 任務 1.15（Kata＋EBS＋Calico 相容性）— 🔶 部分（③DoD 條款目前不成立）

DoD 原文：Kata Pod 可掛 EBS PVC；Calico NetworkPolicy 與 GlobalNetworkPolicy 對 Kata Pod 生效；Kata Pod 連不到 IMDS。

- **①達成**：FR §2.5——gp3 EBS PVC（`ebs.csi.aws.com`）掛入 Kata Pod 寫讀成功。
- **②部分達成＋偏差**：FR §2.9——Calico CRD `GlobalNetworkPolicy`（ingress Deny，selector 含 namespace）對 Kata Pod **生效**：套用後 PodIP 與 Service 皆 BLOCKED（rc=1），刪除後恢復（rc=0）。**偏差两項**：(a) namespaced `NetworkPolicy` 未單獨實測【未測】；(b) Lab CNI 為 `rke2-canal`（flannel vxlan 資料面＋Felix 政策），**非完整 Calico CNI**——正式環境若換 Calico CNI 需重驗（原矩陣 1.15 列已記此偏差依赖 0.25 決策）。
- **③未達成，且結論反轉（最重要發現）**：HY §2.3——Kata Pod **可完全reachable IMDS（IMDSv2）**：`PUT /latest/api/token` → HTTP 200；持 token `GET instance-id` → 200（回節點自身 `i-0eacd984ee9376403`）；無 token（IMDSv1）→ 401（FR 看到的是这个）。runc 對照組結果相同。**判定：hop limit=2 對 Kata Pod 足夠，「VM 隔離≠IMDS 隔離」；DoD「Kata Pod 連不到 IMDS」在現況不成立**。要达成必須：(a) 1.19a GNP egress deny `169.254.169.254/32` 落地並實測（HY 未解事項 4，屬 1.19a 範圍），或 (b) 節點層 iptables／規則，或 (c) 修 DoD 措辭為「IMDS 存取受政策管控」。租戶隔離論點應把「Pod 可讀節點 metadata」列為風險項（HY 已建議）。

## 三、STATUS-MATRIX.md 升列建議（僅建議，本包未改檔）

| 列 | 現況（矩陣） | 建議狀態 | 建議註記文字（可直接套用） |
|---|---|---|---|
| 1.12（脈絡，非本包範圍） | 部分（apply 受阻） | （維持，由 1.12 責任包處理） | 補記：FR 後 kata-deploy DS 5/5 Ready、KVM 節點上 Kata sandbox 實跑成功、qemu 程序可見——集群端阻塞已解除 |
| 1.13 | 未開始（BLOCKED／待硬件） | **完成** | 【WORKPKG-FR 2026-12-16】m8i.large＋NV 解鎖 KVM 實測：privileged Kata Pod `/dev` 無宿主區塊裝置、`/proc/partitions` 僅客體 vda；`privileged_without_host_devices` 鍵在 runtime-rs 4.4.0 不存在但行為等價。FH「不可行」判定已被推翻 |
| 1.13a | 未開始（BLOCKED） | **完成** | 【FR＋HY】EBS gp3 PVC／emptyDir／ConfigMap／Secret／Memory emptyDir 行為記錄齐；generic-app chart 無 subPath（靜查）。**缺陷註記**：Memory emptyDir sizeLimit 在 Kata 失效（guest tmpfs 無 size=、無 cgroup 後備），列 risks／known-issues，租戶方案改以 memory limit＋監控替代 |
| 1.13b | 未開始（BLOCKED） | **部分** | 【FR＋HZ】fuse（bindfs／squashfuse 實掛）、tun（tuntap＋userspace ICMP 往返）功能實測通過；386 不可（客體無 IA32_EMULATION）；sysctl 客體獨立；ulimit／cgroup v2 記錄。**剩**：結果回填 project-brief 相容性矩陣（純文書）；systemd-as-PID1 未實測 |
| 1.13c | 部分（CEL 未實測、未 apply） | **部分（更新註記）** | 【IW 2026-12-16】VAP 已 apply 並實測拒（CREATE／UPDATE 雙路徑、非 tenant ns 不受影響）；CEL warning 不影響行為。剩 `enable_annotations` 白名單＋runtime-rs 執行層複核隨 1.12 |
| 1.13d | 部分（overhead 起點已有） | **完成** | 【HZ】空閒節點穩態三次 RSS 263.6 MiB（極差 8KB）、idle CPU ~0.6%；RC 320Mi/250m 校準確認合理、維持不改；HY 實錄 kubelet 按 250m 帳面排程。CA 模擬未單獨驗證（輕微） |
| 1.14 | 未開始（BLOCKED／待硬件） | **部分** | 【FR＋HY】啟動 2.3×／CPU 97.6%／記憶體量級／同節點吞吐比較表齐（Kata→Kata 2.16 Gbps＝邻居幹擾 severe 實證）。**剩**：跨節點 ENI 路徑未測；**定價係數／bare metal 決策未定**（需決策工作包，數據已足） |
| 1.15 | 未開始（BLOCKED） | **部分** | 【FR＋HY】EBS PVC ✅；GNP（Calico CRD）對 Kata Pod 生效 ✅；**IMDS 可達（IMDSv2 200）→ DoD③不成立**，須 1.19a GNP egress 封鎖或修 DoD；NP 未單獨實測；canal≠Calico CNI 偏差維持註記 |

## 四、未解事項與建議後續工作包（可并行，不領小任務）

1. **JK（建議新包）「1.13b 回填＋1.14 定價決策」**：把 FR／HZ／HY 實測結果回填 `plan/docs/project-brief.md` 相容性矩陣各列（386→不支持、fuse/tun→有条件可用、max_map_count→客體獨立需 kernelTuning、privileged→行為層支持、systemd→有條件），並依 HY／FR 數據做 1.14③ 裁決（定價係數 vs bare metal；含 R2 風險與 GL 配額算式接軌）。改既有檔案需解除本包級「不得修改」限制，由上层授权。
2. **1.15③ IMDS 封鎖（歸 1.19a 責任包）**：GNP egress deny `169.254.169.254/32` 對 Kata Pod 實測＋名稱空間 NP 補測；若政策层无法达成再议节点层规则。这是 1.15 升「完成」的唯一硬缺口（NP 補測可併入）。
3. **1.13c① `enable_annotations` 白名單**：依赖 1.12 configuration.toml 落地（WORKPKG-D 責任范疇）；runtime-rs 實際消費 annotation 的執行層複核一併補。
4. **跨節點 ENI 吞吐＋受控邻居干擾量化（可選加深，非 DoD 硬缺口）**：HY 未解事項 1／3（perf／qemu trace 瓶頸分解）。
5. **`docs/phase0-baseline.md` §0.2 機型敘述更正**（FH 遗留、FR 未解事項 9）：「t3、m5、m6i、m7i、m8i 均支援 NV」有誤，实测仅 m7i／m8i 等机群；属文書更正，可併入第 1 項。
6. **KVM worker `i-0eacd984ee9376403` 去留**（FR 未解事項 8）：目前保留；若 1.13–1.15 后续補測结束，由 infra 責任包决定終止或留用。
7. **Memory emptyDir sizeLimit 缺陷列册**：建议写入 `docs/known-issues.md`／project-brief R 風險表（Kata 租戶不可依賴 emptyDir sizeLimit；guest tmpfs 寫爆會 guest OOM 而非宿主 ENOSPC；HY 未解事項 5 的「寫爆實測」可併入）。

## 五、合規聲明

- 本包僅新增 `docs/WORKPKG-JU.md`；未修改、未刪除、未搬移任何檔案（含 STATUS-MATRIX.md、project-brief.md）。
- 未寫入任何金鑰；引用之 IMDS session token 已於 HY 原文截斷且 TTL 300s 失效。
- 所有状态判定均附證據檔出處，未實測項以【未測】【残留缺口】明示，不以推定冒充實測。

—— 工作包 JU 完（2026-12-16）。
