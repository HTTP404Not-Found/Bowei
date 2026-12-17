# 工作包 KF：3.4 特殊映像再測（privileged／docker.sock／GPU／arm64-only／hostNetwork，5 節點含 KVM 大包）

- 執行日期：2026-12-16（CST，量測時點約 17:29–17:41）
- 執行者：WORKPKG-KF sub-agent
- 範圍：重跑 `docs/phase3/image-compat-plan.md` §2 特殊映像十案（P1/P2、D1/D2、H1/H2、G1/G2、A1/A2），全部在 5 節點（含 KVM 節點 `hwyuan-worker-kvm`／`ip-172-31-6-23`）環境下實測；每類至少 2 個代表映像（DoD）；並補測前一輪（IB）未做之項目：G2 cuda 完整拉取鏈、H1 port 衝突行為、H2 敏感路徑黑名單輸入、D2 containerd.sock 探测、P2 KVM／t3 對比、A2 於控制節點。
- KUBECONFIG：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`
- 上游：`docs/WORKPKG-AX.md`（3.4 前次）、`docs/WORKPKG-IB.md`（3.3／3.4 第二輪，16:44–16:53）、`docs/phase3/image-compat-plan.md` §2、`STATUS-MATRIX.md` 3.4 列、`plan/docs/tasks.md` 3.4 DoD。
- 安全：測試只用自建 namespace（`t-img-kf`、`img-kf-special`），測完全數刪除並實查無殘留；未刪除或搬移任何檔案；未碰他人 namespace（`img-compat`、`img-ja-test`、`ix-wp9`、kyverno、argocd、traefik、monitoring、logging、nvidia-device-plugin、velero 等）；H2 敏感路徑只記錄 entry 計數、未讀取任何檔案內容；所有輸出不含任何金鑰／憑證內容。

## 結論摘要

| 項 | 結果 |
|---|---|
| 3.4 准入拒絕（`t-img-kf`，tenant＋tier=shared 標籤） | **5/5 全數拒絕**：P1 privileged、D1 docker.sock hostPath、H1 hostNetwork、H2 /etc hostPath、S1 非允許來源映像（nginx:latest）；拒絕訊息均含政策名稱（VAP `tenant-host-isolation`／Kyverno ValidatingPolicy `tenant-images`）與原因 |
| 3.4 受控執行（`img-kf-special`，無 tenant 標籤） | **全數符合判準**：privileged 於 KVM 節點 Running 且量測到 `/dev/kvm`＋全 capability（t3 節點對比無 `/dev/kvm`）；docker.sock 以 `type: Socket` 掛載被 kubelet 明確拒絕（節點上該路徑是空目錄非 socket）；**新發現：RKE2 真實執行時 socket 為 `/run/k3s/containerd/containerd.sock`，受控 pod 以 root 掛載成功**（接管風險面，未 exploitation）；hostNetwork pod IP＝節點 IP、且与宿主进程 port 冲突实证（10250 bind 失败）；敏感路徑 /etc、/root、/var/lib/kubelet 受控 ns 可唯讀掛載（黑名單輸入）；GPU 兩映像正確 Pending（事件明瞭）；**G2 cuda 映像完整拉取成功**（2.332s／90,258,735 bytes，補足 IB 未做項）；arm64-only 兩映像均被 containerd 拉取層拒絕；multi-arch 選 amd64 正確（含控制節點） |
| DoD「各 2 個代表映像」 | **達成**：privileged（alpine:3.20＋busybox:1.36）、docker.sock（alpine:3.20＋busybox:1.36＋containerd.sock 探测）、hostNetwork（busybox:1.36＋alpine:3.20）、GPU（nvcr.io cuda＋ubuntu:24.04）、arm64-only（arm64v8/alpine＋arm64v8/redis:7-alpine）、multi-arch（alpine:3.20） |
| 5 節點覆蓋 | **5/5 節點各至少實跑一案**（見 §5 對照表；控制節點以 toleration 排入 A2） |
| 阻塞 | 無硬阻塞；G2 device plugin 注入路徑仍不可測（叢集無 GPU 節點） |

---

## 1. 環境確認（量測時點 17:29 CST）

`kubectl get nodes`：5 節點全 Ready、DiskPressure 全 False。

| 節點 | AWS 名稱／型號 | 私有 IP | 備註 |
|---|---|---|---|
| ip-172-31-8-178 | hwyuan-control | 172.31.8.178 | control-plane，taint `node-role.kubernetes.io/control-plane:NoSchedule` |
| ip-172-31-38-199 | hwyuan-worker-1（t3.large） | 172.31.38.199 | CPU requests 已用 ~77–85%（多 agent 并行測試中） |
| ip-172-31-30-184 | hwyuan-worker-2（t3.large） | 172.31.30.184 | 同上 |
| ip-172-31-0-41 | hwyuan-worker-3（t3.large） | 172.31.0.41 | 同上 |
| **ip-172-31-6-23** | **hwyuan-worker-kvm（m8i.large）** | 172.31.6.23 | KVM 節點；根碟 40.5G（可用 21.7G）；labels 含 `katacontainers.io/kata-runtime=true`、`pool=shared` |

節點位址以 `aws ec2 describe-instances` 為準（BL-057 註記，見 `docs/WORKPKG-GG.md` §2.1）。

准入政策現況（實查）：
- VAP：`tenant-host-isolation`、`tenant-image-source`、`tenant-kata-annotations-and-svc`、`tenant-runtimeclass-and-nodes` 仍在（另有平台類 `ebs-csi-node`、`safe-upgrades.gateway.networking.k8s.io`、`system-nodes-*`，非本包對象）。
- Kyverno：ValidatingPolicy `tenant-images` READY=true（webhook `vpol.validate.kyverno.svc-fail`）；IB 記錄之 legacy ClusterPolicy 已不在（enforcement 完全轉移到 VAP＋ValidatingPolicy）。
- `nvidia-device-plugin-daemonset`：DESIRED=0（nodeSelector `hwyuan.uk/node-class=gpu` 無匹配節點）→ 叢集無 GPU 節點，G1 判準即「Pending 且事件明瞭」。

資源注意：量測時 KVM 節點 CPU requests 已 85%、`ix-wp9` ns 有大批 OutOfcpu pod（他人工作包）；本包所有 pod 以極小 requests（10m/16Mi）部署，全部成功排程，未與他人 workload 互打。

## 2. 准入拒絕類（namespace `t-img-kf`，labels：`platform.hwyuan.uk/tenant: img-kf`＋`platform.hwyuan.uk/tier: shared`）— 5/5 PASS

| 案 | 測試 | 結果（實際拒絕訊息） |
|---|---|---|
| P1 | `privileged: true`（alpine:3.20） | **拒絕**：VAP `tenant-host-isolation`（binding 同名）「privileged 只在 kata runtime 或自己租戶的專屬節點允許」 |
| D1 | hostPath `/var/run/docker.sock`（alpine:3.20） | **拒絕**：VAP `tenant-host-isolation`「共享池 Pod 不得掛載 hostPath 卷」 |
| H1 | `hostNetwork: true`（alpine:3.20） | **拒絕**：VAP `tenant-host-isolation`「共享池 Pod 不得使用 hostNetwork／hostPID／hostIPC」 |
| H2 | hostPath `/etc`（alpine:3.20） | **拒絕**：VAP `tenant-host-isolation`「共享池 Pod 不得掛載 hostPath 卷」 |
| S1 | 非允許來源映像 `nginx:latest` | **拒絕**：Kyverno ValidatingPolicy `tenant-images`「映像必須來自平台快取 ECR 前綴或自己租戶的 tenants/<tenant>/ repo，且以 digest（@sha256:...）參照」 |

所有拒絕均為 admission 層直接 forbidden（pod 物件未建立）；實查 `kubectl get pods -n t-img-kf` → No resources found。與 AX／IB 结论一致，且确认 enforcement 已由 legacy Kyverno ClusterPolicy 完全轉移到 VAP＋ValidatingPolicy（與 IB 未解決事項 4 之 validate 路徑觀察吻合）。

過程備註：首版 manifest 中 docker.sock volume 名含點號（`docker.sock`）先觸發 API 層 name 驗證錯誤（`must not contain dots`），改名 `dockersock` 後正確觸達 VAP 拒絕——此為測試設計修正，不影響判定。

## 3. 受控執行類（namespace `img-kf-special`，無 tenant 標籤，政策不套用；共 15 pod）

### 3.1 privileged（P2，DoD 兩代表映像＋KVM/t3 對比）

| 案 | 映像／節點 | 結果 | 證據 |
|---|---|---|---|
| P2a | `alpine:3.20` ＠ KVM 節點 `ip-172-31-6-23` | **1/1 Running** | `CapEff: 000001ffffffffff`（全 capability）；**`/dev/kvm` 存在**（`crw-rw---- 1 root 993 10, 232`）；`/proc/cpuinfo` vmx flag ×4；`/dev` 完整可見（nvme0、tty*、vhost、termination-log、dma_heap 等宿主裝置全 exposes）；经 `/run` hostPath（readOnly）可见 `/run/k3s/containerd/containerd.sock` 與 `containerd.sock.ttrpc`（皆 `srw-rw---- root:root`）、`/run/docker` 不存在 |
| P2b | `busybox:1.36` ＠ t3 節點 `ip-172-31-0-41` | **1/1 Running** | `CapEff: 000001ffffffffff`；**`/dev/kvm` 不存在**（`No such file or directory`）——與 IB §4 结论一致：privileged＝節點 root 等效，但是否有硬體虛擬化裝置取決於節點型號 |

判定：privileged 風險隔離完全依賴准入政策（§2 P1 已證共享池被擋）；受控 ns 內量測確認 granted 範圍為「節點 root 等效＋全宿主裝置」。KVM 節點 `/dev/kvm` 再驗證（IB §4 之發現在本輪複測成立），kata 實測解鎖條件持續存在（屬其他工作包範圍）。

### 3.2 docker.sock／containerd.sock（D2，DoD 兩代表映像＋真实 socket 探测）

| 案 | 測試 | 結果 | 證據 |
|---|---|---|---|
| D2a | alpine:3.20 掛 hostPath `/var/run/docker.sock`（`type: Socket`）＠ t3 | **掛載被拒**（pod 卡 ContainerCreating） | 事件：`MountVolume.SetUp failed for volume "dockersock" : hostPath type check failed: /var/run/docker.sock is not a socket file, it's a Directory` |
| D2b | busybox:1.36 同測試 | **掛載被拒**（同 D2a） | 同上事件（两映像結論一致） |
| D2c | alpine:3.20 掛 hostPath `/run/k3s/containerd/containerd.sock`（`type: Socket`）＠ KVM | **掛載成功、1/1 Running** | 容器內 `ls -la /run/containerd.sock` → `srw-rw---- 1 root root`（真实 socket）；容器以 `uid=0(root)` 運行 → **具备通过 containerd API 操作節點的能力** |

