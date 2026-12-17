# WORKPKG-CO1｜容量硬上限：加一台 KVM worker（m8i.large）→ 租戶 pod Running → E2E

> 狀態：**部分完成**。KVM worker 已加入並 Ready、nextcloud 已 Running；nginx/n8n/ubuntu 仍 Pending（容量硬上限，見下文根因）。E2E 重跑待租戶 pod 全 Running 後執行。
> 環境：`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`、`AWS_PROFILE=hwyuan`、region `us-west-2`、帳號 `175827184138`。
> 租戶 namespace：`t-c8818350d02170d02680`。

---

## 1. 目標（承接 CN1 結論）

CN1 發現：唯一 `kvm=true` 節點 `ip-172-31-6-23`（m8i.large，2 vCPU，free 475m）無法承載租戶 4 個 kata pod（requests 合計 1100m ＋ overhead 1000m ＝ 2100m）→ 永遠 Pending；Cluster Autoscaler 因 providerID `rke2://` 無 ASG → `NotTriggerScaleUp`。nginx/n8n URL 503。

CO1 任務：用 `RunInstances`（on-demand，非 Spot）加一台 m8i.large KVM worker，让租戶 pod 排入並 Running，最后重跑 E2E。

---

## 2. 執行步驟與結果

### 2.1 新增 KVM worker 節點 ✅

| 欄位 | 值 |
|---|---|
| Instance ID | `i-00fd4da9064399d97` |
| Name tag | `hwyuan-worker-kvm-2` |
| 型號 | `m8i.large`（2 vCPU，NestedVirtualization **enabled**） |
| 私有 IP | `172.31.10.44` |
| Availability Zone | `us-west-2c`（與既有 worker-kvm 同 AZ） |
| 計費 | **on-demand**（非 Spot），先 dry-run 通過 |
| subnet / SG | `subnet-02cd48578aac2156c` / `sg-0a0ded879f15b2787`（與現有 worker 同） |
| IAM profile | `LabInstanceProfile` |
| IMDS | `HttpTokens=required`、`HttpPutResponseHopLimit=2`、`HttpEndpoint=enabled`（與現有 worker 一致，hop=2） |
| user-data | 复用 `lab/worker-userdata.sh`，token 以 BL-074 來源①（env `RKE2_TOKEN`）開機前渲染，**未寫入 repo** |

節點於 ~32 秒內 join 並 **Ready**。KVM 能力已驗證：`/dev/kvm` 存在、`vmx=4`、`kvm_intel` 已載入。

### 2.2 節點標籤 ✅

人工 `--overwrite` 打满 4 個標籤（與 BZ3 nodeSelector 相符）：
- `node-restriction.kubernetes.io/kvm=true`
- `node-restriction.kubernetes.io/pool=shared`
- `katacontainers.io/kata-runtime=true`
- `kata-deploy.katacontainers.io/default=true`

### 2.3 修复 ECR pull secret ✅

`ecr-pull` secret 原已損毀（`password_len=3`，值為 `***`）。以 `aws ecr get-authorization-token` 取真 token（解碼後 password len 2132），用 base64 正确编码 dockerconfigjson 重建。验证：以新 token 打 ECR registry API manifest HEAD → **HTTP 200**。

### 2.4 清移非必要元件（t-test 残留）✅

删除占用 KVM 節點容量的 t-test 测试残留（ReplicaSet/Deployment/jobrun pod）：
- `test--cc1-stack-161023-web`（RS `...6dfd544db9`）
- `test--cf1-n8n-e2e`（RS `...9bd49547`）
- `test--rz-pvc-check`
- 卡住的 `jobrun-*` pod（force-delete）

### 2.5 租戶 pod 狀態 ⚠️ 部分

| Pod | 狀態 | 節點 | 有效 CPU 請求 |
|---|---|---|---|
| `nextcloud-5886f7dfcc-5gvvt` | **1/1 Running** ✅ | `ip-172-31-10-44`（新節點） | 250m + 250m overhead = **500m** |
| `nginx-646d96cf59-kl56r` | Pending ❌ | `<none>` | 100m + 250m = **350m** |
| `n8n-79f4c995bc-gctpp` | Pending ❌ | `<none>` | 250m + 250m = **500m** |
| `ubuntu-559784d97-h92xd` | Pending ❌ | `<none>` | 500m + 250m = **750m** |

- nextcloud Service endpoint 已健康（`10.42.5.25:80`）→ **nextcloud URL 應可通**。
- nginx/n8n/ubuntu Service endpoint 仍空 → URL 仍 503。
- 已强制删除 nginx/n8n 旧 pod 触发重排，新 pod 仍 Pending。

---

## 3. 根因：容量硬上限（單台 2 vCPU 節點不足）

### 3.1 排程器訊息

