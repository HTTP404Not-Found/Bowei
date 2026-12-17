# 評估：Sysbox 節點池（任務 2.8）

> 版本：v0.1（2026-12-16）｜DoD（tasks.md 第 316–317 行）：比較 Sysbox 與 Kata＋dind 在 docker.sock 類映像的相容性與成本。
> 狀態標記：【未實測】＝未在環境中驗證；【推定】＝建議值，與實際不符時以實際為準。

## 1. 目的

平台共享池目前以 Kata Containers 提供 VM 級隔離。部分租戶映像需要 docker.sock（Docker-in-Docker 类需求，如 CI、自建 registry 工具）。本評估回答：是否引入 Sysbox 作为第二種節點池，以更低成本支援 docker.sock 類映像，並比較其與 Kata＋dind 的相容性與成本。

## 2. 背景事實

- Kata：每個 Pod 一個轻量 VM，隔离最强；但 docker.sock 需求需在 VM 內跑 dind，内存与启动开销较高【推定：依既有 Kata 設計】。
- Sysbox（Nestyves 出品）：以 runc＋核心修补（如 AppArmor、seccomp、特殊 mount）让「容器内的系统级守护进程（含 Docker daemon）」可运行，不需 VM；官方定位即 dind／systemd 类工作负载【推定：依 Sysbox 官方定位，未在本環境實測】。
- Sysbox 的隔离本质是「核心共享的强化容器」，弱于 Kata 的 VM 边界；对多租户平台是安全等级取舍【推定】。
- Learner Lab 限制：Sysbox 需修改节点核心／安装 sysbox 运行时；在 Academy 环境的自管节点上可行性【未実測】。

## 3. 方案比較表

| 面向 | Kata＋dind | Sysbox 節點池 |
|---|---|---|
| 隔离边界 | VM（最强） | 强化容器（共享核心）【推定】 |
| docker.sock 相容性 | 需 VM 内跑 dockerd；相容但重 | 原生设计目标，预期相容性较好【未実測】 |
| 内存开销 | 每 Pod VM 开销大 | 接近原生容器，开销小【推定】 |
| 启动速度 | VM 启动秒级 | 接近 runc【推定】 |
| 节点改造 | 无（Kata 已部署） | 需安装 sysbox-runtime、调整内核参数【未実測】 |
| 多租户风险 | 低 | 中：共享核心，逃逸面大于 Kata【推定】 |
| 成本 | 较高（内存放大） | 较低（密度高）【推定】 |
| 维护面 | 既有 | 新增运行时与版本跟踪 |

## 4. 建議

- 【推定】维持 Kata 为默认共享池；仅当「docker.sock 类映像需求量大、Kata＋dind 成本不可接受」时，评估独立 Sysbox 节点池，且该池只开放给信任分级较高的租戶，并载明隔离等级差异。
- 【推定】若实测，先在一个专用测试节点装 sysbox-runtime，跑 docker.sock 代表映像（docker:dind、含 docker CLI 的 CI 映像）验证相容性，再决定是否产品化。

## 5. 未验证事项（全部【未実測】）

1. Sysbox 在 us-west-2 自管 EC2 节点（Learner Lab 机型限制下）的安装可行性。
2. docker.sock 代表映像清单与实际相容率。
3. Sysbox 与既有 Kyverno／准入政策的互动（是否需要额外拒绝规则）。
4. 密度与成本的实际量测数据（本文件无数字，需实测回填）。
5. Sysbox 上游维护状态与授权（Nestyves 已被 Docker 收购，产品方向需确认【推定：需查证】）。

## 6. 结论状态

本文件为评估设计，尚无实测数据；任务 2.8 标记 `[待実測]`，维持未完成状态，待上述 §5 各项实测后更新。

## 7. 追記：Kata＋dind 對照側已有實測數據（2026-12-16，WORKPKG-MY 對照）

比較表的 **Kata＋dind 側**已不再是【推定】——后续工作包已提供集群實測，供 Sysbox 側未來实测時直接對照：

