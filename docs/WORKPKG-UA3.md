# WORKPKG-UA3｜lab/**＋1.11a／1.12 實測（0.20、1.11、1.25、1.55、1.11a、1.12）

- **日期**：2026-12-17（台北）
- **範圍**：STATUS-MATRIX.md（v12）六列推進；只動 `lab/**` ＋必要範圍（`hwyuan-infra` 模組一行 bug 修正，見 §5.3）
- **環境**：`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`（SSM tunnel）、`AWS_PROFILE=hwyuan`、us-west-2、RKE2 v1.37.3+rke2r1、5 節點全 Ready
- **規則遵守**：不刪不搬檔；未改 STATUS-MATRIX.md；無明文 token 寫入任何檔案

## 0. 結論摘要（六列狀態變化）

| 列 | 原狀態 | UA3 後 | 關鍵進展 |
|---|---|---|---|
| 1.12 | 部分（sandbox 起不來，t3 無 KVM） | **DoD 達成** | Kata Pod 於 KVM 節點 Running，節點上看得到 `qemu-system-x86_64`（`accel=kvm`）VM 程序；DS 4/4 |
| 1.11a | 部分（寫爆未實測） | **DoD 主要項達成** | LimitRange 注入實測＋寫爆 600Mi>500Mi 被 Evicted、節點 DiskPressure=False |
| 1.55 | 部分 | **主要成功指标達成** | postgres PVC 重啟存活、HPA 扩缩双向實測、NodePort 15/15=200、backend /health 200；殘：截圖存档、停控制節點演練（PD-8） |
| 1.25 | 部分（apply 未執行＋AMI 未填） | **LT apply 完成** | 三池 LT＋專屬 SG 建入帳號；發現並修正模組 base64 bug；殘：私有子網/無公網 IP 語意偏差（§7） |
| 1.11 | 部分 | **部分推進** | 4 worker 全標 `pool=shared`、IMDSv2 required 全節點實測、/dev/kvm 實測；殘：shared 池 ASG/LT（屬 0.21/0.22 lab-cluster，未 apply） |
| 0.20 | 部分（代碼層完成未 apply） | **userdata 驗證完成** | BL-074 三来源 token 注入在檔、無明碼；lab-cluster 未 apply（決策：見 §7.3） |

## 1. 1.12 Kata 實際跑（DoD：節點上看得到 VM 程序）✅

前置實測（SSM Run Command → `i-0eacd984ee9376403`／ip-172-31-6-23）：

```
/dev/kvm：KVM_OK（crw-rw-rw- root:kvm）
rke2 config：server: https://172.31.8.178:9345（agent）；無 node-external-ip；無 tls-san
根碟：58G 总、41% 用、34G avail；nproc=2（m8i.large）
```

Kata Pod（新增 `lab/k8s/kata-kvm-proof.yaml`，ns `ua3-kata`）：

- `runtimeClassName: kata`＋`nodeSelector kubernetes.io/hostname: ip-172-31-6-23`＋toleration `platform.hwyuan.uk/pool=shared:NoSchedule`
- RC `kata` 的 scheduling nodeSelector 三標籤（`kata-deploy.katacontainers.io/default`、`katacontainers.io/kata-runtime`、`node-restriction.kubernetes.io/pool`）KVM 节点全符合 → **約 100 秒內 Running**（VM 開機耗时，對比 t3 時期直接 FailedCreatePodSandBox）

節點上 VM 程序直接證據（SSM `ps`）：

```
137072 qemu-system-x86_64 -name sandbox-80b3ed139e306e2f... -machine accel=kvm ... -smp 1 -m 544M   ← UA3 kata-kvm-proof
 5537 qemu-system-x86_64 -name sandbox-7b6763b2a4466158... -machine accel=kvm ... -smp 2 -m 1056M  ← t-ll-test/ll-probe（既有）
```

- 兩 VM 均 `-machine accel=kvm`；`/proc/<qemu-pid>/fd` 中 `/dev/kvm` fd 計數 6／4（**KVM 加速直接使用实证**）
- 兩個 sandbox 都对应集群内 Running 的 kata pod（`ua3-kata/kata-kvm-proof`、`t-ll-test/ll-probe`），**無洩漏 sandbox**
- 對照 WORKPKG-AV 時期錯誤（t3.large 無 `/dev/kvm` → `timed out waiting for QMP ready: Connection refused`）：根因確認＝無 KVM；m8i.large＋Nested Virtualization 节点上完全解決
- kata-deploy DS：UA3 补標籤後 **4/4 Ready**（nodeSelector `node-restriction.kubernetes.io/pool=shared`，4 worker 全覆蓋）