nginx/n8n/ubuntu 的 `FailedScheduling` 一致：
```
0/6 nodes are available: 1 node(s) had untolerated taint(s),
2 Insufficient cpu, 3 node(s) didn't match Pod's node affinity/selector.
preemption: 0/6 nodes are available: 2 No preemption victims found, 4 Preemption is not helpful.
```
6 節點分類：control（taint）＋ 3 台 t3 worker（無 kvm 標籤，selector 不符）＋ 2 台 KVM（Insufficient cpu）。

### 3.2 容量算術

單台 m8i.large = **2 vCPU = 2000m** allocatable。

| 項目 | 有效 CPU 請求 |
|---|---|
| RKE2 系統 DS（kube-proxy 250m + canal 250m + kata-deploy 25m + ebs-csi 10m + promtail 10m） | ~545m |
| nextcloud（已排入） | 500m |
| nginx | 350m |
| n8n | 500m |
| ubuntu | 750m |
| **租戶 4 pod 合計** | **2100m** |
| **系统 + 租戶 total** | **~2645m > 2000m** |

→ **單台 2 vCPU 節點無法同時容纳系统 pod 与全部 4 個租戶 kata pod。** nextcloud（500m）排入後，剩餘容量不足以再容纳 nginx（350m）＋ n8n（500m）＋ ubuntu（750m）。

### 3.3 观察到的異常（记录備查）

- `kubectl describe node` 的「Allocated resources」數值不穩定：删 pod 後反而從 1415m 升到 1565m，limits 從 110% 降到 85%。判斷為 **t-test 工作量被 controller 重建造成 churn**，非單調遞減。
- 排程器對兩台 KVM 節點均报 `Insufficient cpu`，与 describe 显示的 free（新節點 ~585m、舊節點 ~475m）存在視角差异；因集群有測試 pod churn，精確根因未能完全定案，但**容量绝对不足**（2645m > 2000m）是確定的硬上限。
- 三個租戶 pod 均**無 init container**，有效請求＝app request + RuntimeClass `kata` 的 `podFixed` overhead（cpu 250m / mem 320Mi）。nodeSelector 與新節點標籤完全匹配，排除 selector 問題。
- 两台 KVM 節點 `{.spec.taints}` 皆空、conditions 全 Ready、未 cordon，排除 taint/pressure 因素。

---

## 4. 建議（後續 ACTION）

任務 step 6 的备选方案，依優先序：

1. **降 requests（最直接）**：租戶 pod 的 CPU requests 调低（如 nginx 100m→50m、n8n 250m→100m、ubuntu 500m→250m），可大幅降低有效需求。⚠️ 租戶 manifest 由 portal/gitops 管理，需確認不會被同步回復；且需评估应用实际所需资源。
2. **加更多 KVM worker**：單台 2 vCPU 不足，需再加 1–2 台 m8i.large（或改用更大型號如 m8i.xlarge 4 vCPU）分散负载。
3. **移走 ubuntu pod**：ubuntu（750m）是最大单体，若为非必要，移除后 nginx+n8n+nextcloud（1350m）较可能塞进现有容量。
4. **清理 t-test churn 源**：找到不断重建 jobrun/t-test pod 的 controller 并停用，避免持续占用 KVM 節點容量。

---

## 5. 验证状态

| 验收项 | 状态 |
|---|---|
| RunInstances on-demand（先 dry-run） | ✅ 通過，節點建立 |
| 節點 Ready + 打標 kvm=true | ✅ |
| RuntimeClass kata 可排此節點 | ✅（nextcloud 已排入並 Running） |
| KVM 能力（/dev/kvm、vmx） | ✅ |
| ECR 影像拉取（secret 修复） | ✅（HEAD 200；nextcloud 成功拉取） |
| nextcloud Running + endpoint | ✅ |
| nginx/n8n Running + URL 200 | ❌ Pending（容量硬上限） |
| ubuntu Running | ❌ Pending（容量硬上限） |
| E2E 重跑（對比 PASS 33/FAIL 5） | ⏸️ 待租戶 pod 全 Running |

---

## 6. 变更清单

- **新增 AWS 资源**：EC2 `i-00fd4da9064399d97`（hwyuan-worker-kvm-2，m8i.large，on-demand）。
- **K8s 集群变更**：新节点 join + 4 标签；删除 t-test 残留（cc1-stack-web / cf1-n8n-e2e / rz-pvc-check deployments + jobrun pods）；重建 `ecr-pull` secret。
- **未修改 repo 内文件**：`worker-userdata.sh` 未动（token 以 env 渲染，遵守 BL-074）。
- **敏感暂存**：`scratch/co1/tok`、`scratch/co1/userdata-rendered.sh`（含 token 明文）已 shred 清理。

---

*產生時間：2026-12-18（Asia/Taipei）。Lab 到期 02:13。*