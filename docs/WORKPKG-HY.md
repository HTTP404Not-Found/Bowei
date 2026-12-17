# 工作包 HY：1.14／1.15 補測 — 網路吞吐 runc vs Kata、IMDSv2 token、mem emptyDir sizeLimit 復驗

- 日期：2026-12-16（Asia/Taipei）
- 執行者：WORKPKG-HY sub-agent
- 範圍：補測 `docs/WORKPKG-FR.md` 未解事項 1（1.14 網路吞吐）、2（1.15 IMDSv2 token）、3（1.13a Memory emptyDir sizeLimit 不生效）
- 產物：本檔（新檔）；測試 ns `hy-test` 已刪除；未修改、未刪除、未搬移任何既有檔案
- 環境：KVM 節點 `ip-172-31-6-23`（m8i.large，2 vCPU／8 GiB，`NestedVirtualization=enabled`，`i-0eacd984ee9376403`）；RuntimeClass `kata`（handler `kata-qemu-runtime-rs`，overhead 250m／320Mi）；hl-bench 已確認清除（全叢集 0 個 hl-bench Pod），節點 CPU requests 僅 555m/2000m（27%）
- 方法：所有對比測皆**同節點、同映像、同參數**，只差 runtime（runc＝預設 containerd runc；Kata＝`runtimeClassName: kata`），排除節點間變數

## 一、結論

1. **1.14 網路吞吐（補測完成）**：同節點 pod-to-pod（15 秒、iperf3）：
   - **runc→runc：25.2 Gbps（P=1）／23.7 Gbps（P=4）**
   - **Kata→Kata：2.16 Gbps（P=1）／6.50 Gbps（P=4）** — 單串流僅剩 runc 的 **8.6%**
   - runc→Kata：24.7／22.6 Gbps；Kata→runc：12.8／13.5 Gbps
   - 判讀：**Kata server 收端不是瓶頸**（runc 打進 Kata 仍有 24.7 Gbps）；瓶頸在 **Kata 客體送端（virtio-net TX＋qemu）**，且**兩端皆 VM 時同節點 2 vCPU 被兩個 qemu＋virtiofsd 搶運算，吞吐崩到 2.16 Gbps**。多串流（P=4）可部分補回（6.50 Gbps）。
   - 注意：此為 node 內 veth／bridge 路徑，runc 端高數字受 TSO／GSO offload inflate（runc→runc P=1 有 40,134 次 retrans），**絕對值不可與跨節點 ENI 頻寬直接對比**；相對比較（同路徑同法）有效。量測期間節點另有 t-hf-test 等共享負載（雜訊）。
   - 附帶發現：Kata overhead 250m/Pod 在 2 vCPU 節點上佔比大——iperf 測試期間節點 CPU requests 達 1,305m/2000m，新 Kata Pod 直接被 kubelet 拒（`OutOfcpu: requested 250, used 2055, capacity 2000`）。**租戶密度規劃必須把 Kata overhead 計入每 Pod 成本**。

2. **1.15 IMDSv2（補測完成，結論修正）**：**Kata Pod 可完全reachable IMDS（IMDSv2）**：
   - Kata Pod 內 `PUT /latest/api/token`（TTL 300s）→ **HTTP 200，成功取得 token**
   - 持 token `GET /latest/meta-data/instance-id` → **HTTP 200，回 `i-0eacd984ee9376403`**（節點自身）
   - 無 token（IMDSv1）→ HTTP 401（與 FR 一致）
   - runc 對照組（同節點）結果相同（200／200）。
   - **判定：hop limit=2 對 Kata Pod 足夠，IMDS 並非不可達**。FR 看到的 401 只是 IMDSv1 被拒；任何 Kata（或 runc）Pod 都能用 IMDSv2 讀取本節點 metadata（含 IAM role 名稱、instance identity 等）。**要封鎖 IMDS 必須靠 GNP egress 規則（1.19a）或節點層 iptables，不能假設「VM 隔離＝IMDS 隔離」**。租戶隔離論點應把「Pod 可讀節點 metadata」列為風險項。