## 2. 1.11a LimitRange＋寫爆驅逐實測 ✅

新增 `lab/k8s/ua3-limitrange.yaml`（ns `ua3-evict`）：

1. **LimitRange 注入**：無 resources 宣告的 pod `ua3-lr-defaults` 被 apiserver 注入
   `requests {cpu 100m, memory 128Mi, ephemeral-storage 100Mi}`／`limits {cpu 1, memory 1Gi, ephemeral-storage 500Mi}` ✓（與 WORKPKG-IV §四一致）
2. **寫爆驅逐**：`ua3-lr-writeburst`（emptyDir＋`dd 600Mi`）→ **Evicted**：
   `Evicted|Pod ephemeral local storage usage exceeds the total limit of containers 500Mi.`
   節點 `ip-172-31-38-199` **DiskPressure=False** ✓（DoD「写爆 Pod 被驱逐且节点不进 DiskPressure」達成）
3. 門檻定案引用：控制節點 `evictionHard nodefs.available<1Gi,imagefs.available<1Gi`＋systemReserved（WORKPKG-CF/IV）；worker RKE2 預設 5%（30G 碟≈1.43Gi）；IV 已證 500Mi 寫爆不及門檻，UA3 以 LimitRange 容器上限補上實證路徑
4. 殘留：「映像上限拒絕／導流」未做——屬 admission policy 範疇，且 4 個 legacy `kyverno.io/v1` ClusterPolicy 全 READY=False（`legacy kyverno.io policies are no longer supported`），待 1.17 遷移後處理

## 3. 1.55 端到端驗收 ✅（主要項）

| 成功指标 | 實測結果 |
|---|---|
| 副本分散 | nginx 3 副本落 3 不同 worker（30-184／0-41／38-199）；whoami 2 副本分散 ✓ |
| HPA 扩 | loadgen 1→6：CPU 24%→100%→**121%**，whoami 2→3→4→**5**（max），`SuccessfulRescale` 事件 ✓ |
| HPA 缩 | loadgen 6→1：CPU 降至 10%，經 300s downscale 稳定窗口後 5→4→**2**（t≈357s），HPA 事件記錄 ✓ |
| PVC 持久 | postgres 寫入 marker row → 刪 pod（Recreate）→ 新 pod 10s Ready → `count=1, marker_survived=t`；PVC `postgres-pvc` 持续 Bound（gp3 1Gi RWO）✓ |
| 重新平衡 | descheduler CronJob 每 2 分鐘一轮、job Completed ✓ |
| CA 自動加入/縮回 | `kube-system/cluster-autoscaler` 1/1 Running；端到端扩容实测引 RC3（STATUS-MATRIX v12 已結案）；本轮未重跑（避免新增 EC2 成本） |
| 手動調整 | UA3 即手動 `kubectl scale` loadgen 1→6→1 双向 ✓ |
| 網站可存取 | **NodePort 15/15 全 200**：5 公網 IP（44.248.230.50／34.212.121.155／54.245.205.148／52.24.195.66／16.148.22.70）× 30080(nginx)/30081(whoami)/30090(portal)；backend `/health` → `200 {"status":"ok"}`（cluster 內 exec）✓ |

殘留（未做，如實記錄）：

- **營運畫面截圖存档**：無截圖管線，未做（待處理）
- **停控制節點演練＋自動恢復**：依 PD-8 決策跳過（停控制節點有 Lab 環境不可逆風險）；控制節點 25h 無异常、etcd Ready 可作間接佐證
- demo 全 pod 於 ~3h 前 restart 2–3 次：根因未查（時間戳一致，疑节点/etcd 事件），不影響本輪驗收

## 4. 1.11 集群側推進 ✅（部分）

- **/dev/kvm 實測**：KVM 節點 `KVM_OK`（§1）✓；其余 4 節點（t3.large 系）無 KVM——Kata 僅限 KVM 節點，屬既定架構
- **IMDSv2 實測**（`describe-instances MetadataOptions`）：5 節點全 `tokens=required` ✓；hop limit：4 worker＋KVM 節點＝**1** ✓（DoD），控制節點＝2（偏差，見 §7.2）
- **pool=shared 標籤**：UA3 补 `ip-172-31-30-184`、`ip-172-31-38-199` → **4 worker 全標** `node-restriction.kubernetes.io/pool=shared`；kata-deploy DS 隨即 2/4→**4/4** ✓
- **attestor**：`node-attestor` deployment 不存在（1.27a 範疇）；标签現為手动/既有套用
- **userdata（BL-074）**：`lab/control-userdata.sh`／`lab/worker-userdata.sh` 三来源 token 注入（env→file→SSM `/hwyuan/rke2-token`）＋fail-fast 在檔，無明碼 ✓
- 殘留：shared 池三 ASG（shared-a/b/c）＋對應 LT 屬 `terraform/lab-cluster`（0.21/0.22），**未 apply**（§7.3）

