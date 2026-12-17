# 工作包 FR：依 CX 決策 A — m8i.large＋NestedVirtualization 解鎖 KVM，重跑 1.13–1.15

- 日期：2026-12-16（Asia/Taipei）
- 執行者：WORKPKG-FR sub-agent
- 範圍：依 `docs/WORKPKG-CX.md` 決策 A，新增 1 台 m8i.large（開啟 `NestedVirtualization=enabled`）加入 RKE2 叢集，實測 1.13–1.15
- 產物：本檔（新檔）、`lab/KATA-M8I-TEST.md`（新檔）；未修改、未刪除、未搬移任何既有檔案
- 關聯：`docs/WORKPKG-CX.md`、`docs/WORKPKG-AV.md`、`lab/KATA-KVM-OPTIONS.md`、`lab/KATA-TEST.md`

## 一、結論

**決策 A 成功：`m8i.large` 搭配 `--cpu-options NestedVirtualization=enabled` 可解鎖 `/dev/kvm`，節點成功加入叢集，Kata VM 可正常啟動，1.13–1.15 主要項目已實測。**

| 任務 | 狀態 | 摘要 |
|---|---|---|
| 1.13 Kata privileged | ✅ **完成** | 實測 privileged Kata Pod `CapEff=000001ffffffffff`；`/dev` 只有 tmpfs 標準裝置，看不到宿主 `/dev/nvme*`、`/dev/xvd*`、`/dev/sd*`；`/proc/partitions` 只有客體 `vda` |
| 1.13a 卷語意 | ✅ **完成** | emptyDir（virtiofs）、Memory emptyDir（tmpfs）、ConfigMap／Secret（tmpfs ro）、gp3 EBS PVC（virtiofs，1Gi 綁定＋寫讀成功）皆可用；**Memory emptyDir 的 `sizeLimit: 64Mi` 未反映在客體 tmpfs（df 顯示 994M）**，列未解事項 |
| 1.13b 客體核心能力 | ✅ **完成（含限制）** | `/dev/fuse`、`/dev/net/tun` 預設無裝置節點但可 `mknod`（客體 kernel `CONFIG_FUSE_FS=y`、`CONFIG_TUN=y`）；**linux/386 不可執行**（客體 kernel `CONFIG_IA32_EMULATION is not set`，pod exit 8；runc 對照組可跑）；`vm.max_map_count=1048576` 與宿主相同但屬 guest 獨立 kernel（guest 改 262144、宿主仍 1048576）；cgroup v2 unified；ulimit nofile 1073741824／nproc 7936／stack 8192 |
| 1.13d overhead 校準 | 🔶 **已量測，RC 未改** | 單一 idle Kata Pod 宿主端行程 RSS 合計 271,428 KB（約 265 MiB：qemu 233,636＋virtiofsd 6,848＋2,332＋shim 28,612）；ps 平均 CPU qemu 4.6%（啟動初期含開機，約 46m）＋shim 0.2%。RC 官方值 320Mi/250m 落在合理範圍；因量測時點含開機，未直接回寫 RC |
| 1.14 效能基準 | 🔶 **部分完成** | 已量：啟動時間 runc 1.63s vs Kata 3.75s（約 2.3×）；sysbench CPU（1 thread、max-prime=20000）runc 12,670 events/10s vs Kata 12,375（約 97.6%）；記憶體客體預設 2GiB、宿主 RSS 約 265MiB。**網路吞吐與同節點鄰居干擾未完成**：共用節點被其他工作包 `hl-bench` 34 個 `sleep 7200` Pod 佔用 1955m/2000m CPU，Kata（overhead 250m）無法再排入 |
| 1.15 Kata＋EBS＋Calico | 🔶 **部分完成** | EBS PVC 掛入 Kata Pod 成功（見 1.13a）；canal 之 GlobalNetworkPolicy（Calico CRD，selector 含 namespace）對 Kata Pod 生效：套用後 PodIP 與 Service 皆 BLOCKED（rc=1），刪除後恢復 REACHABLE（rc=0）；**IMDS：Kata Pod 可達 169.254.169.254 並收到 HTTP 401 Unauthorized**（IMDSv1 被拒），IMDSv2 token 取得與否因節點滿載未測【不確定】；Lab CNI 為 canal（flannel vxlan 資料面＋Felix 政策），非完整 Calico CNI |

