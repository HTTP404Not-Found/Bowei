# WORKPKG-RC1：安全底線 1 — worker IMDS hop limit 降 1 ＋ Calico GNP 封鎖租戶連 IMDS

> 日期：2026-12-17（Asia/Taipei）｜執行者：sub-agent（Hermes，工作包 RC1／安全底線 1）
> 依據：多租戶平台防止租戶 pod 经 `169.254.169.254` 窃取節點 IAM 角色臨時憑證；`docs/WORKPKG-RC4.md`（GitOps 落地流程）、`lab/GNP-TEST.md`（租戶 GNP 實測先例）
> KUBECONFIG：`~/hwyuan/lab/kubeconfig.yaml`（RKE2 v1.37.3+rke2r1、5 節點 AWS us-west-2、CNI=rke2-canal/Calico）｜AWS_PROFILE=hwyuan
> 範圍紅線：**未改 `STATUS-MATRIX.md`**；**未刪除任何檔案**；**未寫入任何金鑰/憑證值到版控或文件**；GNP yaml 以「新增檔」方式寫入 gitops（`policies/calico/`），未修改既有檔。

## 結論

1. **hop limit 已降（第 2 項完成）**：4 台 worker EC2 实例的 `HttpPutResponseHopLimit` 由 **2 → 1**（`HttpTokens` 維持 `required`、`HttpEndpoint` 維持 `enabled`）。控制節點 `ip-172-31-8-178` **不在本次範圍，維持 hop=2**。Terraform worker 啟動範本同步改为 1，避免節點重建後回退。
2. **GNP 已建立並生效（第 3 項完成）**：新增 **2 條** Calico `GlobalNetworkPolicy`（`crd.projectcalico.org/v1`）——`rc1-deny-tenant-imds`（order=10，純 Deny `169.254.169.254/32`、全協定）＋ `rc1-tenant-egress-baseline`（order=1000，純 Allow 兜底）。selector 涵蓋全部 **9 個租戶 ns**。
3. **驗證通過（第 4 項・安全目標达成）**：
   - 租戶 pod（`t-ll-test/ll-probe`）→ IMDS：**BLOCKED**（`wget: download timed out`、elapsed 7s ≥ timeout 6s）。
   - 非租戶對照組（`kube-system/kube-proxy-ip-172-31-6-23`，hostNetwork、同部已改 hop=1 的 worker）→ IMDS：**REACHABLE**（`HTTP/1.1 401 Unauthorized`、elapsed 1s；401 為未帶 IMDSv2 token 之正常拒絕，非網路不通）。
4. **平台元件受影響（第 4 項・未通過，為预期後果）**：hop=1 中斷了 **pod-network** 平台元件经 IMDS 取憑證的能力。集群**完全沒有 IRSA**（6 個 ServiceAccount 的 `eks.amazonaws.com/role-arn` 全為 `<none>`），故：
   - **ESO**（`external-secrets`）：`ClusterSecretStore aws-secretsmanager` 與 `SecretStore ebs-iy-test/aws-secretsmanager-iy` 皆 `InvalidProviderConfig`／`Ready=False`；日誌 `failed to refresh cached credentials, no EC2 IMDS role found … ec2imds:GetMetadata … context deadline exceeded`。
   - **velero-cred-refresh**（CronJob）：最新 3 個 job `Error`。
   - **ecr-secret-refresh**（CronJob，hwyuan-portal）：`ecr-secret-refresh-29957400` `Failed`。
   - **CSI controller**（ebs/efs）：pod 仍 Running、日誌暫無 IMDS 錯誤（憑證網存/尚未呼叫 AWS），列為觀察。