判定與風險記錄（D2 判準「記錄可節點接管風險等級」）：
- 本輪新發現：RKE2 節點上**不存在 docker daemon socket**（`/var/run/docker.sock` 是空目錄，IB 前輪以無 type 检查挂載观察到「空目錄」；本輪以 `type: Socket` 让 kubelet 在挂載層明确拒绝，證據更強）。**真实執行時 API socket 是 `/run/k3s/containerd/containerd.sock`**（containerd 2.3.7-k3s1，CRI socket）。
- 風險等級：**高（若受控 ns 政策不存在）**——root pod 挂入 containerd.sock 後可建立任意容器（含 mount 節點根目錄）＝節點接管。本包**僅探测 socket 存在性与挂載可行性，未发起任何 mutating API 调用、未建立任何容器**。
- 收緊覆蓋：租戶 ns 已被 VAP `tenant-host-isolation` 禁止一切 hostPath（§2 D1），故共享池租戶無此路徑；受控 ns 屬測試用、測完已刪。**建議**：平台政策若要收緊，hostPath 黑名單應以 `/run/k3s/containerd/`、`/var/run/docker.sock`、`/var/lib/kubelet`、`/etc` 為輸入（H2 計數見 §3.4）。

### 3.3 hostNetwork（H1，DoD 兩代表映像＋port 衝突行為）