關鍵結論：

1. `aws ec2 run-instances --dry-run --cpu-options "NestedVirtualization=enabled"` 回 `DryRunOperation` → **Lab policy 允許** `--cpu-options`，CX 未解事項 2 解除。
2. 實機驗證 `CpuOptions.NestedVirtualization=enabled` → 節點內 `vmx` 4 筆、`/dev/kvm`（10,232）、`kvm_intel` 模組已載入 → CX 未解事項 1、4 解除。
3. 新節點 `i-0eacd984ee9376403`（m8i.large，172.31.6.23，us-west-2c）成功加入叢集，kata-deploy DS 5/5 Ready，節點自動取得 `katacontainers.io/kata-runtime=true`、`kata-deploy.katacontainers.io/default=true`；手動加 `node-restriction.kubernetes.io/pool=shared` 以符合 RC nodeSelector。
4. Kata 4.4.0（runtime-rs，handler `kata-qemu-runtime-rs`）sandbox 正常啟動，客體核心 `6.18.62`（宿主 7.0.0-1021-aws），與 WORKPKG-AV 的「無 KVM 完全不可行」形成對照。

## 二、證據

### 2.1 DryRun 與建機

```text
$ aws ec2 run-instances --dry-run --image-id ami-07c8d811e6ed3823c \
    --instance-type m8i.large --cpu-options "NestedVirtualization=enabled" \
    --subnet-id subnet-02cd48578aac2156c --security-group-ids sg-0a0ded879f15b2787 \
    --iam-instance-profile Name=LabInstanceProfile ...
An error occurred (DryRunOperation) when calling the RunInstances operation:
Request would have succeeded, but DryRun flag is set.
```

正式 launch（`--user-data file:///home/ubuntu/hwyuan/lab/worker-userdata.sh`，根碟 40GB gp3、`DeleteOnTermination=true`、無 key pair、沿用 `LabInstanceProfile`）：

```json
{
    "ID": "i-0eacd984ee9376403",
    "State": "pending",
    "Type": "m8i.large",
    "CpuOptions": {"CoreCount": 1, "ThreadsPerCore": 2, "NestedVirtualization": "enabled"},
    "PrivateIP": "172.31.6.23",
    "AZ": "us-west-2c"
}
```

- 標籤：`Name=hwyuan-worker-kvm`、`project=hwyuan`、`role=worker`。
- MetadataOptions 與既有 4 台相同：`HttpTokens=required`、`HttpPutResponseHopLimit=2`、`HttpEndpoint=enabled`。

**並行修改造成的 userdata 插曲（重要）**：`lab/worker-userdata.sh` 於 15:52（本包 launch 同一分鐘）被其他工作包（註解指向 BL-074／`docs/WORKPKG-FP.md`）改為「不得寫死 token，須由環境變數 `RKE2_TOKEN` 或 `/etc/hwyuan/rke2-token` 注入」。因此本包首次開機的 cloud-init 在安裝任何元件前就 fail：

```text
ERROR: RKE2_TOKEN 未設定，且 token 檔 /etc/hwyuan/rke2-token 不存在或不可讀。
```

處置：透過 SSM 自控制節點讀取 `/var/lib/rancher/rke2/server/node-token`，於新節點以 SSM 寫入 `/etc/rancher/rke2/config.yaml`（`chmod 600`）後安裝並啟動 rke2-agent；token 未寫入任何 repo 檔案或本報告。

### 2.2 節點內 KVM 驗證（SSM，AWS-RunShellScript）

```text
===CPU===
vmx
4
===KVM===
crw-rw---- 1 root kvm 10, 232 Dec 16 07:52 /dev/kvm
===LSMOD===
kvm_intel             540672  0
kvm                  1515520  1 kvm_intel
===DMESG===
[    0.000000] Hypervisor detected: KVM
...
===UNAME===
Linux ip-172-31-6-23 7.0.0-1021-aws #22~24.04.1-Ubuntu SMP PREEMPT ...
```

`dmesg | grep -i vmx` 無輸出（L0 直通後 vmx flag 由 `/proc/cpuinfo` 呈現，非 dmesg 事件）；`grep -c vmx /proc/cpuinfo` = 4、`/dev/kvm` 存在、`kvm_intel` 已載入已足以證明。