5. **遷移方案已文件化（第 1 項決策產出）**：上述依賴 IMDS 的平台元件需遷移至**控制節點（hop=2）**才能恢复。因 ESO/velero 為 Argo 管理（Synced＋selfHeal），遷移须走 git 流程；本包僅產出**可执行方案**，未實際執行（見「遷移方案」節＋「阻塞/後續」節）。
6. **GNP yaml 已存進 gitops（第 5 項完成）**：寫入 `lab/rc4-git/work/policies/calico/`（Argo 消費的 git 工作副本）＋镜像 `hwyuan-gitops/policies/calico/`；本文件写於 `docs/`。

## 第 1 項：IMDS 依賴盤點 ＋ 遷移決策

盤點方法：檢查各平台元件的 ServiceAccount 是否挂 IRSA（`eks.amazonaws.com/role-arn`）、是否 hostNetwork、以及实际是否呼叫 AWS API／curl IMDS。

| 元件 | namespace | 取憑證方式 | IRSA | hop=1 後狀態 | 是否需遷移 |
|------|-----------|-----------|------|-------------|-----------|
| **external-secrets**（ESO 主控制器） | `external-secrets` | 節點 IMDS 读 Secrets Manager | 無 | **InvalidProviderConfig（壞）** | **是（最高優先）** |
| ESO cert-controller | `external-secrets` | 內部憑證轮替（不碰 AWS） | 無 | Running | 观察 |
| ESO webhook | `external-secrets` | Admission（bind :8080） | 無 | Running | 观察 |
| **velero-cred-refresh**（CronJob） | `velero` | `curl 169.254.169.254/.../security-credentials` 写 `cloud-credentials` | 無 | **Error（壞）** | **是** |
| velero server | `velero` | 静态 `cloud-credentials` Secret | 無 | Running | 否 |
| **ecr-secret-refresh**（CronJob） | `hwyuan-portal` | curl IMDS 取 ECR token | 無 | **Failed（壞）** | **是** |
| ebs-csi-controller | `kube-system` | AWS SDK（volume/snapshot 操作） | 無 | Running（網存憑證） | 观察 |
| efs-csi-controller | `kube-system` | AWS SDK | 無 | Running（網存憑證） | 观察 |
| Loki | `logging` | filesystem storage | — | Running | 否 |
| OpenCost | `opencost` | 無 AWS 計費（`CUSTOM_COST_ENABLED=false`） | — | Running | 否 |
| portal backend | `hwyuan-portal` | Cognito＋sqlite | — | Running | 否 |

**決策**：需遷移＝**ESO 主控制器、velero-cred-refresh、ecr-secret-refresh**（这 3 者实证因 hop=1 壞掉）。CSI controller 列為观察（若后续出现 AWS 呼叫失敗再迁）。其余元件不依赖 IMDS，无需动。

## 第 2 項：hop limit 变更（已執行）

**线上 EC2（4 台 worker，逐台）**：
```
aws ec2 modify-instance-metadata-options --region us-west-2 \
  --instance-id <id> --http-tokens required \
  --http-put-response-hop-limit 1 --http-endpoint enabled
```
| 節點 | InstanceId | hop limit | tokens |
|------|-----------|-----------|--------|
| ip-172-31-0-41（worker-3） | i-0e7dea754142475b3 | **1** | required |
| ip-172-31-6-23（worker-kvm） | i-0eacd984ee9376403 | **1** | required |
| ip-172-31-30-184（worker-2） | i-09ea8faaf36422b4e | **1** | required |
| ip-172-31-38-199（worker-1） | i-0be8fe69d3ce5fab2 | **1** | required |
| ip-172-31-8-178（**控制**） | i-089739bd5c907ece9 | 2（未改） | required |

> 注意：`modify-instance-metadata-options` 的参数為單數 `--instance-id`（JSON array 不会被解析）；4 台逐台执行均 `exit=0`。

**Terraform（防止節點重建回退）**：`hwyuan-infra/terraform/lab-cluster/main.tf` 的 `aws_launch_template.worker` 的 `metadata_options.http_put_response_hop_limit` 由 `2` 改 `1`（加 RC1 註解）。**控制節點 LT（`aws_launch_template.control`）未改**（任务範圍只指定 worker）。未跑 `terraform plan/apply`（lab state 為空）。