- **WORKPKG-IE（1.23 dind 集群實測）**：dind sidecar 渲染正確；runc 對照組 app 端 `docker ps/build/run` 全通；Kata Pod 於租戶 ns 經 VAP 例外准入、dind 容器內 `docker ps/build/run` 全通。發現 **BUG-IE-5**（dind 未設 `DOCKER_TLS_CERTDIR=""` → 2376 對外傾聽，違反 DoD；WORKPKG-LT 已修模板＋回規 unittest，待集群重驗）與 **BUG-IE-6**（Kata virtiofs 共用 emptyDir unix socket 不通 → workaround：docker 指令在 dind 容器內執行；改 TCP＋TLS 與 DoD 禁 2375/2376 矛盾，需 owner 裁決）。
- **WORKPKG-KF（3.4 docker.sock 再測）**：RKE2 節點真實執行時 socket 為 `/run/k3s/containerd/containerd.sock`（非 docker.sock；節點上該路徑是空目錄）→ 受控 pod 以 root 掛載 `type: Socket` 成功（接管風險面已記錄）。Sysbox 方案落地時此路徑差異須一併評估。
- **WORKPKG-LP（成本側）**：Kata overhead 定價係數推算完成——RC 帳面 320Mi／250m × 3.10 成本模型 ≈ **$12.68/月/Pod**（m8i.large 基準；t3.large $9.96）；基準係數 K＝1.2。Sysbox「接近原生容器、开销小【推定】」的成本優勢主張，未來实测時可與此數字直接對比。
- **KVM 硬件已到位**：`hwyuan-worker-kvm`（m8i.large，含 `/dev/kvm`）已加入叢集（WORKPKG-IB 發現）——Kata 側阻斷已解除，Sysbox 對照實驗的硬件前提已具備。

**判定（WORKPKG-MY）**：Sysbox 側仍全部【未實測】（§5 各项未動）→ 任务 2.8 维持「部分」；但 §3 比較表之 Kata＋dind 欄位自本节起有實測依據。

## 8. 更新（2026-12-16 晚，WORKPKG-OC 對照回填：WORKPKG-LD Sysbox 專屬節點實測）

LD 已完成 Sysbox 側實測（下列為狀態更新；§2／§5 原文保留未改）：

- **安裝可行性（原 §5-1）→ 已實測**：Sysbox CE v0.7.2 经 SSM 装於專屬節點 `hwyuan-worker-kvm`（m8i.large、Ubuntu 24.04.5、containerd 2.3.7-k3s1），runc drop-in（`config-v3.toml.d/10-sysbox.toml`，`enable_unprivileged_ports=false`、`enable_unprivileged_icmp=false`）＋`RuntimeClass/sysbox` 註冊成功。
- **§2 敘述更正**：原文「Sysbox 需修改节点核心」——實測 **stock kernel 7.0.0-1021-aws 即可、免補丁**；KVM 非必需。
- **docker.sock 代表映像相容率（原 §5-2）→ 部分實測**：alpine ✅；docker:27-dind 標準 entrypoint ❌；巢狀 `--network=none` ✅；巢狀 bridge ⚠️（NET_FAIL）；巢狀 `--network=host` ❌（`netlink socket: operation not permitted`）；Pod sysctls ❌；Kata 基線 ✅。
- **密度與成本（原 §5-4）→ 部分實測**：dind 稳態内存 Sysbox 43Mi vs Kata＋dind 227Mi（≈5 倍差）；ready ~8–10s vs ~7s。密度壓測未做。
- **Kyverno 互動（原 §5-3）、上游維護狀態（原 §5-5）→ 仍無實測**。
- **結論**：巢狀容器網路不相容＋隔離弱於 Kata → 维持 Kata＋dind 為 docker.sock 類工作负载 default；Sysbox 僅於「巢狀容器不需對外網路、或内存密度／成本敏感」場景引入；worker-kvm 保留既有 Sysbox CE 0.7.2 配置。任務 2.8 维持「部分」（與矩陣 v11 判定一致）。

## 9. 追記：UA14 live 集群煙霧重測（2026-12-17；WORKPKG-UA14）

