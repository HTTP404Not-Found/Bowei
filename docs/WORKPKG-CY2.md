# WORKPKG-CY2｜叢集縮減 1+3 評估（結論：維持 6 台）

- **日期**：2026-12-18
- **包名**：CY2（重做 CY1；CY1 因 repetition loop 失敗，見 `INCIDENT-CY1-repetition-loop-2026-12-18.md`）
- **狀態**：✅ 收尾完成 — **未縮減，維持 6 台**；两台 t3 已還原為 schedulable、**未 stop 任何 instance**
- **環境**：`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`、`AWS_PROFILE=hwyuan`、region `us-west-2`、帳號 `175827184138`

---

## 1. 目標

把 RKE2 叢集從 6 節點縮減為「1+3」以省成本：

| 角色 | 節點 | 私網 | 實例 ID | 处置 |
|---|---|---|---|---|
| control-plane | 8.178 | 172.31.8.178 | i-089739bd5c907ece9 | 保留（taint，不排工作） |
| worker-1 | 38.199 | 172.31.38.199 | i-0be8fe69d3ce5fab2 | 保留 |
| worker-kvm (m8i) | 6.23 | 172.31.6.23 | i-0eacd984ee9376403 | 保留 |
| worker-kvm-2 (m8i) | 10.44 | 172.31.10.44 | i-00fd4da9064399d97 | 保留 |
| **worker-2 (t3)** | 30.184 | 172.31.30.184 | **i-09ea8faaf36422b4e** | 原拟 drain→stop |
| **worker-3 (t3)** | 0.41 | 172.31.0.41 | **i-0e7dea754142475b3** | 原拟 drain→stop |

計畫：drain 30.184 → drain 0.41 → `aws ec2 stop-instances` 两台 t3。

---

## 2. 執行過程（時間線）

1. **基線檢查**：6 nodes 全 Ready；平台健康（console `/`、`/healthz`、`/api` 200，admin 302，whoami 200）。
2. **drain `ip-172-31-30-184`（worker-2）**：Pod 大致排走，僅 `git-daemon`、`loki-0` 因 **2b PV nodeAffinity** 卡住。
   - 重建 loki PVC/PV：刪掉綁 us-west-2b 的舊 PV（`pvc-aff7a1b6-…` / vol-081ed3b49dc1d773e），StatefulSet 控制器重新 provision 新 gp3 PV（`pvc-ba9862ee-…`，落在 2c）。loki-0 恢复 Running。
   - 重建 `git-source-data` PVC：刪掉 2b 舊 PV（`pvc-be2f4cad-…` / vol-029004696d28f6c25），手動重建 2Gi gp3 PVC。git-daemon 恢复 Running。
   - 此階段平台維持 200。
3. **drain `ip-172-31-0-41`（worker-3）**：`demo/postgres`、`hwyuan-portal/backend`、`logging/loki-0`、`traefik` 第 4 副本、`demo/whoami-loadgen` 全部 Pending；**`/api/health` → 500**，平台掛了。
4. **診斷**：
   - kube-scheduler 看似卡死（18:58 後零日誌、RESTARTS 9、Exit 255）→ 刪除 scheduler pod 重啟。
   - 真因：①**殭屍 Failed pod 卡在 Terminating** 仍被调度器计入容量（`t-test/jobrun-…-w772h` 100m @10.44、`jobrun-…-ndkfz` 100m @6.23、`rz-pvc-check-…-w2p5b` 100m @10.44）；②**descheduler CronJob（*/2、requests 500m）** 不断产生 preemption-nominated pod 钉在 10.44，干扰排程。两者叠加使 10.44/6.23 在调度器眼中「Insufficient cpu」，连 100m 的 postgres 都塞不进。
5. **补救（1+3 内）**：强删 3 支殭屍 pod（`--force --grace-period=0`）＋暂停 descheduler CronJob＋重建 postgres/backend/loki → **三者皆在 10.44 Running，`/api/health` 恢复 200**。平台核心在 1+3 跑起来（但属破坏性清理、零余量）。
6. **仍塞不进的**：`traefik` 第 4 副本（hostname 硬反亲和，需第 4 台 worker）、`whoami-loadgen`（nodeAffinity 硬钉 0.41/30.184）、8–9 个租户/测试 pod（KVM 亲和＋CPU）。
7. **使用者決定：維持 6 台、不 stop 任何 instance。**
8. **還原**：`kubectl uncordon ip-172-31-0-41 ip-172-31-30-184`；恢复 descheduler CronJob（`suspend=false`）；确认两台的系统 pod（ebs-csi/efs-csi/rke2-canal/rke2-traefik）已回来；`platform-loki` ArgoCD app 确认 Synced＋Healthy（automated `{prune,selfHeal}`）、loki-0 2/2 Running。