3. **1.13a Memory emptyDir sizeLimit（復驗完成，根因確認）**：**sizeLimit 在 Kata 完全未生效，根因為 guest 端 tmpfs 未帶 size 選項**：
   - runc 對照：`/proc/mounts` 見 `tmpfs /mem rw,relatime,size=65536k,inode64,noswap`；`df` 64M；`dd` 寫 100MB → **只寫入 64MB 即 ENOSPC**（67,108,864 bytes）→ sizeLimit 生效。
   - Kata：`/proc/mounts` 見 `tmpfs /mem rw,relatime`（**無 `size=`**）；`df` **994M**；`dd` 寫 100MB → **全部成功**（298 MB/s）。
   - 根鏈：kubelet 把 sizeLimit 套用在**宿主端** tmpfs mount；Kata 情境下卷由 guest 內 kata agent 重新掛載為 tmpfs，**未傳遞 size 選項** → guest tmpfs 用預設值＝guest RAM 一半（`default_memory=2048MiB` → ~1GiB，df 顯示 994M）；且無 cgroup 後備限制。
   - 影響：Kata 租戶的 memory emptyDir 可成長至 guest RAM 的半數，擠佔客體記憶體（guest tmpfs 頁面計入 guest RAM，寫爆時客體 OOM，而非如 runc 在宿主被 ENOSPC 擋住）。**Kata 租戶不可依賴 emptyDir sizeLimit**；應以 Pod memory limit＋guest 記憶體設定＋監控 guest tmpfs 用量替代。

## 二、證據

### 2.1 環境與前置

- `kubectl get pods -A | grep hl-bench` → 0 筆（WORKPKG-HI 已清）；`kubectl describe node ip-172-31-6-23`：cpu requests 555m（27%）、memory 248Mi（3%）。
- 測試 ns `hy-test`（無 tenant 標籤，不受 VAP 管轄）；所有 Pod 以 `nodeName: ip-172-31-6-23` 錨定同節點；映像 `networkstatic/iperf3`、`curlimages/curl`、`busybox:1.36`。
- iperf3 參數：`-t 15`，第一輪 `-P 1`、第二輪 `-P 4`；每對方向獨立跑一輪。

### 2.2 1.14 網路吞吐（同節點，2026-12-16 ~16:4x CST）

| 方向（client→server） | P=1 | P=4 | 傳輸量（P=4） | Retr（P=1） |
|---|---|---|---|---|
| runc→runc（10.42.2.79→.76） | **25.2 Gbits/sec**（44.1 GB） | **23.7 Gbits/sec** | 41.4 GB | 40,134 |
| Kata→Kata（10.42.2.80→.77） | **2.16 Gbits/sec**（3.78 GB） | **6.50 Gbits/sec** | 11.4 GB | 0 |
| runc→Kata（→.77） | **24.7 Gbits/sec**（43.2 GB） | **22.6 Gbits/sec** | 39.5 GB | 7,293 |
| Kata→runc（→.76） | **12.8 Gbits/sec**（22.4 GB） | **13.5 Gbits/sec** | 23.6 GB | 0 |

摘錄（Kata→Kata P=1，全程無 retrans、速率平穩 ~2 Gbps）：

```text
[ ID] Interval           Transfer     Bitrate         Retr
[  4]   0.00-15.03  sec  3.78 GBytes  2.16 Gbits/sec    0             sender
[  4]   0.00-15.03  sec  3.78 GBytes  2.16 Gbits/sec                  receiver
```

摘錄（Kata→Kata P=4 結尾）：

```text
[SUM]   0.00-15.03  sec  11.4 GBytes  6.50 Gbits/sec    0             sender
[SUM]   0.00-14.86  sec  11.4 GBytes  6.57 Gbits/sec                  receiver
```

判讀矩陣：

- runc→Kata 24.7 Gbps ⇒ **Kata 收端（virtio-net RX→guest）無明顯瓶頸**。
- Kata→runc 12.8 Gbps ⇒ Kata 送端單 VM 約 runc 的一半。
- Kata→Kata 2.16 Gbps ⇒ **雙 VM 同節點互搶 2 vCPU（qemu×2＋virtiofsd×2＋overhead 帳面 500m）時吞吐坍縮至 1/10**；這是最接近「同節點多租戶」的場景，代表**共享 KVM 節點上 Kata-vs-Kata 鄰居幹擾 severe**。
- 跨節點（ENI 路徑）吞吐未測【未實測】；本表僅為 node 內路徑相對比較。

### 2.3 1.15 IMDSv2（Kata Pod，同節點）

```text
===IMDSv2 TOKEN PUT===
AQEA…（已截斷；TTL 300s，過期即失效）
HTTPCODE:200
===GET meta-data with token===
i-0eacd984ee9376403
HTTPCODE:200
===GET meta-data no token (IMDSv1)===

HTTPCODE:401
```

runc 對照組（同節點 `imds-runc-ctl`）：PUT token → 200；持 token GET instance-id → 200（同一臺 `i-0eacd984ee9376403`）。

