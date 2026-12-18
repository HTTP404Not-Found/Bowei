# WORKPKG-QU1 probe（唯讀，2026-12-18 ~09:3x UTC+8 觀測）

## DB（後端 pod backend-675689cf9b-8q87h，/data/app.db，sqlite 经 python3；pod 內無 sqlite3 指令）
- stacks 最新5列：`65b526…` my-stack pending(09:30:50)／`7b7177…` my-stack error(05:53:44)／cb7c9d… pc1-webcache deleted／b53355… my-stack error／879cab… my-stack deleted
- deployment `65b526…`：status=deploying, phase=waiting-health, error=空, created 09:30:42, updated 09:30:50, finished=None；services: web(nginx)/cache(redis)/db(mariadb) 全 applied
- deployment `7b7177…`：status=failed, phase=空, error=「部署健康等待逾時（240s）：health 未達 Healthy」, created 05:47:18, finished 05:53:44；services: redis/app 全 applied

## 事件（ns t-c8818350d02170d02680）
- my-stack-cache pod FailedScheduling（x2）全文：「0/6 nodes are available: 1 node(s) had untolerated taint(s), 2 node(s) didn't match Pod's node affinity/selector, 3 Insufficient cpu. preemption: 0/6 nodes are available: 3 No preemption victims found…, 3 Preemption is not helpful…」
- my-stack-db-0 FailedScheduling：「0/6 nodes are available: pod has unbound immediate PersistentVolumeClaims. not found」
- my-stack-web：已 Scheduled 到 ip-172-31-5-33（另有大量 PolicyViolation「shared-pool-mutate-cel fail: mutation is not applied」「租戶 Pod 不得設定 nodeName」）

## PVC / StorageClass
- PVC `db-data-c8818350d02170d02680--my-stack-db-0`：status Pending, spec.storageClassName=`ebs-gp3`；Events：ProvisioningFailed（x9 over 116s）「storageclass.storage.k8s.io "ebs-gp3" not found」
- `kubectl get sc ebs-gp3` → NotFound；實有 SC：`efs-cb-sc`(efs.csi.aws.com, Immediate)、`gp3 (default)`(ebs.csi.aws.com, WaitForFirstConsumer)

## 節點 Allocated（cpu requests% / limits%）
- ip-172-31-0-41: 61%/80%；ip-172-31-10-44: 86%/175%；ip-172-31-38-199: 49%/20%；ip-172-31-5-33: 84%/180%；ip-172-31-6-23: 78%/145%；ip-172-31-8-178(control-plane): 98%/43%
- 全叢集 Pending pod：僅 my-stack-cache-…-np5qs 與 my-stack-db-0（同 ns）

## 程式定位（backend/app/services/stack_deploy.py）
- 240s 逾時常數：`_ready_timeout_s`＝env `STACK_DEPLOY_READY_TIMEOUT_S` 默认 240（L57）
- `wait_for_applications()`（L166）：逾時訊息組於 L198–200（「部署健康等待逾時（{timeout}s）：health 未達 Healthy」）
- `deploy_stack()`（L241）：L269 `deployment.status="deploying"`；L337 `phase="waiting-health"`；L339 呼叫 wait；失敗→`_fail()`（L215）；成功→succeeded/running（L350–355）
- `run_deployment()`（L389）：worker 例外路徑 deploying/pending→failed（L417–427）
- `recover_pending_deployments()`（L440）：啟動時 deploying→pending 重新入列（L454–455）
- routers/stacks.py：create/deploy 寫 pending（L175/180、L240/242）；delete 時非終態 deployment→failed（L499–504）