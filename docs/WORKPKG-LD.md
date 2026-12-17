# 工作包 LD：2.8 Sysbox 節點池評估實測（WORKPKG-LD）

> 產生日期：2026-12-16。依據：`STATUS-MATRIX.md` 2.8 列（部分）、`docs/evaluations/sysbox.md`（v0.1 文件調研）、`docs/WORKPKG-R.md` 2.8 缺口（Lab 實測未做）、`plan/docs/tasks.md:316-317` DoD。
> 範圍聲明：本包在實際 RKE2 Lab 集群完成 Sysbox 安裝與 dind 相容性實測，結果回填本檔；`docs/evaluations/sysbox.md` 之回填與 STATUS-MATRIX 狀態改列屬主 agent 範疇，本包未改動。
> 全域限制：本檔不得含金鑰、憑據、token 內容。

## 1. 結論（一句話）

**Sysbox 在Lab 集群的 stock Ubuntu 24.04 内核（kernel 7.0.0-1021-aws，無核心修補）上可安裝、可跑 dind daemon 與巢狀容器，但巢狀容器的網路（bridge NAT／host network）因 Sysbox 限制無法寫入 `/proc/sys` 而失效**——因此 Sysbox **不能**直接取代 Kata＋dind 承接需要巢狀網路的 CI 工作負載；僅適合「巢狀容器不需要對外網路」的場景（build、影像打包）。

## 2. 實測環境

| 項目 | 值 |
|---|---|
| 集群 | RKE2 v1.37.3+rke2r1、Kubernetes v1.37、5 節點全 Ready |
| 實測節點 | worker-kvm（m8i.large，具 KVM／嵌套虛擬化，标签 `pool=dedicated`） |
| OS／核心 | Ubuntu 24.04.5 LTS、kernel 7.0.0-1021-aws（**stock，未修補**） |
| containerd | 2.3.7-k3s1（RKE2 內建；`/var/lib/rancher/rke2/data/v1.37.3-*/bin/containerd`） |
| 既有 RuntimeClass | crun、kata（kata-qemu-runtime-rs，kata 4.4.0）、nvidia |
| 節點存取 | SSH 直連不通（本機與節點不同子網）→ 全程用 AWS SSM SendCommand（root） |
| Sysbox 版本 | **Sysbox CE v0.7.2**（release 2026-11-23；`github.com/nestybox/sysbox`） |

### 2.1 安装步骤（已验证可重現）

1. `curl -LO https://github.com/nestybox/sysbox/releases/download/v0.7.2/sysbox-ce_0.7.2.linux_amd64.deb`（注意：評估文件所寫 `sysbox.io/installer.sh` 已 404，上游 repo 為 **nestybox**／sysbox.md 誤寫「Nestyves」）。
2. `dpkg -i` ＋ `apt-get install -f` → 取得 `sysbox-runc`、`sysbox-mgr`、`sysbox-fs`；`systemctl is-active sysbox-mgr` → active。
3. containerd runtime handler 以 **drop-in** 方式註冊（不改 RKE2 產生式 `config.toml`）：新建 `/var/lib/rancher/rke2/agent/etc/containerd/config-v3.toml.d/10-sysbox.toml`：
   - `[plugins.'io.containerd.cri.v1.runtime'] enable_unprivileged_ports = false`、`enable_unprivileged_icmp = false`（**必要**：否則 sandbox 建立時寫 sysctl 被拒，`FailedCreatePodSandBox`；上游 issue nestybox/sysbox#1025、#1035 同類問題）
   - `[plugins.'io.containerd.cri.v1.runtime'.runtimes.sysbox] runtime_type = "io.containerd.runc.v2"`、`options.BinaryName = "/usr/bin/sysbox-runc"`、`options.SystemdCgroup = true`
4. `systemctl restart rke2-agent` → 生效。
5. 建立 `RuntimeClass/sysbox`（handler: sysbox），以 `scheduling.nodeSelector: kubernetes.io/hostname: ip-172-31-6-23` 綁定专用節點。

## 3. 實測結果矩陣

測試 Pod 均為 `runtimeClassName: sysbox`（或 `kata`）＋ `nodeName: ip-172-31-6-23`，namespace `sysbox-test`。