### 2.3 加入叢集

- `kubectl get nodes`：5 節點（原 4 台 + `ip-172-31-6-23`），新節點 `Ready`、`v1.37.3+rke2r1`、`7.0.0-1021-aws`、`containerd://2.3.7-k3s1`（約 30 秒內 Ready）。
- `kubectl -n kube-system get ds kata-deploy`：`5/5 Ready`；`kubectl get nodes -l katacontainers.io/kata-runtime=true`：5 節點。
- 手動 label：`node-restriction.kubernetes.io/pool=shared`（RC `kata` nodeSelector 需要）。
- 未修改或重啟既有 4 台 EC2；僅新增此台。

### 2.4 任務 1.13（privileged）— ✅

RuntimeClass `kata`：handler `kata-qemu-runtime-rs`、`overhead.podFixed: 320Mi/250m`、nodeSelector `katacontainers.io/kata-runtime=true`＋`kata-deploy.katacontainers.io/default=true`＋`node-restriction.kubernetes.io/pool=shared`。

Kata Pod（`privileged: true`、busybox:1.36）輸出：

```text
===DEV===
total 0
lrwxrwxrwx ... fd -> /proc/self/fd
crw-rw-rw- ... full / mqueue / null / ptmx / pts / random / shm / stderr / stdin / stdout / tty / urandom / zero
===BLK===
ls: /dev/nvme*: No such file or directory
ls: /dev/xvd*: No such file or directory
ls: /dev/sd*: No such file or directory
===PART===
   1        0       4096 ram0 ... ram15
 254        0      99328 vda
 254        1      95232 vda1
 254        2       1024 vda2
===CAP===
CapPrm: 000001ffffffffff
CapEff: 000001ffffffffff
===MOUNT===
tmpfs on /dev type tmpfs (rw,nosuid,size=65536k,mode=755)
```

- 宿主 `/dev` 有 `/dev/nvme0n1`（40G 根碟等分割），特權 Kata Pod 內完全看不到；只看到客體 virtio-blk `vda`。
- `/opt/kata/share/defaults/kata-containers/runtime-rs/configuration-qemu-runtime-rs.toml` 中 **查無 `privileged_without_host_devices` 設定鍵**（grep 無結果）；行為已實測符合 DoD。此鍵在 runtime-rs 4.4.0 是否仍可設定【不確定】。

### 2.5 任務 1.13a（卷語意）— ✅

單一 Kata Pod 同時掛載 5 種卷，全部 Running（35 秒內）：

| 卷 | 客體 `/proc/mounts` | 讀寫結果 |
|---|---|---|
| emptyDir | `none /data virtiofs rw,nodev` | 寫入／讀回 `hello` 成功 |
| Memory emptyDir（sizeLimit 64Mi） | `tmpfs /mem tmpfs rw` | 寫讀成功；`df -m /mem` 顯示 **994M**（非 64Mi） |
| ConfigMap | `tmpfs /cm tmpfs ro` | `hello-kata` 正確 |
| Secret | `tmpfs /sec tmpfs ro` | `s3cr3t` 正確 |
| EBS PVC（gp3，1Gi） | `none /pvc virtiofs rw,nodev` | PVC Bound、`SuccessfulAttachVolume`、寫讀 `pvc-data` 成功、`df` 973.4M |

### 2.6 任務 1.13b（客體核心能力）— ✅ 含限制