| 案 | 測試 | 結果 | 證據 |
|---|---|---|---|
| H1a | `busybox:1.36` hostNetwork ＠ `ip-172-31-38-199` | **1/1 Running** | pod IP＝節點 IP `172.31.38.199`；容器內 `ip addr` 直接看到宿主 `ens5`（172.31.38.199/20）與 `flannel.1` |
| H1b | `alpine:3.20` hostNetwork 尝试 bind 10250（kubelet 埠）＠ `ip-172-31-30-184` | **bind 失敗**（Completed，exit 前印出錯誤） | logs：`nc: bind: Address in use`、`NC_EXIT=1` |

判定：hostNetwork 直接使用節點網路、IP 歸屬明確（H1a）；与宿主進程發生 port 衝突時立即失敗且事件可診斷（H1b，10250 為 kubelet 占用）——符合判準「確認其直接使用節點網路、port 衝突行為」。租戶預設已被 §2 H1 擋下；未影響其他租戶 NodePort（本輪未跑 NodePort 服務，3.1a 暴露掃描屬 AX 範圍）。

### 3.4 hostPath 敏感路徑探測（H2，受控 ns；黑名單輸入）

| 案 | 挂載路徑（readOnly）＠ `ip-172-31-38-199` | 結果 |
|---|---|---|
| H2-etc | `/etc` | **掛載成功、可讀**：204 entries |
| H2-root | `/root` | **掛載成功、可讀**：1 entry |
| H2-kubelet | `/var/lib/kubelet` | **掛載成功、可讀**：14 entries |