| # | 測試 | Runtime | 結果 | 備註 |
|---|---|---|---|---|
| 1 | alpine:3.20 一般容器 | sysbox | ✅ Running | `/proc/self/uid_map` 顯示 `0 165536 65536`（user namespace 生效） |
| 2 | docker:27-dind（標準 entrypoint） | sysbox | ❌ sandbox 建立失敗 | 需 §2.1 步骤 3 之 `enable_unprivileged_ports/icmp=false` 修正後才可建立 sandbox |
| 3 | dockerd 直接启动 | sysbox | ⚠️ 需 workaround | `--iptables=false --ip6tables=false --bridge=none --ip-forward=false --host=unix:///var/run/docker.sock`；daemon 可启动、`/var/run/docker.sock` 可用、`docker version/info` 正常 |
| 4 | 巢狀 `docker run alpine`（--network=none） | sysbox | ✅ `DIND_NONET_OK` | 巢狀容器可执行、可拉映像 |
| 5 | 巢狀 `docker run alpine`（預設 bridge） | sysbox | ⚠️ 可启动但 **NET_FAIL** | dockerd 警告「IPv4 forwarding is disabled」；巢狀容器內 `wget http://example.com` 失敗 |
| 6 | 巢狀 `docker run --network=host` | sysbox | ❌ | `failed to set into network namespace … netlink socket: operation not permitted` |
| 7 | Pod spec `securityContext.sysctls`（ip_forward 等）预置 | sysbox | ❌ sandbox 建立失敗 | 第三种 sysctl workaround 失敗，依「同一步驟失敗 3 次停手」規則終止尝试 |
| 8 | docker:27-dind（基線對照） | kata | ✅ 全功能 | dockerd 正常、巢狀 `docker run alpine` **NET_OK**（bridge 172.17.0.0/16 有出口）、storage driver=vfs |

### 3.1 成本／開銷量測（同节点、同映像 docker:27-dind）

| 面向 | Sysbox | Kata＋dind |
|---|---|---|
| dind Pod ready 時間 | ~8–10s（含映像已快取） | ~7s（映像已快取；首次含 VM 開機較慢） |
| 稳態内存（`kubectl top pod`） | **43Mi** | **227Mi**（VM 開銷） |
| 巢狀容器網路 | ❌ 失效（見上表 #5/#6） | ✅ 完整（bridge NAT 正常） |
| 节点改造 | 需专用節點装 Sysbox＋containerd drop-in＋restart rke2-agent | 無（Kata 已部署，但需 KVM 支援節點） |
| 隔離边界 | 强化容器（共享核心、user namespace） | VM（最強） |

内存开销约 **5 倍差距**（43Mi vs 227Mi）支撑了評估文件「Sysbox 密度較高」之推定；但**相容性推定（『原生设计目标，预期相容性较好』）在巢狀網路面向被实测推翻**：Kata＋dind 反而功能完整。

## 4. 根因分析（巢狀網路失效）

- Sysbox 以共享核心的强化容器运行，容器内 `/proc/sys` 的網路類 sysctl（`ip_forward`、`ping_group_range`、`ip_unprivileged_port_start`、`rp_filter` 等）在 privileged 容器中仍**唯讀**（同节点 crun 對照組全部可写 → 確認是 Sysbox 限制，非内核／AppArmor 問題；dmesg 無 AppArmor DENIED、sysbox-mgr/sysbox-fs 日志無錯誤）。
- dockerd 需要 `net.ipv4.ip_forward=1` 才能做 bridge NAT；Sysbox 容器内无法写入 → bridge 網路失效；`--network=host` 因 netns netlink 权限被拒。
- 上游 issue 追蹤（nestybox/sysbox #917「Failure to start daemon for DinD」、#1025、#1035）显示 daemon 启动类问题已有解（即 §2.1 步骤 3），但**巢狀容器網路**未見現成解法；三种 workaround（drop-in sysctl 開關、dockerd flags、Pod sysctls）中僅 dockerd flags 可让 daemon 存活，網路功能仍缺。

## 5. 若需要特殊節點 → 寫清楚（交付要求）

**是，Sysbox 需要特殊節點**，條件如下：

