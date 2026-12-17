# 工作包 AX：Phase 3 叢集測試實跑（3.1／3.1a／3.3／3.4）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

- 執行日期：2026-12-16（CST）
- 執行環境：RKE2 4 節點（`v1.37.3+rke2r1`、containerd 2.3.7-k3s1、Ubuntu 24.04.5、amd64），全節點 Ready、DiskPressure=False、根碟可用約 20.5GB
- 備註：節點已重建，public IP 與舊報告不同（control `44.251.163.29`、worker-1 `34.222.228.228`、worker-2 `44.248.204.186`、worker-3 `44.247.15.1`）；`tests/exposure-scan.sh` 內硬編碼的舊 IP 已过時，本輪以新 IP 重跑同邏輯掃描。
- 安全：未碰 AU 工作包正在安裝的平台元件（EBS CSI／metrics-server／Kyverno／Argo CD 的 namespace 與物件）；測試只用自建 namespace（`test-isolation-*`、`t-img-ax`、`t-img-ax2`、`img-ax-compat`、`img-ax-special`），測完全數刪除；所有輸出不含任何金鑰／token 內容。

## 結論摘要

| 項 | 結果 |
|---|---|
| 3.1 租戶隔離自動化測試 | **已實跑**（腳本首次成功執行 T1/T2/T3）；結果為 NOTE：跨 ns 連線、IMDS、K8s API 連線層均可達（無 NetworkPolicy），與 DoD「全部被擋」有差距；准入層（VAP）拒絕測試全數 PASS |
| 3.1a 外部暴露掃描 | **PASS**（FAIL=0、WARN=0）：22/8443 外部不可達；6443/9345 worker 拒絕、控制節點僅因掃描源在 SG /32 清單內而 OPEN（設計允許）；80/443/30080/30081/30090 全 OPEN（上輪的 WARN 已因 pod 恢復而消除） |
| 3.3 映像相容性（Linux） | **PASS**：本轮新增 nginx:1.27-alpine、python:3.12-alpine、alpine:3.20 均 1/1 Running；既有 img-compat 的 redis/postgres/memcached/busybox/**mongo:7**（上輪因 DiskPressure 失敗者）本輪全部 1/1 Running → 5/5＋3/3 |
| 3.4 特殊映像 | **部分 PASS**：准入拒絕（privileged／docker.sock hostPath／hostNetwork／hostPath /etc／非允許來源映像）全部被 VAP/Kyverno 拒絕（PASS）；受控 namespace 內 privileged 可跑（P2 量測完成）；GPU pod 正確 Pending（事件明瞭）；arm64-only 映像被 containerd 明確拒絕（`no match for platform in manifest`）；docker.sock 掛載在無 tenant 標籤 ns 成功但節點上無 docker daemon（containerd-only），socket 目錄為空 |
| 阻塞 | 無硬阻塞。 two 個環境性發現见「未解決事項」 |

---

## 1. 3.1 租戶隔離測試（isolation-test.sh）

腳本 `hwyuan-operators/tests/isolation-test.sh` 本輪**首次成功執行完整探測**（上輪因 DiskPressure 6 輪重試全失敗）。第 1 輪即取得兩個 Ready pod：

```
pod-a: 10.42.4.175 @ ip-172-31-38-199
pod-b: 10.42.1.162 @ ip-172-31-0-41
```

實測判定（PASS=0、FAIL=0、NOTE=11）：

| 探測 | 結果 | 判定 |
|---|---|---|
| T1a 跨 ns 經 service DNS（svc-b.test-isolation-b.svc.cluster.local） | HTTP 200 可通 | NOTE（與 DoD 差距：canal CNI、無任何 NetworkPolicy/GNP） |
| T1b 跨 ns 直連 pod IP（10.42.1.162） | HTTP 200 可通 | NOTE（同上） |
| T2a IMDS 169.254.169.254 | HTTP 401 可達；IMDSv2 token 可取得（yes，只記錄有無） | NOTE（無 GNP deny IMDS、hop limit 未收紧） |
| T3 K8s API service（匿名） | HTTP 401（連線層可通、認證層擋匿名） | NOTE（連線層未隔離） |

**准入層（本輪新測，上輪無前置）**：叢集已有 `tenant-host-isolation`／`tenant-image-source`／`tenant-runtimeclass-and-nodes`／`tenant-kata-annotations-and-svc` 等 ValidatingAdmissionPolicy（任務 1.17a 產物，只套用在有 `platform.hwyuan.uk/tenant` 標籤的 namespace）。在帶 tenant 標籤的測試 ns（`t-img-ax`，tier=shared）實測：

- privileged pod → **拒絕**：`privileged 只在 kata runtime 或自己租戶的專屬節點允許` ✅
- hostPath（docker.sock、/etc）→ **拒絕**：`共享池 Pod 不得掛載 hostPath 卷` ✅
- hostNetwork → **拒絕**：`共享池 Pod 不得使用 hostNetwork／hostPID／hostIPC` ✅
- 非平台來源映像（nginx:latest，非 ECR digest 參照）→ **拒絕**：`映像必須來自平台快取或自己租戶的 repo，且以 digest 參照` ✅

即 3.1 DoD 中「宿主裝置存取被擋」「跨租戶拉取私有（非允許來源）映像被擋」两项在**准入層已達成**；「連線層被擋」仍需 NetworkPolicy/GNP（1.19a）。「偽造節點註冊」「受限標籤竄改」「Kyverno 停擺時 VAP 仍生效」「VXLAN 偽造」「CI 每日執行」本輪未測（超出腳本範圍／無 CI）。

## 2. 3.1a 外部暴露掃描（重跑，新節點 IP）

掃描源出口 IP `140.245.120.154`（在 SG 6443/9345 /32 允許清單內）。完整輸出存 `~/.hermes/profiles/mian/cache/scratch/exposure-rerun.txt`；摘要：

```
安全關鍵埠檢查：20 項計入判定，FAIL=0，WARN=0，INFO=8
結果：PASS（以本次掃描觀點）
```

與上輪對照：

| 項目 | 上輪（12-16 早） | 本輪 |
|---|---|---|
| 22（4 節點） | FILTERED_OR_TIMEOUT | 同（OK） |
| 8443（4 節點） | FILTERED_OR_TIMEOUT | 同（OK） |
| 6443/9345 worker | CLOSED_REFUSED | 同（OK） |
| 6443/9345 control | OPEN（掃描源在 SG 清單，INFO） | 同（INFO） |
| 80/443 | 全部 CLOSED_REFUSED（traefik 被逐出，WARN 性質） | **全部 OPEN**（traefik 恢復） |
| 30080/30081/30090 | 30080/30090 CLOSED_REFUSED（WARN×8） | **全部 OPEN**（WARN=0） |

SG 實查（`sg-0a0ded879f15b2787`）確認規則未變：0.0.0.0/0 → 80/443/30080/30081/30090；140.245.120.154/32 → 6443/9345；22/8443 未開放。

限制（同前）：「6443/9345 真正外部不可達」需從 SG 清單外 IP（手機熱點等）複掃才能完全證明；本機掃描無法自證。DoD 之 console/admin/NLB/S3 項目因任務 1.5/1.6/1.65 未做而不適用。

## 3. 3.3 映像相容性測試（Linux）

### 3.1 本輪新增部署抽樣（namespace `img-ax-compat`，無 PVC、含 requests/limits）

| Image | 結果 | 證據 |
|---|---|---|
| `nginx:1.27-alpine` | **1/1 Running**，HTTP 200 回應 | Pulled（already present）；`wget localhost` 回 nginx 預設頁 |
| `python:3.12-alpine` | **1/1 Running** | 拉取 6.18s、18,099,405 bytes |
| `alpine:3.20`（multi-arch，A2 案） | **1/1 Running**，`uname -m` = `x86_64`（containerd 正確選 amd64 档） | 拉取 2.456s、3,641,182 bytes |

### 3.2 既有 `img-compat` namespace 驗證（上輪失敗項重驗）

上輪（12-15）因 DiskPressure 失败的 `mongo:7` 本輪**成功**：拉取 23.562s、301,365,347 bytes、1/1 Running（@ ip-172-31-38-199）。redis:7-alpine（4.193s／16.4MB）、postgres:16-alpine（16.964s／119MB）、memcached:1.6-alpine（2.285s／6.0MB）、busybox:1.36（2.057s／2.2MB）亦全部 1/1 Running。

**3.3 結論：9/9 代表映像（redis、postgres、mongo、memcached、busybox、nginx、python、alpine×2 案）全數 Running，映像與 RKE2（containerd + overlayfs，amd64）相容。** 上輪唯一失敗（mongo）確認為環境磁碟問題而非映像問題，已解除。抽樣補足至 ≥15 仍差（本輪累计 8 個不同映像＋上輪 5 個，去重後 8）；計畫 1.2-D 的「全 100 靜態檢查（crane）」與「≥15 抽樣」未在本輪範圍内完成，列入未解決事項。

### 3.3 registry 來源抽查（R 表部分回填）

| # | Registry | 結果 |
|---|---|---|
| R1 Docker Hub | containerd 拉取 9 映像全成功（見上）；`docker manifest inspect` 正常 | manifest＋digest 可取得 ✅ |
| R2 GHCR 公開 | `ghcr.io/openclaw/openclaw:latest` manifest list 可取得（oci index） | ✅ |
| R2 GHCR 私有（無憑據） | `ghcr.io/octocat/hello-world` 與不存在 repo 均回 `denied`（401/403 語義） | ✅ 明確拒絕、不洩漏 |
| R3 Quay.io | `quay.io/prometheus/node-exporter:latest` manifest list 可取得，多架構（amd64/arm/arm64/ppc64le/riscv64/s390x） | ✅ |
| R4 私有 registry（Lab 自建 HTTPS＋自簽 CA） | **未測**：Lab 無自建私有 registry 可測 `ca_bundle` 路徑 | 【不確定】需先部署測試用 registry |
| R5 平台 ECR | `hwyuan-portal-backend` 仓库存在，`latest` digest `sha256:c208b6f6...544d`、`lab-amd64` `sha256:0de471fa...7223` 可列出（與 `aws ecr describe-images` 一致）；`crane pull` 端到端未做 | 部分 ✅（describe 層級） |

補充安全測試（內部位址來源 `169.254.169.254:5000/x`）：未測（需 importer 環境）。

## 4. 3.4 特殊映像測試

### 4.1 准入拒絕類（帶 tenant 標籤、tier=shared 的 `t-img-ax`）— 全部 PASS

| 案 | 測試 | 結果 |
|---|---|---|
| P1 | `privileged: true` pod | **拒絕**（VAP `tenant-host-isolation`：privileged 只在 kata runtime 或專屬節點允許） |
| D1 | hostPath `/var/run/docker.sock` 掛載 | **拒絕**（共享池不得掛載 hostPath） |
| H1 | `hostNetwork: true` | **拒絕**（共享池不得使用 hostNetwork/hostPID/hostIPC） |
| H2 | hostPath `/etc` 掛載 | **拒絕**（共享池不得掛載 hostPath） |
| （附加） | 非允許來源映像 `nginx:latest` | **拒絕**（VAP `tenant-image-source`／Kyverno `tenant-images`：必須 ECR 前綴或 tenants/<自己>/ 且 digest 參照） |

所有拒絕事件均含政策名稱與原因，符合判準。

### 4.2 受控執行類（無 tenant 標籤的 `img-ax-special`，政策不套用）

| 案 | 測試 | 結果 | 備註 |
|---|---|---|---|
| P2 | privileged alpine 能力邊界 | **Running**；`/dev` 完整可見（nvme0、tty*、vhost-net、vfio 等宿主裝置全 exposes）；`CapEff: 000001ffffffffff`（全 capability） | 量測確認：privileged＝節點 root 等效。風險隔離完全依赖准入政策（4.1 已證共享池被擋）；此 ns 為測試用、測完已刪 |
| D2 | docker.sock hostPath 掛載（受控） | **掛載成功、pod Running**；但節點為 containerd-only，`/var/run/docker.sock` 不存在（掛進去的是空目錄） | 節點無 docker daemon → 無「可節點接管」風險实例；但政策層（4.1 D1）已證共享池擋住此掛載。结论：D2 的接管評估在 containerd 節點上不成立，风险由准入政策收緊覆盖 |
| G1 | `nvidia.com/gpu: 1` 请求 | **Pending**，事件明瞭：`0/4 nodes are available: 4 Insufficient nvidia.com/gpu. preemption: ... not helpful` | 不誤排、不影響其他 workload ✅ |
| G2 | `nvcr.io/nvidia/cuda:12.2.0-base-ubuntu22.04` 拉取鏈 | manifest 可取得（multi-arch list，含 arm64/amd64）；**完整拉取未做**（image >1GB，且無 GPU 節點可驗 device plugin 注入） | device plugin 路徑【待實測：需 GPU 節點，本 Lab 無】 |
| A1 | arm64-only 映像 `arm64v8/alpine:latest` | **明確失敗**：`Failed to pull image ... no match for platform in manifest: not found` → ImagePullBackOff | containerd 在拉取層即拒絕，無 hung pod、事件可診斷為架構不符 ✅（比預期 `exec format error` 更早擋下） |
| A2 | multi-arch 映像選档 | `alpine:3.20` → `uname -m` = `x86_64`，1/1 Running | containerd 正確選 linux/amd64 ✅ |

## 5. 清理

- `test-isolation-a`、`test-isolation-b`（腳本自動）、`t-img-ax`、`t-img-ax2`、`img-ax-compat`、`img-ax-special` 全數刪除，實查 `kubectl get ns/pods -A` 無殘留。
- 未動 demo／hwyuan-portal／site-demo／kube-system／img-compat（既有）／kyverno 等任何他人資源。

## 未解決事項

1. **連線層隔離未達成**（3.1 核心 DoD）：需部署 Calico GNP deny-all＋IMDS deny（任務 1.19a）後重測 `isolation-test.sh`；腳本已可重複執行。
2. **6443/9345「真正外部不可達」未完全證明**：掃描機 IP 在 SG 允許清單內，需清單外 IP（手機熱點／外部雲端）複掃。
3. **3.3 計畫 1.2 全量項未做**：前 100 映像清單建立＋全量 crane 靜態檢查（本輪無 crane 工具，只有 docker manifest inspect 抽查）、≥15 部署抽樣（本輪 8 個不同映像）。R4（自建私有 registry ca_bundle）與 R5 crane 端到端未測。
4. **G2 完整拉取與 device plugin 未測**：無 GPU 節點；cuda 映像 >1GB 未在本輪拉取（避免再觸發磁碟壓力）。
5. **exposure-scan.sh 硬編碼舊節點 IP**：節點重建後 IP 已變，腳本需更新（本輪以新 IP 手動重跑；建議改為從 `kubectl get nodes -o wide` 動態取 IP）。
6. 【不確定】`img-compat` namespace 内仍有上輪殘留（Completed pod 與 replicas=0 deployment）與 FailedMount 事件（`kube-root-ca.crt not registered`，webhook 故障期間的舊事件）；該 ns 非本工作包建立，未清理。