## 5. 1.25 專屬節點 Launch Template apply ✅

### 5.1 前置盤點
- 帳號內原本**沒有任何 Launch Template**（`describe-launch-templates` 空）
- 三池 AMI 實查 available：x86 `m6i.large`→`ami-09233953b3b64def8`（al2023 kernel-6.1 x86_64）、graviton `m7g.large`→`ami-05b19aba6981d0340`（arm64）、gpu `g5.xlarge`→`ami-0c98a24564c63f2fa`（DL Base OSS Nvidia Ubuntu 22.04）
- STS 凭证衝突釐清：`lab-cluster/main.tf` 註稱「STS 已失效」，但 WORKPKG-KG DryRun 实证有權；UA3 以**真實 apply 成功**終結此疑問——`create-launch-template` 有权

### 5.2 apply 結果（harness：`~/.hermes/profiles/mian/cache/scratch/ua3-dedicated-lt/`，本地 state，不入 repo）

```
aws_launch_template.dedicated["x86"]      → lt-0a607f9d8f7fd8899（hwyuan-dedicated-x86）
aws_launch_template.dedicated["gpu"]      → lt-02ea8bd1424b0a7bc（hwyuan-dedicated-gpu）
aws_launch_template.dedicated["graviton"] → lt-0105450d6d3c05d57（hwyuan-dedicated-graviton）
aws_security_group.dedicated              → sg-0c14669ccb57a454d（hwyuan-dedicated-nodes-sg）
Apply complete! 4 added（含重跑後共 4 資源；SG 於第一次 apply 已建）
```

LT 內容抽查（AWS 实查＋base64 解碼）：

- x86：`RKE2_VERSION="v1.31.5+rke2r1"`、`NODE_TAINTS="node-restriction.kubernetes.io/pool=dedicated:NoSchedule"`（startup＋租戶 taint 由模板寫入 taints 檔）、`INSTALL_NVIDIA="false"`
- gpu：`INSTALL_NVIDIA="true"`（驅動＋container toolkit 安裝分支）✓
- **無任何 token／密碼／憑證**（grep 命中 4 處全為「本模板不含 token」註解）✓ DoD
- NIC `associate_public_ip_address=false`、50GB gp3 encrypted、IMDSv2 required、`create_before_destroy` ✓

### 5.3 模組 bug 修正（必要範圍，一行）

第一次 apply 失敗：`InvalidUserData.Malformed: Invalid BASE64 encoding of user data`（三池全敗）。

- **根因**：`modules/dedicated-node/main.tf` 註稱「AWS provider 會自動 base64 編碼 user_data」——实测 **provider v5.100.0 對 `aws_launch_template` 不会**（DEBUG log 显示明文 `%23%21%2F...` 直接送出；auto-encode 仅存在於 `aws_instance`）。KG 時期只跑 validate/plan/DryRun，未暴露此 bug
- **隔离实验**：同一模板內容经 CLI base64 後建 LT 成功；`base64encode(templatefile(...))` 最小配置 apply 成功
- **修正**：`modules/dedicated-node/main.tf` 模板分支包一層 `base64encode()`＋註解更新（`var.user_data` 分支维持原行为）；修正後 harness apply 成功
- 影響面：`use_userdata_template=true` 路径此前从未成功 apply 過，無既有消费者受影響

## 6. 0.20 userdata／IaC 現況驗證

- `lab/control-userdata.sh`／`lab/worker-userdata.sh`：BL-074 三来源注入＋fail-fast 在檔、無明碼 ✓（§4）
- 控制節點 config 实測：`server: https://172.31.8.178:9345`、無 `node-external-ip`（DEPLOY_STATE 坑已规避）、無 tls-san 殘留
- `terraform/lab-cluster`（0.20–0.23 正式化）：validate 通過、**未 apply**——決策見 §7.3
- etcd 獨立 gp3 卷（AZ a）：屬 lab-cluster apply 範疇，未執行；現行控制節點根碟直接承載 etcd（現況風險已知，WORKPKG-RC 系列有記錄）