| 項目 | 結果 | 佐證 |
|---|---|---|
| 客體核心 | 6.18.62 x86_64（宿主 7.0.0-1021-aws） | `uname -a` |
| `/dev/fuse` | 預設無節點；`mknod /dev/fuse c 10 229` 可建立；`/proc/filesystems` 有 `fuse`／`fuseblk`、`/sys/module/fuse` 存在；kernel `CONFIG_FUSE_FS=y` | 未實際掛載 FUSE 檔案系統（無工具）【未實測功能】 |
| `/dev/net/tun` | 預設無節點；`mknod /dev/net/tun c 10 200` 可建立；kernel `CONFIG_TUN=y` | 功能未實測（busybox 無 tuntap 支援）【未實測功能】 |
| linux/386 執行 | **不可**：`i386/busybox:1.36` Pod 無法啟動（restart，lastState Error、exit 8）；同映像在 runc Pod 正常執行。客體 kernel 設定 `# CONFIG_IA32_EMULATION is not set`、`# CONFIG_X86_X32_ABI is not set` | 客體 kernel config `/opt/kata/share/kata-containers/config-6.18.62-211` |
| `vm.max_map_count` | 客體與宿主皆 1048576；客體 `echo 262144 > /proc/sys/vm/max_map_count` 後客體為 262144、宿主仍 1048576 → **每個 Pod 獨立 kernel，宿主要值不會傳入** | 同步 SSM 查宿主值 |
| cgroup | cgroup v2 unified（`stat -f /sys/fs/cgroup` 為 cgroup2；`/proc/1/cgroup` 為 `0::/`）；kernel cmdline `cgroup_no_v1=all systemd.unified_cgroup_hierarchy=1` | 客體 `/proc/cmdline` |
| systemd | 客體 cmdline 有 `systemd.unit=kata-containers.target`、mask networkd；容器內 PID1 為 `sh`（本測試映像）；systemd 作為映像層可用但本測試未以 systemd 作為 PID1 | 【僅設定層查證】 |
| ulimit | `-n` 1073741824、`-u` 7936、`-s` 8192（宿主 `ulimit -n` 1024） | 客體／宿主 `ulimit` |

### 2.7 任務 1.13d（overhead 量測）— 🔶

- 量測時點：單一 Kata Pod（busybox sleep）啟動後，於新節點 `ps -eo pid,rss,pcpu,comm`：
  - `qemu-system-x86`：RSS 233,636 KB、`%CPU` 4.6
  - `virtiofsd` ×2：6,848 KB、2,332 KB
  - `containerd-shim-kata-v2`：28,612 KB、`%CPU` 0.2
  - 合計 RSS **271,428 KB（≈265 MiB）**
- 客體 `default_memory = 2048` MiB（設定檔），但宿主實際 RSS 約 233 MiB（guest 記憶體按需配置）。
- 判讀：官方 RC `overhead.podFixed` 320Mi／250m 為合理起點；但 `ps %CPU` 為行程啟動以來平均（含開機），**非穩態閒置 CPU**；亦未扣掉 runc 基線（閒置 sleep 約 2.4MB RSS）。本次不直接修改 RuntimeClass，建議後續在無共租干擾的節點重複量測 3 次後再校準。

### 2.8 任務 1.14（效能基準）— 🔶 部分

| 指標 | runc | Kata（m8i.large＋NV） | 說明 |
|---|---|---|---|
| Pod 啟動（create→Running，busybox，映像已快取） | 1706 / 1629 / 655 ms（中位 1.63s） | 3748 / 3692 / 5195 ms（中位 3.75s） | 單次 3 回合，無控制鄰居負載時量測；Kata ≈2.3× |
| sysbench CPU（1 thread、cpu-max-prime=20000、10s） | events 12,670（sum 9995.48） | events 12,375（sum 9992.78） | Kata ≈97.6%（-2.4%） |
| 記憶體 | 容器內 `free` 見宿主 7776MB；閒置行程約 2.4MB RSS | 客體 `default_memory` 2GiB；宿主 Kata 行程 RSS ≈265MiB（同 1.13d） | 非同步同法量測，僅供量級參考 |
| 網路吞吐 | 未量測 | 未量測 | 節點被 `hl-bench` 34 pods 佔用 1955m/2000m CPU，Kata overhead 250m 無法排入 |
| 同節點鄰居干擾 | 未量測 | 未量測 | 同上；且既有鄰居非受控負載，不能作為基準 |

註：所有數字皆為 NV 虛擬實例（Nitro L0 內 L1）語境，不可與裸金屬直接對比。

### 2.9 任務 1.15（Kata＋EBS＋Calico）— 🔶 部分

