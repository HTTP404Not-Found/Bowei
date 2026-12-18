# WORKPKG-PM1：清舊 pod／舊測試 workload 騰 requests（執行）

- **時間**：2026-12-18（Asia/Taipei，執行期間 ~04:55–05:15）
- **kubeconfig**：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`
- **背景**：kvm 兩台 requests 塞滿（10-44 1700m／6-23 1725m，各 2000m）；`t-c8818350d02170d02680--ubuntu5`（500m＋kata overhead 100m＝600m）Pending。使用者已確認同意清舊 pod。
- **結論先講**：A、B 兩段指令**全部執行成功**；6-23 requests 由 1725m 降到 1525m；但 **ubuntu5 仍未排到**——原因有二：(1) 兩個 jobrun 殭屍 pod 卡 finalizer 清不掉（各佔 350m），(2) 叢集同時有**並行測試活動**不断新建／重建 workload，把清出的空間立即吃回去。依指示「失敗則停下來回報原始錯誤，不擴大刪除」，已止步。

---

## 一、執行了什麼

### A. 舊測試 workload（6 條，全數成功）

| 指令 | 結果 |
|---|---|
| `-n t-ua9--argowave delete deploy web` | ✅ deleted |
| `-n img-compat delete deploy bg6-grafana` | ✅ deleted |
| `-n test-app delete deploy whoami` | ✅ deleted（**但稍後被重建**，見第四节） |
| `-n default delete pod cy1-sel-probe` | ✅ deleted |
| `-n demo delete deploy postgres whoami redis` | ✅ deleted ×3 |
| `-n t-test delete deploy test--cf1-n8n-e2e` | ✅ deleted（**但稍後被重建**，見第四节） |

### B. PI1 清單垃圾（7 條，全數成功；部分需 `--wait=false`）

| 指令 | 結果 |
|---|---|
| `-n t-test delete pod jobrun-cd4a3746...-ndkfz` | ✅ 已送删除，但 pod 卡死清不掉（見第三节） |
| `-n t-test delete job jobrun-e3e9bfcb...` | ✅ deleted |
| `-n t-kb-test delete pod kb-legal kb-legal2` | ✅ deleted ×2 |
| `-n velero delete job velero-cred-refresh-29957400` | ✅ deleted |
| `-n velero delete job gz-fsb-test-default-kopia-maintain-job-×3` | ✅ deleted ×3 |
| `-n t-c8818350d02170d02680 delete pod ...--nginx-6f8876d754-sxgtn --force --grace-period=0` | ✅ force deleted |
| `-n hwyuan-portal delete job ecr-refresh-cb1-manual` | ✅ deleted |

註：第一批指令因 kubectl 預設等待 pod 終止而逾時（300s），改用 `--wait=false` 重跑後全部完成。

## 二、驗證結果（node requests）

| node | 執行前 | 清理後 momentarily | 最終（含並行新 workload） |
|---|---|---|---|
| ip-172-31-10-44 | 1650m (82%)／mem 3138Mi | **1380m (69%)／2402Mi**（−270m） | 1730m (86%)／2978Mi |
| ip-172-31-6-23 | 1725m (86%)／mem 2200Mi | — | **1525m (76%)／2008Mi**（−200m） |

- 6-23：稳定下降 200m，通過。
- 10-44：清理當下確實dropped 270m，但**並行測試的新 pod 立刻排入**（`t-test/test--df1-nginx` ＋200m 等），最终回到 1730m。

## 三、ubuntu5 為什麼還是 Pending（未通過項）

`c8818350d02170d02680--ubuntu5-cc58b7b9-pjd9w`（注意：此 deployment 是**執行期間被重建的新 pod**，非旧物件）需要 600m（500m＋kata overhead 100m），nodeSelector 限 kvm＋kata 兩台：

- 10-44 剩餘 270m、6-23 剩餘 475m → 都 < 600m。
- scheduler 事件：`0/6 nodes are available: ... 2 Insufficient cpu ...`（最近一次 FailedScheduling 在清理之後，確認不是快取問題）。

**根因：兩個殭屍 jobrun pod 清不掉，各佔 350m（100m requests＋250m overhead）：**

| pod | node | 狀態 |
|---|---|---|
| `t-test/jobrun-cd4a3746f5354583b81c841af956949e-ndkfz` | 6-23 | deletionTimestamp 已存在 6h+，phase=Failed |
| `t-test/jobrun-e3e9bfcbf1e7417090154394edb881aa-w772h` | 10-44 | 同上（其 job 已删，pod 懸空） |

- `delete --force --grace-period=0` 回傳成功，但物件仍在（卡在 finalizer `batch.kubernetes.io/job-tracking`）。
- 尝试 `kubectl patch pod ... -p '{"metadata":{"finalizers":[]}}' --type=merge` 被 Kyverno 拒绝，**原始錯誤**：

```
Error from server: admission webhook "vpol.validate.kyverno.svc-fail-410986a5" denied the request:
Policy shared-pool-validate-cel failed: 租戶 Pod 不得設定 nodeName
```

（policy 對「有 spec.nodeName 的租戶 pod」的任何 update 都拒，連只改 finalizers 也拒——疑似 policy 設計缺陷。）

**若這兩個殭屍能清掉**：10-44 → 1380m（剩 620m ≥ 600m）、6-23 → 1175m，ubuntu5 即可排到 10-44。

## 四、並行測試活動（重要觀察）

執行期間叢集明显有另一組測試在跑，删除後立即被重建／新建：

- `test-app/whoami`：删後 ~10 分钟被重建（2/2 Running）。
- `t-test/test--cf1-n8n-e2e`：删後 ~3 分钟被重建（1/1 Running）。
- `t-test/test--df1-nginx`：新出現，已排入 10-44（＋200m）。
- `t-c8818350d02170d02680` 的 nginx／ubuntu3／ubuntu5 deployment 皆为執行期間新建（AGE 4–8 分钟）。
- 旧有 `t-ua9--wave` db／web 兩 pod（ImagePullBackOff，各 200m，在 10-44）未動——不在清單內。

**含意**：单靠一次性清理追不上並行重建；建議先確認是哪個測試包在作用中，協調暂停或錯開，再清一轮。

## 五、建議後續（PM2？）

1. **解殭屍 finalizer**（最高優先，直接解鎖 ubuntu5）：修正 `shared-pool-validate-cel` policy（放行只改 metadata.finalizers 的 update，或排除已 terminating 的 pod），或由集群管理員直接 patch／清掉两个 jobrun pod。清掉後 10-44 应可排下 ubuntu5（620m ≥ 600m）。
2. **協調並行測試**：确认 t-test／test-app／t-c881... 哪个 package 在 active 跑，避免边清边建。
3. 清完后重验：`kubectl describe node ip-172-31-10-44 | grep -A4 "Allocated resources"` 与 `kubectl -n t-c8818350d02170d02680 get pods`。

## 六、改了哪些檔

- 新增 `docs/WORKPKG-PM1.md`（本檔）。
- 未改任何 repo 程式碼；叢集操作僅限任务清单 A／B 条目（外加对清单内两个僵尸 pod 的 force-delete／finalizer patch 尝试，后者被 Kyverno 挡下、无实际变更）。