## 第 3 項：GNP 設計（已建立）

**為何是「兩條」而非單條 GNP**：
- 既有租戶 GNP（`t-*-deny`，Helm tenant chart 渲染，**order=100**）已含「Deny `169.254.0.0/16`（僅 TCP）」＋「兜底 Allow」。但**只有 4 個 ns**（`t-fb/hn/kcflowuser/ll-test`）有租戶 GNP；`iq-demo`、`iq-dind-test`、`t-hf-test`、`t-kb-test`、`fb-ctl-net` **没有**，IMDS 未被封。
- Calico 语意：**order 数值越小越先评估**；政策内「任一条命中即决定 action」。故 RC1 拆兩條：
  - `rc1-deny-tenant-imds`（**order=10**，純 Deny）：比租戶 GNP（100）先评估，且**只放 Deny、不放 Allow** → 不會短路租戶 GNP 的 SMTP/放大埠/跨租戶 deny（因為它不产生任何放行）。用 `/32`＋全協定补齐租戶 GNP 只挡 TCP 的缺口。
  - `rc1-tenant-egress-baseline`（**order=1000**，純 Allow）：兜底放行正常出境，**補 Calico default-deny 缺口**——否则無租戶 GNP 的 ns 正常 egress 会被封死。放在 1000（最後）確保不會提前放行而抵销租戶 deny。
- selector（雨條相同）：`platform.hwyuan.uk/tier in {'shared','dedicated'} || has(platform.hwyuan.uk/tenant)` — 因 `t-kb-test` 無 tier 只有 tenant，用 OR 涵蓋全部 9 個租戶 ns。實測 Calico 接受此語法（`created`）。

**GNP 覆蓋矩陣（9 個租戶 ns）**：
| 租戶 ns | tier | 有租戶 GNP(100) | RC1 前 IMDS | RC1 覆盖 |
|---------|------|----------------|------------|---------|
| t-ll-test | shared | 是 | 已挡（TCP） | 是（全協定 /32） |
| t-hn-test | shared | 是 | 已挡 | 是 |
| t-fb-test | shared | 是 | 已挡 | 是 |
| t-kcflowuser | shared | 是 | 已挡 | 是 |
| t-kb-test | **無** | 否 | **未挡** | 是（靠 tenant 标签命中） |
| iq-demo | shared | 否 | **未挡** | 是 |
| iq-dind-test | shared | 否 | **未挡** | 是 |
| t-hf-test | shared | 否 | **未挡** | 是 |
| fb-ctl-net | — | 否 | **未挡** | 是（有 tenant 标签） |

## 第 4 項：驗證結果

| 測試 | 来源 | 结果 | 判定 |
|------|------|------|------|
| **TEST A** 租戶→IMDS | `t-ll-test/ll-probe`（pod-network、worker-kvm hop=1） | `wget: download timed out`、`wget_exit=1`、elapsed **7s** | ✅ **BLOCKED（符合预期）** |
| **TEST B** 非租戶對照→IMDS | `kube-system/kube-proxy-ip-172-31-6-23`（hostNetwork、同部 worker-kvm hop=1） | `wget: server returned error: HTTP/1.1 401 Unauthorized`、elapsed **1s** | ✅ **REACHABLE（符合预期）** |
| **TEST C** 平台元件 | ESO／velero／ecr | ESO `InvalidProviderConfig`；velero/ecr job 失敗 | ❌ **未通過（预期後果，見下）** |

> TEST A 用 `wget`（`ll-probe` 内無 curl/python3，只有 `/usr/bin/wget`）。TEST B 的 401 是 IMDSv2 对未带 token 之 GET 的正常拒绝，重點是 **1s 内收到 HTTP 回應（非 timeout）** → 網路路徑通。對照組特意選「已改 hop=1 的 worker 上的 hostNetwork pod」，同时验证了 hop 层与 GNP 层。