UA14 在 live 集群（RKE2 v1.37.3+rke2r1，5 節點）對 `RuntimeClass/sysbox` 做煙霧重測，**2 次尝试均失敗、錯誤完全一致**（未達 3 次上限即停手，因根因已定位且修復需改節點配置、超出本工作包「只動 docs/evaluations/**」範圍）：

- **失敗現象**：Pod（`efs-cb-test/sysbox-smoke-ua14`、`sysbox-smoke2-ua14`，alpine:3.20、`runtimeClassName: sysbox`）全程 Pending，events  repetitively 出現：
  ```
  FailedCreatePodSandBox: failed to start sandbox …: failed to create containerd task:
  OCI runtime create failed: container_linux.go:439: starting container process caused:
  process_linux.go:607: container init caused: write sysctl key
  net.ipv4.ip_unprivileged_port_start: write /proc/sys/net/ipv4/ip_unprivileged_port_start:
  permission denied
  ```
- **環境事實（SSM 實查 `ip-172-31-6-23`／m8i.large／i-0eacd984ee9376403）**：sysbox CE 0.7.2 已安裝、`systemctl is-active sysbox` → active、`sysbox-mgr`(pid 580)／`sysbox-fs`(pid 855) 运行中、`/usr/bin/sysbox-runc` 存在（18,543,224 bytes）→ **非服務層故障**。
- **已排除因素**：Kyverno `shared-pool-mutate-cel`／`dedicated-mutate-cel` 只注入 `runtimeClassName=kata`＋nodeSelector＋toleration，**無任何 sysctls 注入**；測試 Pod spec 的 `securityContext` 為空、無 sysctls。
- **根線索【推定】**：live drop-in `/var/lib/rancher/rke2/agent/etc/containerd/config-v3.toml.d/10-sysbox.toml`（mtime 2026-12-16 17:13）現值為 `enable_unprivileged_ports = true`／`enable_unprivileged_icmp = true`；而 §8 記載 LD 測通時該值為 **`false`**。`docs/WORKPKG-RH1.md`（L11/22/27/126）記錄 RH1 為修復 whoami（bind :80）CrashLoop 將該值由 false 改回 true，`docs/WORKPKG-RB-RECOVERY.md` L93 亦預言「移除／改動会影响 sysbox RuntimeClass 使用」。時間線（LD 測通 09:52Z → RH1 改值 17:13 → UA14 重測失敗）與此一致；**未做受控 A/B（改回 false 重測）證實**，故標【推定】。
- **影響**：`enable_unprivileged_ports=true`（集群級、whoami 等常規 Pod 绑定 :80 所需）與 sysbox-runc sandbox 建立衝突 → **Sysbox RuntimeClass 目前在共享集群上不可用**；§8 之 LD 相容性矩陣屬 `false` 配置下的歷史證據，仍有效。
- **待處理**：於 `enable_unprivileged_ports=false` 配置下之 live 重測（需改節點 containerd drop-in 並重啟，且會再次引爆 whoami CrashLoop — 屬集群配置決策，非本工作包範圍）。
- **判定**：「維持 Kata＋dind 為 default」之結論被本次發現**強化**（Sysbox 與集群預設配置不相容，引入成本高于原估）；任務 2.8 维持「部分」。

## 10. 追記：W6 受控重測與 Sysbox×whoami 衝突評估（2026-12-17 CST；WORKPKG-W6）

W6 完成 UA14 §9「待處理」之 live 重測，以受控 A/B（drop-in `true`↔`false`＋還原）證實根因，並回答「能否兩全」。（執行窗口 UTC 2026-12-16 23:41–23:49。）

### 10.1 方法與結果矩陣

- **控制變量**：worker-kvm（`ip-172-31-6-23`／`i-0eacd984ee9376403`）drop-in `config-v3.toml.d/10-sysbox.toml` 之 `enable_unprivileged_ports`／`enable_unprivileged_icmp`：`true`（RH1 現況，sha256 `ea7c8c1f…`）↔ `false`（LD 測通配置，sha256 `ea7e740e…`）；每次變更後 `systemctl restart rke2-agent`（containerd 約 3s ready）。sysctl 僅於 sandbox 建立時寫入 netns → 既有 pod 不受影響（實測生產 whoami／traefik restarts 零新增）。
- **測試矩陣**（8 個臨時 pod，測即全清；whoami 类以 `nodeName` 釘 worker-kvm）：

| 狀態 | drop-in | 測試 | 結果 |
|---|---|---|---|
| A1 | true | whoami:80、drop ALL（與 production test-app 同 spec） | ✅ Running，log `Starting up on port 80` |
| A2 | true | sysbox 煙霧（alpine:3.20、RC sysbox） | ❌ `FailedCreatePodSandBox … write sysctl key net.ipv4.ip_unprivileged_port_start: permission denied`（UA14 失敗之第 3 次重現，字字一致） |
| B1 | false | sysbox 煙霧 | ✅ Running；`/proc/self/uid_map` → `0 165536 65536`（與 §8 LD 證據一致） |
| B2 | false | whoami:80、drop ALL | ❌ Error，log `listen tcp :80: bind: permission denied`（重現 RH1 症狀） |
| B3 | false | whoami:8080（`WHOAMI_PORT_NUMBER=8080`） | ✅ Running，`Starting up on port 8080` |
| B4 | false | whoami:80＋pod sysctl `net.ipv4.ip_unprivileged_port_start=0` | ✅ Running，`Starting up on port 80` |
| B5 | false | whoami:80＋`CAP_NET_BIND_SERVICE`（保留 drop ALL） | ✅ Running |
| C1 | true（還原後） | whoami:80、drop ALL | ✅ Running（還原驗證） |

### 10.2 根因證實（§9 之【推定】升级為實測）

`enable_unprivileged_ports=true` → containerd 對每個新 sandbox netns 寫入 `net.ipv4.ip_unprivileged_port_start=0` → sysbox-runc  sandbox 内 `/proc/sys` 唯讀 → 寫入被拒 → `FailedCreatePodSandBox`；`false` 時 containerd 不寫該 sysctl → sysbox 正常（B1）。時間線（LD false 測通 → RH1 改 true → UA14 失敗 → W6 A/B 重現）完全閉合。

### 10.3 能否兩全？——能（三條路徑，皆實測）

1. **per-handler false（任務例示路徑 a）**：❌ 不可行。containerd 官方文件（v2.3 CRI config）：此選項位於 `[plugins.'io.containerd.cri.v1.runtime']`，語義為「configures `net.ipv4.ip_unprivileged_port_start=0` **for all containers** which are not using host network」，**無 per-runtime-handler 粒度**。（但「節點级 false」本身可行——即 B 狀態，只影響 worker-kvm；其他 4 節點維持 true 不受波及。）
2. **節點級 false＋whoami pod sysctl（建議路徑）**：✅ 實測（B4）。worker-kvm 保持 `false`（sysbox 可用），whoami deployment 加一行：
   ```yaml
   securityContext:
     sysctls:
     - name: net.ipv4.ip_unprivileged_port_start
       value: "0"
   ```
   containerd 官方明示此選項「if it is not overwritten by PodSandboxConfig」→ pod 級 sysctl 覆蓋節點默认，両者皆可綁 :80。RKE2 v1.37.3+rke2r1／containerd 2.3.7-k3s1 實測：kubelet 直接接受（節點 configz `allowedUnsafeSysctls` 僅 `net.ipv4.ip_forward`／`net.ipv6.conf.all.forwarding` 兩項，本項不在其中 → 推定属该版本 safe list）；**集群升級後需重驗 kubelet safe sysctl 清單**。
3. **whoami 改 port 或加 cap（任務例示路徑 b／c）**：✅ 皆實測（B3／B5），但改 port 需連動 Service targetPort、IngressRoute、NLB health check，爆炸半径较大；`CAP_NET_BIND_SERVICE` 則轻微弱化 `drop ALL` 姿勢。两者皆逊于路徑 2。

**衝突面實測（false 窗口、worker-kvm）**：platform traefik 监听端口全部 ≥1024（metrics 9100／traefik 8080／web 8000／websecure 8443）→ 不受影響；demo whoami（無 securityContext，root＋默认 caps 含 `NET_BIND_SERVICE`）→ 不受影響；**唯 test-app whoami（drop ALL＋:80）受影響**。false 窗口内生產 pod（whoami `8plrm`、traefik）restarts 零新增、5 節點全 Ready。

### 10.4 判定

- §9「Sysbox 與集群預設配置不相容」修正為精確表述：**Sysbox 與「節點级 `enable_unprivileged_ports=true`＋現行 production whoami spec（drop ALL＋:80）」不相容；但經 pod 級 sysctl（一行 GitOps 變更）可兩全**。
- **default 判定不變**：維持 Kata＋dind 為 docker.sock 类工作负载 default——理由：§8 sysbox 巢狀容器網路不相容（bridge／host network 皆失敗）、隔离弱於 Kata，且本工作包範圍不含 GitOps 變更（未動 whoami deployment）。
- **若未来重启用 sysbox**（需 owner 核准）：worker-kvm drop-in 改 `false/false`＋whoami deployment 加 §10.3 路徑 2 之一行；**若確認不再需要 sysbox**：可整體移除 drop-in 與 `RuntimeClass/sysbox`（呼應 RH1 遺留建議 #1）。
- **還原聲明**：drop-in 已还原為基線 `true/true`，sha256＝`ea7c8c1f85c00b42373e54a57b7bc20d3987f32afcd72b107dd52af9821c3694`（與變更前基線校验一致）；rke2-agent／sysbox／sysbox-mgr／sysbox-fs 全 active；8 個測試 pod 全數清除；生產零影響。任務 2.8 维持「部分」（§5-3 Kyverno 互動、§5-5 上游維護狀態仍未實測）。

## 11. 追記：BG2 兩全方案正式落地（2026-12-17 CST；WORKPKG-BG2）

BG2 將 §10.3 路徑 2 由「受控驗證」轉為**正式落地**（執行窗口 UTC 2026-12-17 05:55–06:12）：

- **落地變更（保留，GitOps）**：`test-app/whoami` Deployment 加 pod 級 `securityContext.sysctls: [{name: net.ipv4.ip_unprivileged_port_start, value: "0"}]`。投遞路徑：git-source bundle → pod 內 bare repo fetch（git-daemon 無 receive-pack，沿用 WORKPKG-AA6 手法），commit `d2f01a5`（parent `983f7b4`）；ArgoCD `platform-test-app`（selfHeal: true）picked up 後 **Synced/Healthy**，與 live 零冲突、無额外 rollout。`demo/whoami` **不加**（root＋默认 caps 含 `NET_BIND_SERVICE`，§10.3 已實測不受 false 影響；少一次 production rollout）。副作用：rollout 後排程器將 test-app 兩副本由 worker-kvm／0-41 移至 38-199／30-184（affinity 仅要求 pool=shared）→ 生產 whoami 不再驻留 worker-kvm（experiment node 與生產分離，屬正向副作用）。
- **受控窗口（已還原）**：drop-in `true→false`（sha `ea7e740e…`）＋ `systemctl restart rke2-agent` → ① sysbox 煙霧 pod（alpine:3.20、RC sysbox、釘 worker-kvm）✅ Running、`uid_map 0 165536 65536`；② whoami:80 drop-ALL＋pod sysctl 探针（釘 worker-kvm）✅ Running、`Starting up on port 80`；③ 生產 whoami（test-app＋demo）HTTP 200、5 節點 Ready、生产 pod restarts 零新增。
- **還原验证**：drop-in `false→true`、sha256＝`ea7c8c1f…`（＝基線）；還原後重建新 sandbox：sysbox 煙霧 ❌ `FailedCreatePodSandBox … write sysctl key net.ipv4.ip_unprivileged_port_start: permission denied`（第 4 次重現，UA14/W6-A2 一致）；whoami＋sysctl 探针 ✅ Running（**落地 spec 與 true 基線相容**，无需回退 whoami 變更）。
- **新證據（補 §10）**：`enable_unprivileged_icmp=true` 時 containerd 另寫 `net.ipv4.ping_group_range`，sysbox-runc 同样拒绝（`permission denied`，本轮 events 實錄）→ **兩個布林值都與 sysbox 衝突**；sysbox 可用配置必須 `false/false`（與 §8 LD、§10 W6 一致）。
- **環境觀察**：worker-kvm instance 於 05:41:30 UTC  reboot 一次（早於本包所有變更、非本包發起、原因未追查）；全節點 pod 其後正常恢復、restart 計數在本包變更前已稳定。
- **最終狀態**：drop-in＝基線 `true/true`（sysbox 在 true 基線下不可用，與 §9/§10 判定一致）；`test-app/whoami` **保留** pod sysctl（true 基線下與節點預設同值、行為不變；sysbox 重启用時无需再動 whoami）；探针全數清除（`app=bg2-probe` 零殘留）；`RuntimeClass/sysbox` 保留。
- **sysbox 重启用剩餘步驟（需 owner 核准）**：僅需 worker-kvm drop-in 改 `false/false`＋restart rke2-agent（whoami 已就绪）；或反之——若確認不再需要 sysbox，移除 drop-in＋`RuntimeClass/sysbox`（呼應 §10.4/RH1 遺留建議）。
- 任務 2.8 维持「部分」（§5-3 Kyverno 互動、§5-5 上游維護狀態仍未實測）。
