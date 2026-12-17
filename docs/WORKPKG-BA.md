# WORKPKG-BA：0.24 etcd 快照上 S3／2.2 SUC 安裝／1.55 端到端重跑

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

日期：2026-12-16
範圍：健康叢集（1 控制＋3 工作，RKE2 v1.37.3+rke2r1）。限制遵守：未停頓／重啟控制節點、未建立或執行任何升級 Plan、未 teardown、未寫入任何金鑰。

## 結論摘要

| 任務 | 狀態 |
|---|---|
| 0.24 etcd 快照上傳 S3 | ✅ 单次快照成功上传并验证（S3 物件 179,626,016 bytes，与本地一致）；DoD 其余项（每小时 cron、每日 EBS、CRR、还原演练）未完成，见下文 |
| 2.2 system-upgrade-controller | ✅ 控制器＋Plan CRD 安装完成并运行；升级 Plan CR **依指示未创建**；发现 repo plan-*.yaml 的 drain schema bug（见下文） |
| 1.55 端到端重跑（任务指定范围） | ✅ 4 节点 Ready；4 个 workload 的 NodePort 在 4 个公网 IP 上 **16/16 全部 HTTP 200** |

---

## 0.24 etcd 快照上傳 S3

### 執行方式（與 repo 腳本的差異）

- `hwyuan-infra/scripts/etcd-snapshot-s3.sh` 的两个前提在此节点不成立：
  1. `/var/lib/rancher/rke2/bin/etcdctl` **不存在**（bin 只有 containerd、crictl、ctr、kubectl、kubelet、runc；etcd 二进位在 `/usr/local/bin/etcd`，以原生进程运行）；
  2. 节点**没有 aws CLI**。
- 改用 RKE2 原生 `rke2 etcd-snapshot save --s3`（子命令存在、支援完整 S3 选项；透过本地 supervisor endpoint `https://127.0.0.1:9345` 操作 etcd，不需要 etcdctl）。
- 透过 SSM（AWS-RunShellScript，instance `i-089739bd5c907ece9`）执行；凭据＝LabInstanceProfile（IMDS），无静态金钥。
- 详细步骤、工具链盘点、重现指令：见 `lab/ETCD-SNAPSHOT-TEST.md`。

### 證據

- SSM RC=0；日誌 `Snapshot etcd-verify-ip-172-31-8-178-1797400995 saved.`
- 本地快照：`/var/lib/rancher/rke2/server/db/snapshots/etcd-verify-ip-172-31-8-178-1797400995` — 179,626,016 bytes
- S3 物件：`s3://hwyuan-lab-artifacts-175827184138/etcd/ip-172-31-8-178/etcd-verify-ip-172-31-8-178-1797400995`
  - `aws s3 ls --recursive` ＋ `aws s3api head-object` 验证：**179,626,016 bytes**（与本地一致）、LastModified 2026-12-16 06:03:19 GMT、ETag `"dad98b965c84cba6b42c3834c7bcf926-11"`
- `--s3-retention 24`（对应 DoD 保留 24 份）；bucket 预设加密 AES256、PublicAccessBlock 全 True

### DoD 對照（tasks.md 0.24）

| DoD 項目 | 狀態 |
|---|---|
| 每小時快照出現在 S3、保留 24 份 | ⚠️ 单次手动快照已完成并验证 retention 24 参数；**每小时 cron 未安装**（建议 cron 行见 lab/ETCD-SNAPSHOT-TEST.md；属控制节点持续性变更，未在本包执行） |
| etcd 資料卷每日 EBS 快照 | ❌ 未做（AWS DLM 或另一支 cron） |
| server token 跨 Region 複寫（CRR） | ❌ 未做（Terraform `aws_s3_bucket_replication_configuration`） |
| 用 S3 快照在新資料卷還原成功一次 | ❌ 未做（注意：`rke2 etcd-snapshot` **無 restore 子命令**，还原需 etcdctl 或手动流程） |

### 腳本修正建議（未修改腳本——本包可寫範圍僅兩份新文件）

