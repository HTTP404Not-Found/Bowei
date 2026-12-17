# 工作包 HZ：1.13b FUSE/TUN 功能實測＋1.13d RSS 重測 3 次

- 日期：2026-12-16（Asia/Taipei）
- 執行者：WORKPKG-HZ sub-agent
- 範圍：補測 `docs/WORKPKG-FR.md` 未解事項 4（FUSE/TUN 僅驗證裝置建立、未做功能測試）與未解事項 5（overhead 單次量測、含開機初期）
- 產物：本檔（新檔）；未修改、未刪除、未搬移任何既有檔案
- 環境：Kata Pod 排於 `ip-172-31-6-23`（m8i.large＋NestedVirtualization，KVM），RuntimeClass `kata`（handler `kata-qemu-runtime-rs`，overhead 320Mi/250m）；測試 ns `hz-test`（測畢已刪除）

## 一、結論

**1.13b：FUSE 與 TUN 在 Kata 客體內皆通過完整功能實測——FUSE 以 bindfs 與 squashfuse 實際掛載成功（讀寫、umount 正常）；TUN 以 `/dev/net/tun` ioctl 建立 tun 介面並完成 userspace ICMP 往返（ping 3/3 成功）。FR 未解事項 4 解除。**

**1.13d：空閒節點（CPU requests 27%、無共租負載）單一 idle Kata Pod 穩態宿主 RSS 三次取樣：269,920／269,916／269,924 KB，平均 269,920 KB ≈ 263.6 MiB（極差僅 8 KB）。qemu 穩態 %CPU 0.6%（執行 9 分鐘後）。RC 官方值 `overhead.podFixed: 320Mi/250m` 經穩態驗證屬合理且偏_safe_（實測 263.6 MiB ＜ 320Mi，剩餘約 56 MiB 緩衝）；建議維持 RC 不改，或若要壓縮可下修至 288Mi，但無必要。FR 未解事項 5 解除。**

| 任務 | 狀態 | 摘要 |
|---|---|---|
| 1.13b FUSE 功能 | ✅ **完成** | 客體內 `mknod /dev/fuse c 10 229` 後，bindfs（`/tmp/src`→`/tmp/dst`，type `fuse`）與 squashfuse（mksquashfs 建檔→掛載，type `fuse.squashfuse`）皆實際掛載成功；寫入來源目錄可經掛載點讀回；`fusermount3 -u` 正常卸載 |
| 1.13b TUN 功能 | ✅ **完成** | `mkdir -p /dev/net`＋`mknod /dev/net/tun c 10 200` 後：(1) `ip tuntap add dev tap0 mode tap` 成功建立 persist tap（`ip -d link` 顯示 `tun type tap ... persist on`），up＋掛 IP 成功；(2) python 經 `TUNSETIFF` ioctl 建立 `tunhz`（IFF_TUN\|IFF_NO_PI），ping 封包自 tun fd 讀到（48 bytes ICMP），並由 userspace 組 ICMP reply 寫回，`ping 10.8.0.2` 3/3 收到、0% loss |
| 1.13d RSS 重測 ×3 | ✅ **完成** | 空閒節點、單一 idle Kata Pod（busybox sleep），沉澱 90 秒後經 SSM 於宿主量 `/proc/<pid>/status VmRSS`，三次間隔 60 秒：平均 **269,920 KB ≈ 263.6 MiB**（qemu 232,432＋shim 28,608＋virtiofsd 6,548＋2,332）；極差 8 KB，穩態無漂移 |
| RC 校準建議 | ✅ **完成** | 263.6 MiB ＜ 320Mi → RC `overhead.podFixed: 320Mi` 安全；250m CPU 遠高於穩態 0.6%（qemu）＋~0%（其餘）→ 安全。**建議不修改 RC** |

## 二、證據

### 2.1 前置：節點空閒確認

FR 測量時 `hl-bench` 34 pods 佔用 1955m/2000m；本包執行時（16:37 CST）該 ns 已不存在，`kubectl describe node ip-172-31-6-23` Allocated resources：

```text
cpu    555m (27%)     memory  248Mi (3%)
```

節點上僅有系統元件（CSI、canal、traefik、node-exporter 等 DaemonSet）與少量他人測試，無大額共租負載 → 符合「空閒節點」重測條件。

### 2.2 1.13b FUSE（Pod `hz-fuse-tun`，privileged，ubuntu:24.04，客體 kernel 6.18.62）