1. **专用节点池**：不能與共享池混用——Sysbox 注册为 containerd runtime handler 後，该节点上所有 RuntimeClass 走 sysbox 的 Pod 才有隔离效果；且 drop-in 的 `enable_unprivileged_ports/icmp=false` 是**节点级 containerd 設定**，會影響該節點上其他 runtime 的 unprivileged port 行為。本 Lab 以 `worker-kvm`（m8i.large、`pool=dedicated` taint）充当，生产上应独立节点池＋taint＋nodeSelector（本包已用 `RuntimeClass/sysbox` 的 `scheduling.nodeSelector` 实作绑定）。
2. **OS／核心**：Ubuntu 22.04/24.04 类、kernel 6.x–7.x stock 内核即可（本实测 kernel 7.0.0-1021-aws **无需核心修补**、无需换内核——修正评估文件 §2「Sysbox 需修改节点核心」之叙述）；需 `CONFIG_USER_NS=y`、`CONFIG_USERFAULTFD=y`（Ubuntu 预设即有）。
3. **KVM 非必须**：Sysbox 不需要嵌套虚拟化（与 Kata 相反），故 m 系列（无 nested virt 亦可）或一般机型皆可用；本 Lab 沿用 worker-kvm 仅因它是唯一可自由实验的 dedicated 节点。
4. **RKE2 整合**：drop-in 放 `config-v3.toml.d/`（不可改产生式 `config.toml`，会被覆盖）；每次改 drop-in 需 `systemctl restart rke2-agent`；RKE2 升级后需确认 drop-in 仍被 import 且 handler 路径有效。
5. **安全分级**：Sysbox 隔离弱于 Kata（共享核心），节点池应只开放给信任分级较高租户，并载明隔离等级差异（维持评估文件 §4 建议）。

## 6. 建议（回填给 evaluations/sysbox.md 的实测依据）

- **维持 Kata＋dind 为 docker.sock 类工作负载的默认方案**：实测显示 Kata＋dind 功能完整（巢狀網路 OK），Sysbox 巢狀網路失效，「Sysbox 相容性较好」的推定不成立于需要网络的 CI 场景。
- **Sysbox 仅当以下两条件同时成立才值得引入**：(a) 工作负载的巢狀容器**不需要对外网络**（pure build/打包）；(b) 内存密度成本敏感（实测 5 倍差距：43Mi vs 227Mi/Pod）。
- 评估文件 §5 未验证事项之回填状态：
  1. EC2 安装可行性 → **已实测：可行**（stock kernel、dpkg、无核心修补；见 §2.1）。
  2. docker.sock 代表映像相容率 → **部分实测**：docker:27-dind daemon 层相容（需 flags workaround）、巢狀执行相容、**巢狀網路不相容**。
  3. Kyverno／准入互动 → 未测。
  4. 密度与成本量测 → **已实测内存面**（§3.1）；密度压测未做。
  5. 上游维护与授权 → **已查证**：repo 为 `github.com/nestybox/sysbox`，最新 release **CE v0.7.2（2026-11-23）**，持续维护中；官方 installer.sh 已 404（改用 GitHub release deb）；「Nestyves」为笔误、「已被 Docker 收购」未证实。

## 7. 集群遗留状态（本包变更后）

- **保留**：worker-kvm 上已安装 Sysbox CE 0.7.2（sysbox-mgr active）；`config-v3.toml.d/10-sysbox.toml` drop-in；`RuntimeClass/sysbox`；namespace `sysbox-test`（空）。后续工作包可直接复用。
- **已清理**：全部测试 Pod（dind-sysbox*、mini-sysbox、dind-kata）、临时 `RuntimeClass/kata-nooverhead`。
- 节点 CPU 配额紧张（多工作包并行），本包测试 Pod 已全数删除释放资源。

## 8. 未解决事项

1. Sysbox 巢狀容器網路无解法确认（上游无现成 issue 解；如需深究可试 sysbox-mgr 的 netns 相关设定，超出本包范围）。
2. `docs/evaluations/sysbox.md` 回填（§2 核心修补叙述、§3 比较表、§5 状态、§6 结论）与 `STATUS-MATRIX.md` 2.8 列改列——属主 agent／后续工作包。
3. 密度压测（多 Pod 并行下的内存/CPU 实际密度）未做。
4. Kyverno 对 sysbox RuntimeClass Pod 的准入互动未测。
5. 生产化时的节点池 Terraform 变更（独立 sysbox 池）未写——超出本包「只写 WORKPKG-LD.md」范围。