- 方案 A（建議）：将 `etcd-snapshot-s3.sh` 改写为调用 `rke2 etcd-snapshot save --s3 ...`（快照＋上传＋S3 retention 一条命令完成）。
- 方案 B：在节点安装 etcdctl（etcd release tarball 解出）＋ aws CLI v2，保留原脚本（可保留 age 客户端加密与 `snapshot status` 健康检查）。
- 注意：rke2 原生路径**无客户端加密选项**；快照含 K8s Secrets 等敏感数据，目前仅靠 S3 SSE-S3 保护。若要求客户端加密，选方案 B。

---

## 2.2 system-upgrade-controller

### 安裝結果

`kubectl kustomize platform/system-upgrade-controller | kubectl apply` 创建：

- Namespace `system-upgrade`（含 pod-security privileged 标签）
- **CRD `plans.upgrade.cattle.io`** ✓
- SA `system-upgrade`、Role／ClusterRole（含 drainer 专用）、RoleBinding／ClusterRoleBinding
- ConfigMap `default-controller-env`、`rke2-version-lock`（RKE2_VERSION=v1.37.3+rke2r1）
- Deployment `system-upgrade-controller` — **1/1 Ready**；日志确认 `Starting upgrade.cattle.io/v1, Kind=Plan controller`
- 升级 Job：**0 个**（符合预期）；全程无 cordon/drain 动作、节点全部保持 Ready

### ClusterPlan CRD 说明

任务要求「確認 CRD（Plan/ClusterPlan）存在」：
- Plan CRD ✓（`plans.upgrade.cattle.io`）。
- **ClusterPlan CRD 不存在**——已下载上游 v0.14.2 官方 `crd.yaml` 验证：sha256 `2cf264bec30fcc2b03c946cd209a2da27f72956483189c69ae0cd96fe8b46b9a` 与 repo `manifests.yaml` 头部记录**完全一致**，且官方档案只含 1 个 CRD（plans.upgrade.cattle.io）。即 v0.14.2 上游本就不提供 ClusterPlan CRD，repo 副本完整无缺漏。

### 升級 Plan 未建立（依指示）＋ repo bug

- 依任务指示「不建升級 Plan」：Plan CR（rke2-server／rke2-agent）**未在集群创建**（`kubectl get plans` 为空）。
- 同时发现 repo bug：`plan-server.yaml`／`plan-agent.yaml` 使用 `drain: true`（boolean），被 v0.14.2 CRD 拒绝（apply 报错 `spec.drain: Invalid value: "boolean": ... must be of type object`）。`cordon: true`（boolean）则通过验证。
- **修复建议**（schema 已用 `kubectl explain plan.spec.drain` 验证，可用栏位：force、disableEviction、deleteLocalData、deleteEmptydirData、gracePeriod 等）：

```yaml
  drain:
    force: true
```

（其余栏位缺省即 false；如需保留旧行为可加 `deleteLocalData: false`、`disableEviction: false`。）

- 安全说明：即使建立 Plan，其版本锁 `v1.37.3+rke2r1` 与集群当前版本相同，SUC 不会对匹配节点产生升级 Job；但依指示仍不创建。
- 本 bug 未修复（plan-*.yaml 不在本包可写范围）；**若后续用 Argo CD sync 此目录会同样失败**，需先修。

### DoD 對照（tasks.md 2.2）

| DoD 項目 | 狀態 |
|---|---|
| `rancher/rke2-upgrade` 的 server plan（一次一台）與 agent plan | ⚠️ Plan 档案在 GitOps repo（concurrency: 1、rancher/rke2-upgrade image）；drain schema bug 待修；集群上依指示未建 Plan CR |
| 版本鎖在 GitOps repo | ✓ `versions-configmap.yaml`（v1.37.3+rke2r1，与集群实际版本一致） |
| CI 檢查只能逐 minor 往上升、不得降版 | ❌ 未做（本包范围外，CI 工作） |
| AMI 同步更新 | ❌ 未做（本包范围外） |