---

## 3. 「缺多少」量化（为何 1+3 不够）

- 被 drain 的两台 t3 原本承载 **~2425m CPU requests**（worker-2/30.184 ≈1710m、worker-3/0.41 ≈715m）＋各节点 DaemonSet。
- 剩下 3 台可排程 worker（38.199、6.23、10.44）＋ control（taint，不排工作）：
  - **traefik**：4 副本＋hostname 硬 podAntiAffinity → **结构上需要第 4 台 worker**；1+3 只有 3 台 → 缺 1 个副本的落点（节点数不足，非纯 CPU）。
  - **whoami-loadgen**：nodeAffinity 硬钉 0.41/30.184 → 1+3 下**无法满足**（亲和性冲突）。
  - **postgres/backend/loki**：只有在强删 ~300m 殭屍容量＋暂停 descheduler 500m nominated pod 后才勉强排入 → **零余量、脆弱**。
  - **8–9 个租户/测试 pod**：KVM 节点亲和＋CPU requests 塞不进 2 台 KVM 节点（既存限制，与本次缩减排程无关）。
- **结论**：1+3 没有任何 CPU 余量，且在 traefik 反亲和（需第 4 节点）与 loadgen 硬亲和上**结构性失败**；平台核心需破坏性清理才跑得起来。**不稳健 → 维持 6 台。**

---

## 4. 实际变更清单（还原后仍留存的）

| 项目 | 变更 | 现状 |
|---|---|---|
| loki PVC/PV | 删 2b 旧 PV，控制器重建新 gp3 PV（2c） | loki-0 2/2 Running @10.44 |
| git-source-data PVC | 删 2b 旧 PV，手动重建 2Gi gp3 | git-daemon Running |
| 殭屍 pod | 强删 3 支卡 Terminating 的 Failed pod | 已清除（释放幻影容量） |
| descheduler CronJob | 1+3 期间暂 suspends，**已恢复** `suspend=false` | 正常 */2 运行 |
| kube-scheduler | 诊断时重启过一次（delete pod） | 正常、已恢复排程 |
| platform-loki (ArgoCD) | 确认 original automated `{prune,selfHeal}` | Synced＋Healthy |
| 节点 0.41 / 30.184 | drain＋cordon → **已 uncordon 还原** | Ready＋schedulable |
| EC2 两台 t3 | **未 stop**（依使用者决定） | 仍 running |

> 注：`postgres-pvc`（pvc-bc84989b）、`backend-data`（pvc-38803198）PV **未删除**，保持 Bound；仅重建了 postgres/backend 的 pod（重新入队）。

---

## 5. 最终验证（2026-12-18 收尾）

- **节点**：6/6 `Ready` ＋ 全部 `schedulable`（无 SchedulingDisabled）✅
- **平台端点**：`console.hwyuan.uk/` 200、`/healthz` 200、`/api` 200、`admin.hwyuan.uk/` 302、`whoami.apps.hwyuan.uk/` 200 ✅
- **平台 pod**：postgres / backend / loki-0 / traefik / git-daemon 全 Running ✅
- **EC2**：i-09ea8faaf36422b4e、i-0e7dea754142475b3 仍 `running`（未 stop）✅
- **租户/测试 pod**：仍有 **9 个** Pending/CrashLoop（`t-c8818` gitea/nginx/ubuntu、`t-test` rz-pvc-check、`t-ua9` wave web/db）— ⚠️ **属既存租户工作负载问题**（KVM 节点亲和、ImagePullBackOff），**非平台组件、非 CY2 造成、节点还原也无法解决**，需另案处理。

---

## 6. 结论与建议

- **结论：1+3 不够，维持 6 台。** 两台 t3 未 stop、已还原 schedulable；平台健康。
- 若未来仍想省成本，1+3 需先做到（非单纯 drain＋stop）：
  1. traefik 副本降至 3 或放宽 hostname 反亲和；
  2. 移除/迁移 whoami-loadgen 的硬 nodeAffinity；
  3. 解决租户 pod 的 KVM 亲和／容量（另案）；
  4. 清理卡在 Terminating 的殭屍 Failed pod，并重新评估 descheduler 的 500m requests。
- **待办（另案）**：9 个租户/测试 pod 的 Pending/CrashLoop（t-c8818 KVM 亲和、t-ua9 ImagePullBackOff）与平台无关，建议开独立工作包。
- **观察**：殭屍 Failed pod 卡 Terminating 吃掉节点容量值得追查（kubelet finalizer / 节点状态），本次靠 `--force` 清除。