- 節點 MetadataOptions：`HttpTokens=required`、`HttpPutResponseHopLimit=2`、`HttpEndpoint=enabled`（FR §2.1）。
- hop limit 計算：Pod netns→host veth 計 1 hop，host 本地投遞 IMDS agent 不再 decrement → limit=2 足夠，**實測 200 證實**。
- 安全含意：Kata VM 隔離**不**隔絕 IMDS；任何工作負載（含租戶 Pod）可讀節點 identity metadata。封鎖需 GNP egress deny `169.254.169.254/32`（Calico felix 對 Kata Pod 已證實生效，見 FR §2.9）或節點層規則。

### 2.4 1.13a Memory emptyDir sizeLimit 復驗（sizeLimit: 64Mi，medium: Memory）

runc 對照（`ed-runc-ctl`）：

```text
tmpfs /mem tmpfs rw,relatime,size=65536k,inode64,noswap 0 0
Filesystem           1M-blocks      Used Available Use% Mounted on
tmpfs                       64         0        64   0% /mem
64+0 records out
67108864 bytes (67.1MB) copied ...   ← dd 請求 100MB，只寫入 64MB（ENOSPC）
```

Kata（`ed-kata`）：

```text
tmpfs /mem tmpfs rw,relatime 0 0      ← 無 size= 選項
Filesystem           1M-blocks      Used Available Use% Mounted on
tmpfs                      994         0       994   0% /mem
100+0 records out
104857600 bytes (100.0MB) copied, 0.335463 seconds, 298.1MB/s   ← 100MB 全寫入成功
```

- 994M ≈ guest RAM（`default_memory=2048MiB`）的一半＝Linux tmpfs 預設 size → **Kata guest 端掛載未帶 kubelet 的 sizeLimit，且無 cgroup 後備**。FR 未解事項 3 resolved（根因確認）。
- 備註：`dd | tail; echo rc=$?` 的 rc 取到的是 tail 的 exit code，判定以實際寫入 byte 數為準（runc 67,108,864＝64Mi；Kata 104,857,600＝100Mi）。

### 2.5 排程副作用（Kata overhead 實錄）

iperf 測試期間（2 個 Kata Pod 在跑），新 Kata Pod 被拒：

```text
Warning  OutOfcpu  kubelet  Node didn't have enough resource: cpu, requested: 250, used: 2055, capacity: 2000
```

→ 2 vCPU 節點上每個 Kata Pod 帳面cost 250m；`hy-test` 一波 6 個 Pod（含 3 Kata）即把節點推到上限。**KVM 節點的租戶容量規劃應把 overhead 列為固定成本**（m8i.large 實際可排 Kata Pod ≈ (2000m−系統元件)/（租戶request+250m)）。

## 三、未解事項

1. **跨節點（ENI 路徑）吞吐未測**：本包只測 node 內 veth/bridge 路徑；m8i.large 的 ENI baseline（12.5 Gbps 級）與 Kata virtio 在真實跨節點流量的表現【未實測】。
2. **runc 端絕對值受 offload inflate**：TSO/GSO 使 iperf 報數高於線速真實承載；相對比較有效，絕對值僅供參考。
3. **Kata→Kata 2.16 Gbps 的瓶頸分解未做**（vCPU 排程 vs virtio ring vs vhost 執行執行緒）；可用 `perf`／qemu trace 進一步定位【未實測】。
4. **GNP 封鎖 IMDS 的實測**：FR 已證實 GNP 對 Kata Pod 的 PodIP/Service 生效，但「GNP egress deny 169.254.169.254 對 Kata Pod 是否生效」未單獨測（屬 1.19a 範圍）【未實測】。
5. **Kata guest tmpfs 寫爆行為**：未實際把 /mem 寫到 994M 驗證 guest OOM／無 protection 的後果【未實測，根因已由 mount 選項確認】。
6. 量測為單輪（每方向 15s×2 輪），未做多次取中位；共享節點有 t-hf-test 等噪聲。

## 四、清理與產物

- 測試 ns `hy-test` 已刪除（含全部 Pod）；全叢集 0 個 hy-test 殘留（已驗證）。
- 未修改 repo 既有檔案；新增 `docs/WORKPKG-HY.md`（本檔）。
- 未寫入任何金鑰；IMDS session token 已截斷且 TTL 300s 過期。
- 未終止任何 EC2；`i-0eacd984ee9376403`（KVM worker）保留。

—— 工作包 HY 完（2026-12-16）。