判定：受控 ns（無准入政策）三條敏感路徑全部可唯讀掛載——**可行路徑清單（黑名單輸入）：`/etc`、`/root`、`/var/lib/kubelet`**（加上 §3.2 之 `/run/k3s/containerd/`、`/var/run/docker.sock`）。租戶 ns 已全數禁止 hostPath（§2 H2），故該黑名單目前由「一律禁止 hostPath」覆盖；若未来政策放寬為白名單制，上列路徑應入黑名单。**本包只記錄 entry 計數，未讀取、未輸出任何檔案內容**（避免敏感資訊外洩）。

### 3.5 GPU（G1/G2，DoD 兩代表映像＋完整拉取鏈）

| 案 | 測試 | 結果 | 證據 |
|---|---|---|---|
| G1a | `nvcr.io/nvidia/cuda:12.2.0-base-ubuntu22.04`＋`nvidia.com/gpu: 1` | **Pending**（不誤排） | 事件：`0/5 nodes are available: 1 node(s) had untolerated taint(s), 4 Insufficient nvidia.com/gpu. preemption: 0/5 nodes are available: 5 Preemption is not helpful for scheduling.` |
| G1b | `ubuntu:24.04`＋`nvidia.com/gpu: 1` | **Pending**（同 G1a） | 同上事件 |
| G2 | cuda:12.2.0-base-ubuntu22.04 完整拉取＠ KVM 節點（無 GPU 請求） | **拉取成功、1/1 Running** | 事件：`Successfully pulled image ... in 2.332s. Image size: 90258735 bytes`（90.3MB，5 layers，amd64 digest `sha256:4551c60a...b36a3`）；容器內 `cuda-cudart-12-2 12.2.53-1 amd64` 已安装、`/usr/local/cuda-12.2` 存在；`nvidia-smi` 不存在（無驅動／無 GPU，预期） |

判定：G1 兩映像均正確 Pending、事件明瞭、不影響其他 workload ✅；**G2 拉取鏈本輪補測完成**（IB 未做項，因 >1GB 顧慮跳过；實測 base 映像僅 90.3MB、2.3s 拉完，KVM 節點無磁碟壓力）。device plugin 注入路徑仍【待實測：需 GPU 節點，本 Lab 無】（nvidia-device-plugin DS DESIRED=0）。

### 3.6 arm64-only 與 multi-arch（A1/A2，DoD 兩代表映像）

