# 工作包 IB：3.3／3.4 映像相容性再驗（5 節點含 KVM，大包重跑＋擴充）

- 執行日期：2026-12-16（CST，量測時點約 16:44–16:53）
- 執行者：WORKPKG-IB sub-agent
- 範圍：重跑 3.3 代表映像（redis／postgres／memcached／busybox／mongo）＋traefik 失敗重試；重跑 3.4 特殊映像（privileged／docker.sock／hostNetwork／hostPath／arm64-only／multi-arch／GPU）＋准入拒絕；全部在新加入的 KVM 節點（`hwyuan-worker-kvm`，`ip-172-31-6-23`，m8i.large）上驗證拉取與執行。
- KUBECONFIG：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`
- 上游：`docs/WORKPKG-AX.md`（3.3／3.4 前次）、`docs/WORKPKG-BU.md`＋`lab/IMG-COMPAT-2.md`（第二輪 10 映像，traefik NotFound）、`docs/WORKPKG-AV.md`（kata 因 t3.large 無 KVM 阻塞）、`docs/phase3/image-compat-plan.md`。
- 安全：測試只用自建 namespace（`img-ib-compat`、`img-ib-special`、`t-img-ib`），測完全數刪除並實查無殘留；未刪除或搬移任何檔案；所有輸出不含任何金鑰／凭證內容（postgres 測試環境變數為明文佔位值，非真实憑證）。

## 結論摘要

| 項 | 結果 |
|---|---|
| 3.3 映像相容性（KVM 節點重跑） | **PASS 6/6**：redis:7-alpine、postgres:16-alpine、memcached:1.6-alpine、busybox:1.36、mongo:7、traefik:v3.2 全部 1/1 Running 於 `ip-172-31-6-23`（新 KVM 節點）；功能煙霧測試全過（redis PING→PONG、memcached 1.6.47、PostgreSQL 16.16、mongo ping ok:1、traefik --version 正常輸出） |
| 3.3 traefik 前次失敗（BU） | **根因釐清＋已解除**：BU 用的是 `traefik/traefik:v3.2`（組織路徑，NotFound×3）；本輪改用 Docker Hub 官方路徑 `traefik:v3.2` 一次成功（拉取 6.639s／52.2MB、Running）。BU 未解決事項 1 可結案 |
| 3.4 特殊映像（受控 ns，無 tenant 標籤） | **全數符合判準**：privileged 可跑且量測到 `/dev/kvm` 可見（見下）；docker.sock hostPath 掛載成功但節點 containerd-only、无 socket（掛入的是空目錄）；hostNetwork pod 直接使用節點 IP（172.31.6.23）；arm64-only 映像被 containerd 拉取層明確拒絕（`no match for platform in manifest`）；multi-arch `alpine:3.20` 正確選 amd64（`uname -m`=x86_64）；GPU pod 正確 Pending（`0/5 nodes are available: 1 unschedulable, 4 Insufficient nvidia.com/gpu`），不誤排 |
| 3.4 准入拒絕（`t-img-ib`，tenant＋tier=shared 標籤） | **5/5 全數拒絕**：privileged、docker.sock hostPath、hostNetwork、hostPath /etc、非允許來源映像（nginx:latest）全部被拒，事件含政策名稱與原因 |
| 重大環境發現 | **KVM 節點有 `/dev/kvm`**：privileged pod 於 `ip-172-31-6-23` 可見 `/dev/kvm`（char 10,232、root:kvm 993）且 `/proc/cpuinfo` 有 4 個 vmx flag → WORKPKG-AV 阻塞的根因（t3.large 無 KVM）在 m8i.large 上不存在，kata 1.13–1.15 實測解鎖條件已具備（屬其他工作包範圍，本包僅記錄發現） |
| 阻塞 | 無 |

---

## 1. 環境確認（量測時點）

`kubectl get nodes`（5 節點全 Ready、DiskPressure 全 False）：

| 節點 | AWS 名稱／型號 | 私有 IP | 備註 |
|---|---|---|---|
| ip-172-31-8-178 | hwyuan-control（t3.large） | 172.31.8.178 | control-plane，unschedulable=true（taint NoSchedule） |
| ip-172-31-38-199 | hwyuan-worker-1（t3.large） | 172.31.38.199 | |
| ip-172-31-30-184 | hwyuan-worker-2（t3.large） | 172.31.30.184 | |
| ip-172-31-0-41 | hwyuan-worker-3（t3.large） | 172.31.0.41 | pool=shared label |
| **ip-172-31-6-23** | **hwyuan-worker-kvm（m8i.large）** | 172.31.6.23 | **本輪新節點**（AGE ~50m）；pool=shared；根碟 37.7G（可用 22.0G） |

節點位址以 `aws ec2 describe-instances` 為準（BL-057 註記，見 `docs/WORKPKG-GG.md` §2.1）；上表私有 IP 與 kubectl、AWS 兩邊一致。

准入政策現況（與 AX 時期相比的變化）：
- VAP 仍在：`tenant-host-isolation`、`tenant-image-source`、`tenant-runtimeclass-and-nodes`、`tenant-kata-annotations-and-svc`（binding 同名）。
- **Kyverno legacy ClusterPolicy（`shared-pool-validate`／`shared-pool-mutate`／`dedicated-validate`／`dedicated-mutate`）全部 READY=False**：「legacy kyverno.io policies are no longer supported」→ 實際 enforcement 已轉移到 VAP＋Kyverno ValidatingPolicy（`tenant-images` 以 `vpol.validate.kyverno.svc-fail` webhook 生效）。本輪實測拒絕路徑與此一致（見 §3）。

## 2. 3.3 映像相容性再驗（全部钉於 KVM 節點 `ip-172-31-6-23`）

namespace `img-ib-compat`，6 個 Deployment（無 PVC、含 requests/limits、nodeSelector 钉 KVM 節點）：

| Image | 結果 | 證據（kubelet 事件） |
|---|---|---|
| `redis:7-alpine` | **1/1 Running** | Pulled 2.416s／16,432,706 bytes；`redis-cli ping` → **PONG** |
| `postgres:16-alpine` | **1/1 Running** | Pulled 7.535s／119,022,384 bytes；`psql` → PostgreSQL 16.16（x86_64-pc-linux-musl） |
| `memcached:1.6-alpine` | **1/1 Running** | Pulled 2.034s／6,023,688 bytes；`memcached --version` → 1.6.47 |
| `busybox:1.36` | **1/1 Running** | already present on machine（KVM 節點已有快取） |
| `mongo:7` | **1/1 Running** | Pulled 15.425s／301,413,971 bytes；`mongosh` ping → `{ ok: 1 }` |
| `traefik:v3.2` | **1/1 Running** | Pulled 6.639s／52,156,969 bytes；`traefik --version` 正常輸出 |

**结论：6/6 於新 KVM 節點全數成功**；加上 AX（8）＋BU（9 成功）的累計，代表映像實測總計 **23 個映像次、21 個不同映像**（去重），遠超 ≥15 抽樣要求。KVM 節點根碟 37.7G（可用 22G），本輪總拉取約 495MB，無 DiskPressure 風險。

### 2.1 traefik 前次失敗根因（BU 未解決事項 1 結案）

- BU 使用 `traefik/traefik:v3.2`（Docker Hub 組織路徑 `traefik/traefik`）→ 3 次 NotFound。
- 本輪改用官方函式庫路徑 `traefik:v3.2`（等价 `docker.io/library/traefik:v3.2`）→ **一次拉取成功並 Running**。
- 判定：前次失敗為**映像路徑錯誤（repo 不存在该組織 tag）**，非 registry 連線或環境問題。BU 可標記resolved（本包未改 BU 檔案，僅於此記錄）。
- 過程備註：首版 manifest 用 `args: ["--help"]` 導致容器 exits→Completed→BackOff（映像本身拉取已成功）；改為 `command: ["sleep","3600"]` 後 1/1 Running。此為測試設計問題，不影響相容性判定。

## 3. 3.4 特殊映像測試

### 3.1 准入拒絕類（namespace `t-img-ib`，labels：`platform.hwyuan.uk/tenant: img-ib`＋`platform.hwyuan.uk/tier: shared`）— 5/5 PASS

| 案 | 測試 | 結果（實際拒絕訊息） |
|---|---|---|
| P1 | `privileged: true`（alpine:3.20） | **拒絕**：VAP `tenant-host-isolation`（binding 同名）「privileged 只在 kata runtime 或自己租戶的專屬節點允許」 |
| D1 | hostPath `/var/run/docker.sock` | **拒絕**：VAP `tenant-host-isolation`「共享池 Pod 不得掛載 hostPath 卷」 |
| H1 | `hostNetwork: true` | **拒絕**：VAP `tenant-host-isolation`「共享池 Pod 不得使用 hostNetwork／hostPID／hostIPC」 |
| H2 | hostPath `/etc` | **拒絕**：VAP `tenant-host-isolation`「共享池 Pod 不得掛載 hostPath 卷」 |
| S1 | 非允許來源映像 `nginx:latest` | **拒絕**：Kyverno ValidatingPolicy `tenant-images`（webhook `vpol.validate.kyverno.svc-fail`）「映像必須來自平台快取 ECR 前綴或自己租戶的 tenants/<tenant>/ repo，且以 digest（@sha256:...）參照」 |

所有拒絕均為 admission 層直接 forbidden（pod 物件未建立），事件含政策名稱與原因，符合判準。與 AX 時期相比：hostPath／hostNetwork／privileged 拒絕仍由 VAP 承担；映像來源拒絕由 Kyverno legacy ClusterPolicy 轉為 ValidatingPolicy `tenant-images`（legacy 政策已 READY=False）。

### 3.2 受控執行類（namespace `img-ib-special`，無 tenant 標籤，政策不套用）

| 案 | 測試 | 結果 | 備註 |
|---|---|---|---|
| P2 | privileged alpine 能力邊界（排至 KVM 節點） | **Running**；`CapEff: 000001ffffffffff`（全 capability）；`/dev` 完整可見，**含 `/dev/kvm`（char 10,232、root:kvm[993]）**；`/proc/cpuinfo` vmx flag ×4 | **本輪最重要發現**：見 §4 |
| D2 | docker.sock hostPath 掛載 | **掛載成功、pod Running**（排至 t3 worker `ip-172-31-0-41`）；但 `/var/run/docker.sock` 在容器內是**空目錄**（`NO_SOCKET`），節點 containerd-only 無 docker daemon | 同 AX 結論：無「可節點接管」實例；風險由准入政策（§3.1 D1）收緊覆蓋 |
| H1 | hostNetwork pod | **Running**；pod IP＝節點 IP `172.31.6.23` | 受控 ns 內可直接使用節點網路，事件與 IP 歸屬明確；租戶預設已被 §3.1 H1 擋下 |
| G1 | `nvidia.com/gpu: 1` 請求 | **Pending**，事件明瞭：`0/5 nodes are available: 1 node(s) were unschedulable, 4 Insufficient nvidia.com/gpu. preemption: ... not helpful` | 不誤排、不影響其他 workload；nvidia-device-plugin DS 存在但 nodeSelector `hwyuan.uk/node-class=gpu` 无匹配節點（DESIRED=0），叢集無 GPU 節點 |
| A1 | arm64-only `arm64v8/alpine:latest` | **明確失敗**：`Failed to pull image ... no match for platform in manifest: not found` → ImagePullBackOff | containerd 拉取層即拒絕（比 `exec format error` 更早），無 hung pod、事件可診斷為架構不符 |
| A2 | multi-arch `alpine:3.20` 選档 | **Running**，`uname -m` = `x86_64` | containerd 正確選 linux/amd64 |

## 4. 重大環境發現：KVM 節點具备硬體虛擬化（對 WORKPKG-AV 阻塞項的解鎖條件）

WORKPKG-AV 記錄 1.13–1.15 因「t3.large 無 `/dev/kvm`、Kata 4.x runtime-rs 硬編碼 `accel=kvm`」全部阻塞。本輪量測：

- 新節點 `hwyuan-worker-kvm`（`ip-172-31-6-23`，**m8i.large**，Intel Ice Lake，us-west-2c）為 RKE2 worker，已带 `katacontainers.io/kata-runtime=true`、`kata-deploy.katacontainers.io/default=true`、`pool=shared` labels，kata-deploy DS pod 在其上 Running。
- 受控 privileged pod 於該節點實測：`ls -la /dev/kvm` → `crw-rw---- 1 root 993 10, 232`（**存在**）；`grep -c vmx /proc/cpuinfo` → **4**。
- 對照：t3.large worker 无 `/dev/kvm`（AV 已証）。

**判定：在 `ip-172-31-6-23` 上 Kata sandbox 的 KVM 前置条件已成立**；WORKPKG-AV 阻塞的 1.13（privileged）／1.13a（卷語意）／1.13b（客體核心）／1.13d（overhead 校準）／1.14（效能基準）／1.15（Kata＋EBS＋CNI）理論上可在该節點重測。此為其他工作包（kata 實測包）的範圍，本包僅記錄發現與證據，**未執行任何 kata sandbox 測試**（避免与正在该節點跑測試的其他包互打；量測時該節點上有 `hy-test`／`hz-test` 等他人的 pod）。

附帶观察：控制節點 `ip-172-31-8-178` 為 unschedulable（taint `node-role.kubernetes.io/control-plane:NoSchedule`），故 GPU 排程訊息為「1 unschedulable＋4 Insufficient」。

## 5. 清理記錄

- `img-ib-compat`、`img-ib-special`、`t-img-ib` 三个 namespace 全數刪除；實查 `kubectl get ns`／`kubectl get pods -A` 無任何 `img-ib` 殘留（16:53 CST 確認）。
- 未動他人 namespace（`img-compat`（既有）、`hy-test`、`hz-test`、`t-hf-test`、`t-fb-test`、`fb-ctl-net`、kyverno、argocd、traefik、monitoring、logging、nvidia-device-plugin、velero 等）。
- 未刪除或搬移任何 repo 檔案；本包只新增 `docs/WORKPKG-IB.md`（本檔）＋scratch 區臨時檔（`img-ib-compat.yaml`、`img-ib-special.yaml`、`img-ib-tenant-denied.yaml`、`img-ib-evidence.txt`，於 `~/.hermes/profiles/mian/cache/scratch/`，非 repo）。
- 未寫入任何金鑰／凭證。

## 未解決事項

1. **1.2 全量項仍未做**：前 100 映像清單＋全量 crane 靜態檢查（本輪無 crane 工具）、R4（自建私有 registry ca_bundle）、R5（crane 端到端）未測——同 AX 未解決事項 3，非本包範圍。
2. **G2（GPU 映像拉取鏈＋device plugin 注入）未測**：叢集無 GPU 節點（nvidia-device-plugin DS DESired=0）；cuda 映像 >1GB 未拉取（避免磁碟壓力）。
3. **kata  실測（1.13–1.15）未在本包執行**：KVM 前置条件已具备（§4），但需由 kata 實測工作包在 `ip-172-31-6-23` 上執行，並注意該節點已有其他測試 workload。
4. **Kyverno legacy ClusterPolicy READY=False**：`shared-pool-validate` 等 4 條 legacy 政策未 enforcement（Kyverno 版本升級後不支援）；目前由 VAP＋ValidatingPolicy 覆蓋，但 `shared-pool-mutate`（注入 runtimeClassName）等 mutate 功能是否等価覆蓋，需平台包確認（本包只驗證 validate 路徑）。
5. **BU 未解決事項 1（traefik NotFound）已根因釐清**（§2.1：路徑錯誤，非環境問題）；BU 檔本包未改（不得修改既有档案之限制下，僅於此記錄供 owner 回填）。
6. `img-compat`（既有 ns）殘留狀態未在本包清理範圍（AX 未解決事項 6 同項）。

## 產出檔案

- 新增：`docs/WORKPKG-IB.md`（本檔）
- scratch（非 repo、可丟棄）：`~/.hermes/profiles/mian/cache/scratch/img-ib-{compat,special,tenant-denied}.yaml`、`img-ib-evidence.txt`（完整 pod/event 快照）