## 7. 偏差、殘留與待處理

1. **1.25 私有子網偏差**：default VPC 四子網全 `MapPublicIpOnLaunch=True`、無私有子網可用；harness 以「專屬 SG（ingress 僅 lab SG／自身）＋LT 層 `associate_public_ip_address=false`」達成「無公網 IP＋專屬安全群组」語意。DoD 字面「私有子網」需先建 VPC 結構（超出本輪範圍）→ **待處理**
2. **控制節點 IMDS hop limit=2**（DoD 0.20 要求 1）：4 worker＋KVM 節點皆 1；控制節點為手动 launch 遗留。修改屬低風險 API 但涉控制節點，本輪未動 → **待處理**（建議後續 `modify-instance-metadata-options`）
3. **lab-cluster 未 apply 決策**：apply 會建與現行手动叢集並存的 LT/ASG/卷（含潜在 EC2 成本與衝突）；且「STS 失效」註稱与 KG DryRun 实证衝突（UA3 已证有權）。本輪只完成 dedicated-node（1.25）apply；0.20–0.23 apply 需明確決策（是否採納手动叢集為孤兒資源、或重建）→ **待決策**
4. **Kyverno legacy 全失效**：4 個 `kyverno.io/v1` policy READY=False → 1.17 的 kata/pool 注入與「映像上限拒絕」皆不生效；迁移 `policies.kyverno.io` 属 1.17 範疇 → **待處理**
5. **測試資源残留**（依「不刪」規則保留）：`ua3-kata/kata-kvm-proof`（sleep 3600，~1h 後自动Completed）、`ua3-evict/ua3-lr-defaults`（sleep 600 已完成一轮、restartPolicy Always 重啟中）、`ua3-evict/ua3-lr-writeburst`（Evicted，依 APPLY_STATE 先例保留）；UA3 測試 ns 未刪
6. **1.55 截圖存档／停控制節點演練**：未做（§3）
7. **NLB TG 未納管新節點**（WORKPKG-GV 残留）：172.31.6.23 不在任何 TG → 入口實質單點；本輪未動（屬 NLB/Traefik 範疇）

## 8. 改动文件清单

| 文件 | 动作 | 说明 |
|---|---|---|
| `lab/k8s/kata-kvm-proof.yaml` | **新增** | 1.12 Kata KVM 节点实跑 manifest（ns ua3-kata） |
| `lab/k8s/ua3-limitrange.yaml` | **新增** | 1.11a LimitRange＋寫爆實測 manifest（ns ua3-evict） |
| `hwyuan-infra/terraform/modules/dedicated-node/main.tf` | **修正一行** | `base64encode(templatefile(...))`＋註解（§5.3，必要範圍） |
| `docs/WORKPKG-UA3.md` | **新增** | 本文件 |
| 集群状态 | 变更 | 2 節點补 `pool=shared` 標籤；建 ns `ua3-kata`／`ua3-evict`＋3 測試 pod；HPA/loadgen 扩缩还原（loadgen=1、whoami=2）；AWS 建 3 LT＋1 SG（1.25） |

未动：STATUS-MATRIX.md、hwyuan-gitops、hwyuan-operators、hwyuan-portal、任何敏感檔（token/密码/kubeconfig 内容未读取未写入）。

## 9. 驗證總表

| 項 | 結果 |
|---|---|
| 1.12 節點看得到 VM 程序 | ✅ qemu-system ×2、accel=kvm、/dev/kvm fd |
| 1.12 DS pool=shared 選節點 | ✅ 4/4 |
| 1.11a LimitRange 注入 | ✅ 三類 resources 全注入 |
| 1.11a 寫爆驱逐＋不進 DiskPressure | ✅ Evicted／False |
| 1.55 HPA 扩／缩 | ✅ 2→5→2，事件记录 |
| 1.55 PVC 重啟存活 | ✅ marker row 存活 |
| 1.55 NodePort 端到端 | ✅ 15/15=200＋backend health 200 |
| 1.25 三池 LT apply | ✅ lt-0a60…／lt-02ea…／lt-0105…＋sg-0c14… |
| 1.25 userdata 無 token | ✅ 解碼抽查 |
| 1.11 IMDSv2 required | ✅ 5/5（hop：worker 1、控制 2 偏差） |
| 1.11 /dev/kvm | ✅ KVM 節點 |
| 0.20/1.11 userdata BL-074 | ✅ 三来源注入在檔、無明碼 |
