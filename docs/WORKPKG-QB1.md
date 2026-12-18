# WORKPKG-QB1 — 1+2+3 重組：第 3 台 m8i.large KVM 上線、drain＋terminate 一台 t3

- 日期：2026-12-18（Asia/Taipei）
- 目標：**1 control ＋ 2 t3.large ＋ 3 m8i.large KVM ＝ 6 台**（原 1+3+2）
- 結果：**達成**。6 節點全 Ready；`console.hwyuan.uk` 200；traefik 4/4（＋admin）Running；platform ArgoCD apps 全 Healthy（`platform-kube-prometheus-stack` 短時間 Progressing，見 §5）。

## 1. 新節點：hwyuan-worker-kvm-3

| 欄位 | 值 |
|---|---|
| Instance | `i-0e0083e582466a77f`（running） |
| Type | m8i.large，`CpuOptions.NestedVirtualization=enabled` |
| AMI | `ami-07c8d811e6ed3823c`（Ubuntu 24.04.5，同 kvm/kvm-2） |
| Subnet / SG | `subnet-02cd48578aac2156c` / `sg-0a0ded879f15b2787` |
| 根碟 | 60GB gp3（DeleteOnTermination，對齊 WORKPKG-RC5 60G 標準） |
| IAM / Key | `LabInstanceProfile` / 無（同舊 KVM 節點） |
| Tags | `Name=hwyuan-worker-kvm-3`、`project=hwyuan`、`role=worker` |
| 私網 IP | 172.31.5.33（us-west-2c） |

### Join 方式（userdata）

- 沿用 `lab/worker-userdata.sh`（BL-074 外部注入 token 版）。開機前查核發現 **SSM 參數 `/hwyuan/rke2-token` 已過期**（sha256 同 control node `/var/lib/rancher/rke2/server/node-token` 唔符），故**冇用** SSM 參數路徑。
- 实际做法（同今日 kvm/kvm-2 既 join 方式一致——兩台既 bootstrap log 都行userdata、無 `/etc/hwyuan/` token 檔、無 SSM_FETCH 記錄，即 inline `RKE2_TOKEN` env 渲染）：
  1. SSM `send-command` 向 control node（`i-089739bd5c907ece9`）攞 node-token，**直接寫入 scratch temp file，不经 stdout／repo**；
  2. 喺 shebang 後插入 `export RKE2_TOKEN="…"` 渲染 userdata；
  3. `run-instances --user-data file://…`（先 DryRun 通過）；
  4. 開機後即删 token／userdata temp 檔（chmod 600）。
- 節點 **~2 分鐘 Ready**；`/var/log/hwyuan-bootstrap.log` 見 `BOOTSTRAP_DONE`。

### Labels / KVM 驗證

- 手加：`node-restriction.kubernetes.io/kvm=true`、`node-restriction.kubernetes.io/pool=shared`。
- `katacontainers.io/kata-runtime=true`：由 **kata-deploy DS 自動標上**（QA1 已將 DS nodeSelector 收窄至 `kvm=true`；新節點上 `kata-deploy-v8lhc` Running 1/1 後標記生效，**無需 manual**）。
- SSM 實測：`/dev/kvm` = `crw-rw---- 1 root kvm 10, 232`；`vmx`×4；`kvm_intel` 已載入。

## 2. Drain ＋ terminate：hwyuan-worker-3（30-184）

- 選 `ip-172-31-30-184`（`i-09ea8faaf36422b4e`）：drain 前三台 t3 用量最低（cpu 855m/42% vs 0-41 1150m/57%、38-199 1100m/55%）。
- traefik 4 replicas 原本已分散喺 6-23／38-199／0-41／10-44，30-184 無 traefik，drain 無反親和問題。
- `kubectl cordon` → `kubectl drain --ignore-daemonsets --delete-emptydir-data --force`：13 個 pod evicted，全部喺其他節點（0-41／38-199／5-33）重新 Running。PDB 檢查：`cert-demo` deploy 已 0 replicas、`kyverno-admission-controller` allowed disruption 1，無阻礙。
- `aws ec2 terminate-instances --instance-ids i-09ea8faaf36422b4e` → **terminated**；`kubectl delete node ip-172-31-30-184`。

## 3. 最終叢集（AWS 6 台 running ＝ k8s 6 nodes，全 Ready）