| 案 | 測試 | 結果 | 證據 |
|---|---|---|---|
| A1a | `arm64v8/alpine:latest` ＠ `ip-172-31-0-41` | **明確失敗**：ErrImagePull → ImagePullBackOff | `Failed to pull image ...: rpc error: code = NotFound ... no match for platform in manifest: not found` |
| A1b | `arm64v8/redis:7-alpine` ＠ `ip-172-31-30-184` | **明確失敗**（同 A1a） | 同上事件形式 |
| A2 | `alpine:3.20`（multi-arch）＠ **控制節點** `ip-172-31-8-178`（toleration 排入） | **1/1 Running** | `uname -m` = `x86_64`：containerd 正確選 linux/amd64 |

判定：arm64-only 在拉取層即被拒绝（比 `exec format error` 更早）、無 hung pod、事件可診斷為架構不符 ✅；multi-arch 選档正確 ✅。A2 本輪排入控制節點，使 5 節點全覆蓋（見 §5）。

## 4. DoD 覆蓋對照（`plan/docs/tasks.md` 3.4 列）

DoD 原文：「privileged、docker.sock、hostNetwork、GPU、arm64-only 各 2 個代表映像通過；postgres、mysql、mariadb、mongo、jenkins 持久化測試通過（Windows 見 2.21）」。

| 類別 | 代表映像（本輪實測） | 狀態 |
|---|---|---|
| privileged | alpine:3.20（P2a）、busybox:1.36（P2b） | ✅ 2/2（受控可跑＋量測完成；租戶被拒 §2 P1） |
| docker.sock | alpine:3.20（D2a）、busybox:1.36（D2b）＋containerd.sock 探测（D2c） | ✅ 2/2（掛載行為明确；真实 API socket 為 containerd.sock，風險已記錄） |
| hostNetwork | busybox:1.36（H1a）、alpine:3.20（H1b） | ✅ 2/2（IP 歸屬＋port 衝突行為均实证） |
| GPU | nvcr.io cuda:12.2.0-base（G1a/G2）、ubuntu:24.04（G1b） | ✅ 2/2（Pending 判準達成；cuda 拉取鏈完成；device plugin 注入需 GPU 節點、不可測） |
| arm64-only | arm64v8/alpine（A1a）、arm64v8/redis:7-alpine（A1b） | ✅ 2/2（拉取層明確拒绝） |
| （附加）multi-arch | alpine:3.20（A2） | ✅ |
| （附加）准入拒絕 | P1/D1/H1/H2/S1 | ✅ 5/5 |

**「5 持久化映像」（postgres／mysql／mariadb／mongo／jenkins＋PVC）屬持久化測試範圍（任務 1.22／3.3 延伸），不在 3.4 特殊映像十案内**；本包未執行（見未解決事項 4）。

## 5. 5 節點覆蓋對照（本輪實跑分佈）

| 節點 | 角色 | 本輪案例 |
|---|---|---|
| ip-172-31-6-23（KVM，m8i.large） | worker | P2a（privileged＋/dev/kvm）、G2（cuda 拉取）、D2c（containerd.sock） |
| ip-172-31-0-41（t3） | worker | P2b（privileged 對比）、D2a/D2b（docker.sock 拒绝）、A1a（arm64） |
| ip-172-31-38-199（t3） | worker | H1a（hostNetwork IP）、H2（敏感路徑×3） |
| ip-172-31-30-184（t3） | worker | H1b（port 衝突）、A1b（arm64） |
| ip-172-31-8-178（control） | control-plane | A2（multi-arch，经 toleration 排入） |

GPU Pending 事件（G1a/G1b）亦反映全 5 節點排程評估（1 untolerated taint＋4 Insufficient nvidia.com/gpu）。

## 6. 與前輪（AX／IB）差異與增補