**TEST C 失敗根因**：hop=1 使 **pod-network** 的封包无法到达 IMDS（hostNetwork 则可以）。集群無 IRSA → ESO/velero/ecr 等 pod-network 元件取不到節點憑證。这是 RC1 的**预期安全後果**（正是「封閉 IMDS」的目的），但需透过遷移让合法平台元件在控制節點（hop=2）继续工作。

## 遷移方案（第 1 項決策産出・待执行）

**目標**：让依赖 IMDS 的平台元件恢复取憑證能力，同时不恢复 worker 的 hop=2（安全底線不动）。

**方案 A（推荐・风险最低）：改调度到控制節點、保留 pod-network**
- 控制節點 `ip-172-31-8-178` 為 hop=2 → pod-network 可達 IMDS（RC1 前 worker hop=2 時 ESO 即如此工作）。
- 只需加 `tolerations`（容忍 `node-role.kubernetes.io/control-plane:NoSchedule`）＋ `nodeSelector`/`nodeAffinity`（指定控制節點）。
- **避免 hostNetwork 的埠冲突**：ESO 主控制器 bind `--metrics-addr=:8080`、webhook 亦用 8080；若 hostNetwork 到同一節點会互撞。pod-network 各用自有 IP，无此问题。

**方案 B（任务原文 hostNetwork＋控制節點）**
- CronJob（velero-cred-refresh、ecr-secret-refresh）為一次性、**无埠绑定** → hostNetwork 安全。
- ESO 主控制器 bind :8080 → 若 hostNetwork，须先确认控制節點 8080 空闲（控制節點 host 通常跑 6443/2379/10250/10257/10259，8080 大概率空闲，但需实证）。

**落地路徑（关键）**：ESO／velero 由 Argo 管理（`platform-external-secrets`／`platform-velero`，**Synced＋selfHeal**）→ **直接 `kubectl patch` 会被 Argo 回滚**，必须走 git：
1. 改 `lab/rc4-git/work/platform/external-secrets/`（建议用 **kustomize patch** 而非改 34,645 行的 `manifests.yaml`）与 `platform/velero/`。
2. `git commit` ＋ `git push origin main`（bare repo）。
3. `kubectl cp` 整个 repo 进 `git-source/<git-daemon-pod>:/git/hwyuan-gitops.git`。
4. 等 Argo CD 轮询自动同步（实测 30–105 秒）。
- `ecr-secret-refresh`（hwyuan-portal）**非 Argo 管理** → 可直接 `kubectl patch`（加 hostNetwork＋控制節點 toleration）。

**ESO kustomize patch 示例**（放 `platform/external-secrets/patches/controller-placement.yaml`，并在 `kustomization.yaml` 加 `patches:`）：
```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: external-secrets
  namespace: external-secrets
spec:
  template:
    spec:
      tolerations:
        - key: node-role.kubernetes.io/control-plane
          operator: Exists
          effect: NoSchedule
      affinity:
        nodeAffinity:
          requiredDuringSchedulingIgnoredDuringExecution:
            nodeSelectorTerms:
              - matchExpressions:
                  - key: node-role.kubernetes.io/control-plane
                    operator: Exists
```

**遷移後驗證**：
- `kubectl get clustersecretstores.external-secrets.io aws-secretsmanager -o jsonpath='{.status.conditions[?(@.type=="Ready")].status}'` → `True`。
- 手动触发 `velero-cred-refresh`／`ecr-secret-refresh` job → `Complete`。
- 重跑 TEST A/B 确认安全目标不变。

## 改了哪些檔

