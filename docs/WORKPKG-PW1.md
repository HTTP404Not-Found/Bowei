# WORKPKG-PW1：清用戶冇再用的 pod（孤兒／Terminating／Failed／Completed 舊 job）

日期：2026-12-18　狀態：**完成**（7 项删除成功；验证通过：四类候选归零）

## 背景

使用者：「記得用戶沒有再用的 pod 把它清掉吧」。
後台 PN1 cleanup（`POST /v1/admin/cleanup`）已寫但**未部署**（lab backend SA 無 delete 權）→ 本次用 kubectl（有 delete 權）直接執行 PN1 同一堆規則。

## 規則（與 PN1 `pod_cleanup.py` 一致，四條、不擴大）

| # | reason | 規則 | 删除動作 |
|---|--------|------|----------|
| 1 | `failed_pod`／`succeeded_pod` | phase Failed／Succeeded 且 age > 1h；排除系統 ns 白名單 | `kubectl delete pod` |
| 2 | `orphan_pod` | ownerReferences 指向唔存在嘅 owner | `kubectl delete pod` |
| 3 | `stuck_terminating` | deletionTimestamp > 10min | `kubectl delete pod --force --grace-period=0` |
| 4 | `failed_job` | Job failed 且 age > 1h | `kubectl delete job` |

系統 ns 白名單（唔碰）：kube-system／kube-public／kube-node-lease／kyverno／monitoring／logging／argocd／cert-manager／external-secrets／external-dns／descheduler／build-system／nvidia-device-plugin／system-upgrade／traefik。

## 掃描結果（2026-12-17 21:58 UTC 唯讀快照）

### 候選（確認係垃圾 → 删）

| # | ns | 名稱 | 類型 | 狀態 | .age | 判断 |
|---|----|------|------|------|-----|------|
| 1 | hwyuan-portal | ecr-secret-refresh-29958840-5pc9w | Pod | Succeeded | 4h | CronJob 已完成-run 嘅殘留 pod → 删 |
| 2 | velero | velero-cred-refresh-29958720-gdlrw | Pod | Succeeded | 6h | 舊 cred-refresh run pod → 删 |
| 3 | velero | velero-cred-refresh-29958840-l2txw | Pod | Succeeded | 4h | 舊 cred-refresh run pod → 删 |
| 4 | velero | velero-cred-refresh-29958960-ph8qn | Pod | Succeeded | 2h | 舊 cred-refresh run pod → 删 |
| 5 | hwyuan-portal | ecr-secret-refresh-29957400 | Job | Failed(fail=3) | 28h | PN1 dry-run 点名嘅失败 job；已被 29958840 成功 run 取代 → 删 job |
| 6 | hwyuan-portal | retention-purge-29957970 | Job | Failed(fail=1) | 18.5h | 失败 run（CronJob 仍会 schedule 新 run）→ 删 job |
| 7 | velero | fy-cred-refresh-test | Job | Failed(fail=3) | 38h | 失败 test run；已被 3 个成功 run 取代 → 删 job |

三个失败 job 嘅 pod 已唔存在（backoff 后清走），删 job 系纯对象清理。

### 与 PN1 dry-run（10 个候选）嘅差异

- dry-run 嘅 **2 个租户 ns 孤儿 nginx pod＋1 个 site-demo 孤儿**：而家 scan 到 **0 孤儿** —— 佢哋嘅 owner ReplicaSet 已重新存在（租户 nginx RS 系 9 分钟前新起），即孤儿问题已自行解决／被修复，本次无需处理。
- dry-run 嘅 velero 4 个 succeeded pod：而家见 3 个 >1h（第 4 个 kopia-maintain pod 得 45 分钟，未到 1h 规则 → 留）。

### 跳过（唔系垃圾／规则外）

| ns | 名称 | 原因 |
|----|------|------|
| t-c8818350d02170d02680 | c8818350d02170d02680--gitea-559f7fcd79-8g26d | Pending，owner RS 存在＝用户 active 部署 → 只系容量问题，唔删 |
| t-c8818350d02170d02680 | c8818350d02170d02680--nginx-89857c75-zc8cd | 同上 |
| t-c8818350d02170d02680 | c8818350d02170d02680--ubuntu-54db64797-bn9v5 | 同上 |
| t-c8818350d02170d02680 | c8818350d02170d02680--ubuntu3-5cf5889dcb-44z29 | 同上 |
| t-c8818350d02170d02680 | c8818350d02170d02680--ubuntu5-cc58b7b9-bzclf | 同上 |
| velero | gz-fsb-test-default-kopia-maintain-job-…-shjwf | Succeeded 但得 45min（<1h）→ 留 |
| site-demo | hwyuan-status-check-29959070-qn7s4／-29959075-xd2n4 | Succeeded <1h → 留 |
| kube-system | etcd／apiserver／kube-proxy 等 mirror pods | 系统组件，白名单 |
| velero | node-agent DaemonSet×6、velero 主 pod | 运行中系统组件 |

### 验证目标

1. `kubectl get pods -A` → Failed／Succeeded >1h、孤儿、Terminating >10min 全部归零。
2. node requests 前后对比（记录变化）。

## 删除记录（2026-12-17 22:0x UTC 执行）

全部 7 项删除成功（kubectl 身份有 delete pods／jobs 权）：

```
pod "ecr-secret-refresh-29958840-5pc9w" deleted from hwyuan-portal namespace
pod "velero-cred-refresh-29958720-gdlrw" deleted from velero namespace
pod "velero-cred-refresh-29958840-l2txw" deleted from velero namespace
pod "velero-cred-refresh-29958960-ph8qn" deleted from velero namespace
job.batch "ecr-secret-refresh-29957400" deleted from hwyuan-portal namespace
job.batch "retention-purge-29957970" deleted from hwyuan-portal namespace
job.batch "fy-cred-refresh-test" deleted from velero namespace
```

无 Terminating >10min pod → 无需 `--force --grace-period=0`。

## 验证结果（删除后 re-scan）

1. **殭屍归零** ✅：重跑同一分类脚本 → `failed_succeeded: 0`／`orphan: 0`／`terminating: 0`／`failed_job: 0`。
2. **Readback** ✅：抽查 3 个已删对象 → 全部 `NotFound`。
3. **Node requests 变化**：**0**（前后对比，6 个 node 全部 Δ=0）。原因：被删嘅系 CronJob utility pod（cred-refresh／status-check 类），本身无声明 `resources.requests`；而 Succeeded／Failed pod 本来已唔占 schedulable capacity。→ 系清理咗 API 对象同 etcd 纪录，但**释放唔到容量**。
4. **租户 Pending pod 保留** ✅：5 个（gitea／nginx／ubuntu／ubuntu3／ubuntu5）owner RS 全部存在＝用户 active 部署，未删。**佢哋嘅容量问题依旧**（node active requests 无变）→ 需要另外处理容量（加 node／调 requests／quota），唔系 PW1 范围。

## 备注

- PN1 dry-run 嘅 3 个孤儿 pod（租户 nginx×2＋site-demo×1）喺本次扫描时 owner RS 已重新存在 → 孤儿已自愈，无需处理。
- 失败 job 删除后，对应 CronJob（ecr-secret-refresh／retention-purge／velero-cred-refresh）仍会 schedule 新 run；若再失败会重新出现候选。
- 后续：PN1 cleanup 部署＋backend SA 加 delete 权后，呢堆规则可以自动化（每 30min），唔使人肉 kubectl。