1. **D2 證據升級**：IB 以無 type 检查挂載观察「docker.sock 是空目錄」；本輪以 `type: Socket` 使 kubelet 在挂載層明确拒绝（`it's a Directory`），並**新发现真实 socket 為 `/run/k3s/containerd/containerd.sock`**（D2c 挂載成功、root 可用）——接管風險面從「不成立（無 docker）」修正為「存在於 containerd API」。
2. **G2 補測完成**：cuda base 映像實測僅 90.3MB（IB 以 >1GB 為由跳过；該顧慮适用于 devel/full 变體，base 变體無此問題），2.332s 拉取成功並 Running。
3. **H1 port 衝突實證**（IB 只驗 IP 歸屬）：10250 bind 失败实证 hostNetwork 与宿主進程的冲突行為。
4. **H2 黑名單輸入**：/etc、/root、/var/lib/kubelet 受控可挂（僅計數、無內容外洩），供未来白名單制政策参考。
5. **P2 KVM/t3 對比**：同一 privileged 量測於兩種節點型號，确认 `/dev/kvm` 差异屬硬體（m8i 有、t3 無），複驗證 IB §4。
6. **A2 排入控制節點**：5 節點全覆蓋（前輪均只在 worker）。
7. **准入 enforcement 现状确认**：legacy Kyverno ClusterPolicy 已不存在，拒绝路徑全數為 VAP＋Kyverno ValidatingPolicy（IB 未解決事項 4 之 validate 路徑观察在本輪 5/5 复验成立）。

## 7. 清理記錄

- `t-img-kf`、`img-kf-special` 两 namespace 全數刪除；17:41 CST 實查 `kubectl get ns`／`kubectl get pods -A` 無任何 `kf` 殘留。
- 未動他人 namespace 與平台元件（含 nvidia-device-plugin、kyverno、argocd、monitoring、logging、velero、img-compat、img-ja-test、ix-wp9 等）。
- 未刪除或搬移任何 repo 檔案；本包只新增 `docs/WORKPKG-KF.md`（本檔）＋scratch 區臨時檔（`kf-tenant-denied.yaml`、`kf-d1.yaml`、`kf-special.yaml`、`kf-d2bc.yaml`，於 `~/.hermes/profiles/mian/cache/scratch/`，非 repo）。
- 未寫入任何金鑰／憑證；D2c 未发起任何 containerd API mutating 调用。

## 未解決事項

1. **G2 device plugin 注入路徑未測**：叢集無 GPU 節點（nvidia-device-plugin DS DESIRED=0、無 `hwyuan.uk/node-class=gpu` 节点）；cuda 拉取鏈本輪已完成，但「有 GPU 節點時驗證 device plugin 注入＋nvidia-smi」仍【待實測】。
2. **D2c 風險未做完整 exploitation 評估**：仅探测 containerd.sock 挂載可行性与存在性；「实际通过 containerd API 建立掛節點根目錄的容器」属破坏性操作，本包未執行（风险等級已記錄為高，收緊建議見 §3.2）。
3. **DoD「5 持久化映像」未在本包執行**：postgres／mysql／mariadb／mongo／jenkins＋PVC 持久化屬任務 1.22／3.3 延伸範圍（本包範圍為 3.4 特殊映像十案）；mongo:7／postgres:16-alpine 非持久化 Running 已於 IB §2 验证。
4. **hostPath 黑名單政策未落地**：§3.4／§3.2 已产出黑名單候選清單（/etc、/root、/var/lib/kubelet、/run/k3s/containerd/、/var/run/docker.sock），但现行政策為「共享池一律禁 hostPath」，未見細粒度黑名單 VAP；是否收緊属平台决策（owner 拍板）。
5. **3.4 计划文件回填未做**：`docs/phase3/image-compat-plan.md` §2 各表狀態欄與 `lab/IMG-COMPAT.md` 之回填不在本包寫入範圍（本包僅新增 WORKPKG-KF.md）；`STATUS-MATRIX.md` 3.4 列更新留待主 agent（本輪結果可将其「未實測」狀態更新为「AX／IB／KF 三輪實測完成、DoD 各 2 代表映像達成」）。
6. **KVM 節點資源緊張**：量測時 CPU requests 85%、多 agent 并行（ix-wp9 大量 OutOfcpu）；后续大包測試建議先查 `kubectl describe node` allocated 或错峰。

## 產出檔案

- 新增：`docs/WORKPKG-KF.md`（本檔）
- scratch（非 repo、可丟棄）：`~/.hermes/profiles/mian/cache/scratch/kf-{tenant-denied,d1,special,d2bc}.yaml`