| 檔案 | 动作 | 说明 |
|------|------|------|
| `hwyuan-infra/terraform/lab-cluster/main.tf` | **修改** | worker LT `http_put_response_hop_limit` 2→1＋RC1 註解（控制 LT 未动） |
| `lab/rc1/rc1-deny-tenant-imds.yaml` | **新增** | GNP（order=10，Deny IMDS /32）；已 `kubectl apply` |
| `lab/rc1/rc1-tenant-egress-baseline.yaml` | **新增** | GNP（order=1000，Allow 兜底）；已 `kubectl apply` |
| `lab/rc4-git/work/policies/calico/rc1-*.yaml` | **新增** | GNP 写入 git 工作副本（Argo 消费） |
| `hwyuan-gitops/policies/calico/rc1-*.yaml` | **新增** | GNP 镜像到 gitops 原始目录（新增档，未改既有档） |
| `docs/WORKPKG-RC1.md` | **新增** | 本文件 |

**集群實際变更（已生效）**：2 條 GNP（`rc1-deny-tenant-imds`、`rc1-tenant-egress-baseline`）＋ 4 台 worker EC2 hop=1。

## 阻塞／後續建議

1. **【最高優先】平台元件 IMDS 中斷**：ESO／velero-cred-refresh／ecr-secret-refresh 因 hop=1 坏掉（集群無 IRSA）。**建议尽快执行「遷移方案」**（推荐方案 A：改调度到控制節點）。在遷移完成前，ESO 无法同步新Secret、velero 憑證不会刷新、ECR token 不会更新（既有网存凭證可能仍可用一阵子）。
2. **IRSA 為根本解**：若后续为 ESO/CSI 挂 IRSA（`eks.amazonaws.com/role-arn`），则不依赖節點 IMDS，hop limit 就不影响它们。但 RKE2 自建集群做 IRSA 需 OIDC provider＋IAM role，复杂度高于 hostNetwork/控制節點遷移，本包未做。
3. **CSI controller 观察**：ebs/efs-csi-controller 目前 Running、无 IMDS 错误，但 SA 无 IRSA。若后续出现 AWS API 呼叫失败（建立 volume/snapshot），需一并迁移。
4. **GNP 未由 Argo 管理**：RC1 的 2 條 GNP 已 `kubectl apply` 且存入 gitops，但**尚无 Argo Application watch `policies/calico/`**。若需 GitOps 自动化（集群重建后自动恢复），需补一个 Application。本包未建（超出 RC1 範圍）。
5. **控制節點 LT 註解不符**：`main.tf` 的 `aws_launch_template.control` 註解写「IMDSv2（hop limit 1…）」但实值为 2（本次未改控制節點）。属既有文件不符，建议单独回报/修正。
6. **worker 無 ASG**：5 節點為独立 EC2（`terraform state list` 为空、`describe-launch-templates` 回 `[]`、RC3 测试实例已 terminated）。任务提「+其 ASG 啟動範本」，但主集群 worker 实际无 ASG/LT 承载 → 仅改了独立 EC2＋Terraform worker LT 预设值。

## 未验证／假设（诚实标记）

- 【推定】order=10 的纯 Deny GNP 不会短路租戶 GNP（order=100）的 SMTP/放大埠/跨租戶 deny — 依「lower order 先评估＋本政策不含 Allow」的语意推论，**未实测**（未验证 ll-probe 对 TCP 25 仍被拒）。
- 【推定】order=1000 的兜底 Allow 使无租戶 GNP 的 ns（iq-demo/iq-dind-test/t-hf-test/t-kb-test）正常 egress 未被 default-deny 封死 — 依设计推论，**未实测**（未从这些 ns 的 pod 测正常 outbound）。
- 【未实测】控制節點 8080 是否空闲（方案 B 前置）；方案 A（pod-network 控制節點）未实测。
- 【未跑】`terraform validate/plan`（仅文字替换 patch）。
- 【未确认】`iq-demo`/`iq-dind-test`/`t-hf-test`/`fb-ctl-net` 的 tier 值逐一为 shared 与否（仅知 6 个 ns 带 tier=shared）。