### Argo CD 觀察【不確定】

- `argocd` namespace 的 controller pods 在运行，但集群查无 `applications.argocd.argoproj.io` 资源类型 → 没有 Argo CD Application 管理本目录，本次为手动 kustomize apply，无 sync 冲突。Argo CD 安装是否完整属 WORKPKG-AU 范围，未深入检查。

---

## 1.55 端到端重跑（任务指定范围）

### 節點（4/4 Ready）

| 節點 | EC2 ID | 內網 IP | 公網 IP（EC2 實測） | 狀態 | 版本 |
|---|---|---|---|---|---|
| hwyuan-control | i-089739bd5c907ece9 | 172.31.8.178 | 44.251.163.29 | Ready（control-plane,etcd） | v1.37.3+rke2r1 |
| hwyuan-worker-1 | i-0be8fe69d3ce5fab2 | 172.31.38.199 | 34.222.228.228 | Ready | v1.37.3+rke2r1 |
| hwyuan-worker-2 | i-09ea8faaf36422b4e | 172.31.30.184 | 44.248.204.186 | Ready | v1.37.3+rke2r1 |
| hwyuan-worker-3 | i-0e7dea754142475b3 | 172.31.0.41 | 44.247.15.1 | Ready | v1.37.3+rke2r1 |

观察：kubectl 的 EXTERNAL-IP 注解已过期（control 显示 44.247.27.229、worker 显示 `<none>`）；EC2 `describe-instances` 确认四台皆有公网 IP 且与任务提供的新 IP 一致。以 EC2 为准。

### Workload 與 NodePort curl（2026-12-16 06:0x UTC，本機 curl）

| 服務 | NodePort | control .29 | worker-1 .228 | worker-2 .186 | worker-3 .1 |
|---|---|---|---|---|---|
| demo/nginx（3 副本） | 30080 | 200 | 200 | 200 | 200 |
| demo/whoami（2 副本＋loadgen） | 30081 | 200 | 200 | 200 | 200 |
| site-demo/hwyuan-site（4 副本） | 30082 | 200 | 200 | 200 | 200 |
| hwyuan-portal/frontend（5 副本） | 30090 | 200 | 200 | 200 | 200 |

**16/16 全部 HTTP 200。**

### 副本分布（觀察）

- portal：backend 7 副本（worker-2×4、worker-3×2、worker-1×1）、frontend 5 副本（worker-2×3、worker-3×2）— 分散 ✓
- site：4 副本（worker-2×3、worker-1×1）— 分散 ✓
- demo：nginx 3＋whoami 2＋loadgen 1 **全部在 worker-3**（ip-172-31-0-41）— 集中；namespace 内有大量 Completed nginx pods（约 7 小时前），疑与先前 chaos 测试有关。1.55 DoD 的「副本分散」指标现况不满足，留待后续工作包处理。

### 範圍說明

- 本重跑覆盖任务指定范围：4 节点 Ready＋workload 已部署＋NodePort curl 全 200。
- 1.55 完整 DoD（五项成功指标：副本分散、HPA 扩缩、第 4 台工作节点自动加入与缩回、重新平衡、手动调整；以及**停掉控制节点**确认租户网站可存取）依限制**未重跑**（不得停顿控制节点）。

---

## 其他觀察

- **Kyverno 不健康**（WORKPKG-AU 范围）：admission-controller 仅 2/5 Running（其余 Pending／OutOfcpu／Init 错误）、background-controller 全部不健康、多个 metrics/liveness/readiness pod Error。未阻塞本包的 apply（SUC 资源创建成功、无 admission 拒绝报错），但影响集群准入容量与后续 Kyverno 相关任务。【不確定】根因（疑节点资源压力／排程问题）。
- 本包全程：0 个升级 Job、无 cordon/drain、控制节点未受影响。

## 產出檔案

- `docs/WORKPKG-BA.md`（本档）
- `lab/ETCD-SNAPSHOT-TEST.md`（快照测试记录＋重现步骤）