```text
===FUSE_DEV===
crw-r--r-- 1 root root 10, 229 Dec 16 08:38 /dev/fuse   （mknod 後）
/proc/filesystems: fuseblk / fuse / fusectl

===INSTALL===  apt install fuse3 bindfs squashfs-tools squashfuse iproute2 iputils-ping → rc=0

===FUSE1_BINDFS===
bindfs_mount_rc=0
mount: /tmp/src on /tmp/dst type fuse (rw,nosuid,nodev,relatime,user_id=0,group_id=0,default_permissions,allow_other)
cat /tmp/dst/file.txt → bindfs-hello
echo written-via-dst >> /tmp/src/file.txt; cat /tmp/src/file.txt → bindfs-hello / written-via-dst
df -h /tmp/dst → 38G 14G 25G 37%
fusermount3 -u /tmp/dst → umount_rc=0

===FUSE2_SQUASHFUSE===
mksquashfs /tmp/sqsrc /tmp/test.squashfs → rc=0
squashfuse_mount_rc=0
mount: squashfuse on /tmp/sqmnt type fuse.squashfuse (rw,nosuid,nodev,relatime,user_id=0,group_id=0)
cat /tmp/sqmnt/a.txt → squash-hello
fusermount3 -u /tmp/sqmnt → sq_umount_rc=0
```

判讀：客體 kernel `CONFIG_FUSE_FS=y` 功能完整，fuse3 工具鏈（fusermount3 setuid）在 privileged Kata Pod 內可正常運作；兩種不同 FUSE 檔案系統（bind mount 語意、唯讀 squashfs）皆實際掛載並通過讀寫/卸載驗證。sshfs 未測（需外部 SSH server 與金鑰，超出範圍；bindfs＋squashfuse 已足以證明 FUSE 功能面）。

### 2.3 1.13b TUN

第一次腳本失敗原因：`/dev/net` 目錄不存在（`mknod /dev/net/tun` 回 `No such file or directory`）→ 補 `mkdir -p /dev/net` 後成功（此為映像層問題，非 Kata 限制）：

```text
crw-r--r-- 1 root root 10, 200 Dec 16 08:40 /dev/net/tun
ip tuntap add dev tap0 mode tap → rc=0
ip -d link show tap0:
  3: tap0: <BROADCAST,MULTICAST> mtu 1500 ... tun type tap pi off vnet_hdr off persist on ...
ip link set tap0 up; ip addr add 10.99.0.1/24 dev tap0 → rc=0
  3: tap0: <NO-CARRIER,BROADCAST,MULTICAST,UP> ... inet 10.99.0.1/24 scope global tap0
```

資料面往返測試（userspace TUN，python `TUNSETIFF` ioctl 建 `tunhz`，IFF_TUN|IFF_NO_PI）：

```text
TUNSETIFF ok: tunhz created via /dev/net/tun ioctl
tunhz up, addr 10.8.0.1/24
（第一次：僅讀不回 → RX 48 bytes: 6000...（ICMP echo request），ping 0/3，證實封包確實到達 userspace）
（第二次：讀取後組 ICMP reply 寫回 fd）
wrote reply 84 bytes back into tunhz ×3
64 bytes from 10.8.0.2: icmp_seq=1 ttl=64 time=0.069 ms
64 bytes from 10.8.0.2: icmp_seq=2 ttl=64 time=0.161 ms
64 bytes from 10.8.0.2: icmp_seq=3 ttl=64 time=0.166 ms
3 packets transmitted, 3 received, 0% packet loss
total_replied = 3
```

判讀：`CONFIG_TUN=y` 功能完整。tap0（persist）建立、設 UP、掛 IP 成功；tun 介面的核心↔userspace 封包路徑雙向通暢（read 收到 ICMP request、write 的 reply 被核心送回 ping）。Kata Pod 內可跑 WireGuard/tailscale 類工具（其依賴之 `/dev/net/tun`＋CAP_NET_ADMIN 已具備）。

### 2.4 1.13d RSS 重測 ×3（空閒節點、穩態）

程序：刪除 FUSE 測試 Pod → 建單一 idle Kata Pod `hz-idle-rss`（busybox:1.36 `sleep 3600`，排定 `ip-172-31-6-23`）→ Ready 後沉澱 90 秒 → 經 SSM 以 sandbox ID（`7cc0078e9f18...bd8eebd`，來自 shim `-id` 參數）精確過濾該 sandbox 的宿主行程，讀 `/proc/<pid>/status` VmRSS，三次間隔 60 秒：