| Node | Instance | Type | 角色 | cpu requests | mem requests |
|---|---|---|---|---|---|
| ip-172-31-8-178 | i-089739bd5c907ece9 | t3.large | control-plane,etcd | 1570m (98%) | 2728Mi (40%) |
| ip-172-31-0-41 | i-0e7dea754142475b3 | t3.large | worker | 1230m (61%) | 1604Mi (20%) |
| ip-172-31-38-199 | i-0be8fe69d3ce5fab2 | t3.large | worker | 1260m (63%) | 1640Mi (20%) |
| ip-172-31-6-23 | i-0eacd984ee9376403 | m8i.large | worker (kvm) | 1615m (80%) | 2232Mi (28%) |
| ip-172-31-10-44 | i-00fd4da9064399d97 | m8i.large | worker (kvm) | 1685m (84%) | 2470Mi (31%) |
| ip-172-31-5-33 | i-0e0083e582466a77f | m8i.large | worker (kvm，新) | 1740m (87%) | 1864Mi (23%) |

（control node 98% 屬 lab 現況——etcd＋控制面元件 requests 高，非本次改動造成。）

## 4. 租戶 Pending pods（只檢查回報，冇改 request）

- **`ubuntu3`（1 CPU／1Gi，需 kvm＋kata-runtime label）：已排到新節點 5-33 Running** ✓ —— 呢個係本次重組直接 Solve 到既目标。gitea pod 已不存在（應已比人清走）。
- 中途曾 Pending：`ubuntu4`（500m）、`n8nio`×2（500m，兩個不同 ReplicaSet，QA1 rollout 中）。原因：呢啲 pod 嘅 nodeSelector 要求 `kvm=true`＋`kata-runtime=true`，只可以落 3 台 m8i；三台 KVM 節點 cpu requests 80–87%（每台剩 ~250–400m），500m pod 排唔入（scheduler：「3 Insufficient cpu」）。加重因素：舊 `n8nio-69bd446bbf-qh4hp`（10-44）卡住 Terminating ~15min（kata/containerd sandbox 刪唔走：`KillPodSandbox` DeadlineExceeded、「a created network with unattached endpoints is already registered」），佔住 500m。QB1 冇 force delete、冇改 request（屬 QA1 範圍）。
- **最終（~13:35）：卡住嘅 n8nio pod 自行消失、rollout 完成，10-44 释放 500m；`ubuntu4`、`n8nio` 全部排到 Running。全 cluster 0 個 Pending pod** ✓

## 5. 驗證結果

| 項 | 結果 |
|---|---|
| `kubectl get nodes` | 6/6 Ready（1 control＋2 t3＋3 kvm）✓ |
| AWS running instances（project=hwyuan） | 6 台，同 k8s 節點一一對應 ✓ |
| traefik | 4/4 replicas Running（＋traefik-admin）✓ |
| ArgoCD | **platform-\* apps 全 Synced/Healthy** ✓（`platform-kube-prometheus-stack` 曾 Progressing：grafana 俾 drain  Evict 後喺 38-199 冷啟動慢（plugin 背景安裝）撞 liveness kill loop＋emptyDir 入面 SQLite lock 残留；**删 grafana pod 一次**（emptyDir 重建）後 3/3 Running、app 翻 Healthy ✓。prometheus/alertmanager StatefulSet 全程 2/2 無事） |
| `curl https://console.hwyuan.uk/` | **200** ✓ |
| 租戶 Running | ubuntu3（5-33）、ubuntu4、ubuntu5（6-23）、n8nio 全部 Running；全 cluster 0 Pending ✓ |
| 新節點 /dev/kvm | ✓（SSM 實測） |

## 6. 改動清单

- AWS：新增 `i-0e0083e582466a77f`（hwyuan-worker-kvm-3）；terminate `i-09ea8faaf36422b4e`（hwyuan-worker-3）。
- K8s：新節點加 2 個 label；drain＋delete node `ip-172-31-30-184`；删 grafana pod 一次（解 liveness kill loop，見 §5）。
- 檔案：本文件（新）。**冇改** repo 其他檔、冇改 userdata 腳本、冇改 SSM token 參數（已過期，建議后续包處理：以 control node 现行 token 更新 `/hwyuan/rke2-token`，先决条件係确认冇其他工作包依赖旧值）。
- 没碰 QA1 嘅嘢（img-compat ns、CronJob ttl、kata-deploy nodeSelector 未動；其改動喺開工時已存在，绕過）。

## 7. 建议后续（唔属本包）

1. 更新 SSM `/hwyuan/rke2-token` 至现行 token（而家过期，将来 node 用 userdata SSM 路径会 join 失败）。
2. Grafana liveness probe 對冷啟動（plugin 背景安裝）偏緊：若再遇 kill loop，可諗下加大 `initialDelaySeconds`／`failureThreshold`（ArgoCD 管住，屬 chart 改動）。
3. `hwyuan-status-check`／NodePort 端點清单（WORKPKG-CM2 提过 kvm-2 未纳入 `_NODES_FALLBACK`）——kvm-3 同样未纳入，若要状态页覆盖需另行确认。