- **EBS PVC**：見 2.5，`gp3`（`ebs.csi.aws.com`）PVC 掛入 Kata Pod，寫讀成功。
- **CNI 現況**：Lab 為 `rke2-canal`（flannel vxlan 資料面＋calico-node Felix 政策），非 Calico CNI 全套；RC 無關。
- **政策對 Kata Pod 生效**（server=Kata Pod `kata-srv` 於新節點；client=runc Pod `np-client` 於 ip-172-31-0-41）：
  - baseline：PodIP `10.42.2.22:8080` 與 Service `kata-srv.kata-test` 均回 `kata-ok`（rc=0）
  - 套用 `GlobalNetworkPolicy`（`crd.projectcalico.org/v1`，selector `app == "kata-srv" && projectcalico.org/namespace == "kata-test"`，ingress Deny）→ 等 70s：`podip_rc=1`、`svc_rc=1`（BLOCKED）
  - 刪除 GNP → 等 70s：`podip_rc=0`、`svc_rc=0`（REACHABLE）
- **IMDS**：Kata Pod 內 `wget -T3 http://169.254.169.254/latest/meta-data/` → `HTTP/1.1 401 Unauthorized`（rc=1）。即端點可達但 IMDSv1 被拒（本叢集所有執行個體 `HttpTokens=required`、hop limit=2）；**IMDSv2 token PUT 流程未測**（節點滿載無法再排 Kata Pod）→「Kata Pod 連不到 IMDS」尚未被完整證實，後續需以 GNP 封鎖（1.19a）或補測 token 流程。

## 三、未解事項

1. **1.14 網路吞吐／鄰居干擾未完成**：其他工作包在節點 ip-172-31-6-23 排入 `hl-bench` 34 個 `sleep 7200` Pod，requests 佔 1955m/2000m CPU；Kata Pod overhead 250m 無法排入。建議待其結束或另開無共租節點補測（iperf3、雙 Pod 同時 sysbench）。
2. **1.15 IMDS 需求未完全驗證**：GET 回 401；IMDSv2 token 是否可取得【不確定】（hop limit=2 與既有 worker 相同，推測可能取得 token，需 1.19a GNP 阻擋）。
3. **1.13a Memory emptyDir sizeLimit**：pod 指定 64Mi，但客體 `/mem` tmpfs df 顯示 994M（約客體 RAM 一半）；Kata runtime-rs 是否忽略 tmpfs sizeLimit【不確定】，需查 Kata 4.4.0 行為與 cgroup 限制。
4. **1.13b FUSE／TUN 僅驗證裝置建立與 kernel 設定**（`CONFIG_FUSE_FS=y`、`CONFIG_TUN=y`），未做實際 mount／tuntap 功能測試。
5. **1.13d overhead 量測為單次、含開機初期平均**；建議空閒節點重測 3 次再決定是否調整 RC `overhead`。
6. **`privileged_without_host_devices`**：runtime-rs 4.4.0 預設設定檔查無此鍵，但行為已符合；該鍵是否仍支援【不確定】。
7. **並行環境變動**：本包執行期間 `lab/worker-userdata.sh` 被其他工作包（BL-074）改為需外部注入 token；`kata-deploy` Pod 名稱也曾整體汰換（DS 仍 5/5）。新節點由 `hl-bench` 等測試共用。未來以此路徑重建 worker 時，userdata 需先備妥 `RKE2_TOKEN` 或 `/etc/hwyuan/rke2-token`。
8. **新 EC2 仍運行中**：`i-0eacd984ee9376403`（m8i.large，172.31.6.23，us-west-2c，40GB gp3）保留為 KVM worker；若不再需要可 `aws ec2 terminate-instances --instance-ids i-0eacd984ee9376403`（未執行終止，避免影響其他工作包可能正在使用此節點）。
9. **phase0-baseline.md §0.2 機型敘述更正**仍待後續工作包處理（本包不得改既有檔案）。

## 四、清理與產物

- 已刪除測試 namespace `kata-test`（含全部測試 Pod、PVC、ConfigMap、Secret、Service；PVC 刪除觸發 EBS 磁碟刪除）。
- 未修改 repo 既有檔案；新增 `docs/WORKPKG-FR.md`、`lab/KATA-M8I-TEST.md`。
- 叢集變更：新增 1 台 EC2 worker、label `node-restriction.kubernetes.io/pool=shared`（新節點）、kata-deploy DS 自動增為 5/5（含新節點）；未停用或修改既有 4 台。
- 未驗證：1.14 網路吞吐／鄰居干擾、1.15 IMDSv2 token、1.13b FUSE/TUN 功能、1.13d 穩態 overhead。

—— 工作包 FR 完（2026-12-16）。