```text
===SAMPLE_1 2026-12-16T08:47:17Z===
pid=42698 comm=containerd-shim  rss_kb=28608
pid=42720 comm=virtiofsd        rss_kb=2332
pid=42726 comm=virtiofsd        rss_kb=6548
pid=42728 comm=qemu-system-x86  rss_kb=232432
TOTAL_RSS_KB=269920  (263 MiB)
===SAMPLE_2 2026-12-16T08:48:17Z===  TOTAL_RSS_KB=269916  (263 MiB)
===SAMPLE_3 2026-12-16T08:49:17Z===  TOTAL_RSS_KB=269924  (263 MiB)
```

- **平均 269,920 KB = 263.6 MiB；極差 8 KB（0.003%）→ 穩態無漂移。**
- 組成：qemu 232,432（86.1%）＋shim 28,608（10.6%）＋virtiofsd 6,548＋2,332（3.3%）。
- 與 FR 單次量測（271,428 KB，含開機初期）相比：差 1,508 KB（0.6%）→ FR 數字未明顯高估，開機初期影響很小。
- qemu 命令列確認：`-smp 1 -m 2G -machine q35,accel=kvm ... memory-backend-file ... size=2G,share=on,prealloc=off`；客體 2GiB 記憶體按需配置，宿主 RSS 遠低於 2G。
- 穩態 CPU（執行 9 分 12 秒後 `ps %CPU`，為全程平均）：qemu 0.6%、shim 0.0%、virtiofsd 0.0%。（精確 10 秒 delta 量測腳本因 SSM shell 不支援 associative array 未成功，以 ps 全程平均替代；開機已沉澱 9 分鐘，平均值已收斂。）

### 2.5 RC 校準判斷

| 項目 | RC 官方值 | 穩態實測 | 判斷 |
|---|---|---|---|
| `overhead.podFixed` memory | 320Mi | 263.6 MiB（三次平均，極差 8 KB） | **安全**，緩衝約 56 MiB（17.6%）；guest 工作負載記憶體會墊高 qemu RSS，320Mi 不宜下修太多；若追求密度可試 288Mi，但無明確收益 |
| `overhead.podFixed` cpu | 250m | qemu 0.6%＋其餘 ~0%（idle） | **安全**；250m 主要覆蓋開機突發與 vhost 中斷，idle 實測遠低於此 |

**建議：RC 維持 320Mi/250m 不改**（FR 之「量測含開機、不直接回寫」顧慮已由穩態三次量測解除；實測值支持現行值為合理且保守）。

## 三、未解決事項

1. **sshfs 未實測**：需外部 SSH 端點與憑證，超出本包範圍；FUSE 功能面已由 bindfs（可寫）＋squashfuse（唯讀）雙路徑證明。
2. **穩態 CPU 為 `ps` 全程平均（9 分鐘）**，非純 10 秒窗口 delta（SSM 腳本 shell 限制）；idle 態下兩者差異可忽略，但若要精確 idle CPU 百分比需重試 delta 量測。
3. **qemu RSS 與 guest 實際使用記憶體的關係**：`prealloc=off` 下宿主 RSS 隨 guest 觸摸頁面增長；本測為 idle（sleep），若 guest 跑實際工作負載，320Mi overhead 是否足夠依賴工作負載記憶體量，未測。
4. FR 未解事項 1（1.14 網路吞吐）、2（IMDSv2 token）、3（Memory emptyDir sizeLimit）不在本包範圍，仍待其他工作包處理。
5. 本包執行期間確認 `hl-bench` 已自節點消失（非本包刪除），節點空閒為外部條件變化。

## 四、清理與產物

- 已刪除測試 namespace `hz-test`（含 `hz-fuse-tun`、`hz-idle-rss` Pod 與 ConfigMap；Terminating 確認）。
- 未修改、未刪除、未搬移任何 repo 既有檔案；僅新增 `docs/WORKPKG-HZ.md`。
- 宿主節點 `i-0eacd984ee9376403` 未做任何修改（僅 SSM 讀取 /proc 與 ps）；EC2 保留。
- 重驗指令：見 §2.2–2.4 之腳本內容；關鍵是 (1) privileged Kata Pod 內 `mkdir -p /dev/net && mknod`、(2) 以 sandbox ID 過濾宿主行程讀 VmRSS。

—— 工作包 HZ 完（2026-12-16）。