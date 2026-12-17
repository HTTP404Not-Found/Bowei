# VELERO-TEST — 任務 2.1 Velero 實測記錄（2026-12-16）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 操作機：hwyuan workspace（Linux）｜KUBECONFIG=`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`｜AWS_PROFILE=`hwyuan`（voclabs 臨時憑証，us-west-2）
> 本檔不含任何金鑰值。摘要與 drift 建議見 `docs/WORKPKG-BS.md`。

## 1. 環境與安裝

```
$ kubectl get nodes
ip-172-31-0-41    Ready  <none>          v1.37.3+rke2r1
ip-172-31-30-184  Ready  <none>          v1.37.3+rke2r1
ip-172-31-38-199  Ready  <none>          v1.37.3+rke2r1
ip-172-31-8-178   Ready  control-plane   v1.37.3+rke2r1
```

```
$ kubectl apply -k hwyuan-gitops/platform/velero/
namespace/velero created
customresourcedefinition...（13 個 CRD created：backups、restores、schedules、backupstoragelocations...）
# 更正註（WORKPKG-GT，2026-12-16）：原文記「14 個 CRD」，經 WORKPKG-FZ（BL-041）核對
# 實測為 13 個 `*.velero.io` CRD（含 VSL CRD），「14」為文件筆數誤差；詳見 docs/WORKPKG-FZ.md。
serviceaccount/velero created
role/rolebinding/clusterrolebinding velero-server created
configmap/velero-repo-maintenance created
service/velero created
deployment.apps/velero created
daemonset.apps/node-agent created
# 第一次：BSL/VSL/Schedule 三個 CR 報 "no matches for kind"（CRD 剛註冊未完成）
$ kubectl apply -k ...   # 重跑
backupstoragelocation.velero.io/default created
schedule.velero.io/daily-backup created
volumesnapshotlocation.velero.io/default created
```

## 2. Credentials（IRSA 不可用 → secret）

Lab 環境不可建 IAM role（IRSA placeholder 無法填），改用 `cloud-credentials` secret：

```
$ kubectl -n velero create secret generic cloud-credentials \
    --from-literal=cloud=aws --from-literal=credentials=<AWS 格式，值來自 ~/.aws/credentials profile hwyuan，未寫入檔案>
secret/cloud-credentials created
$ kubectl -n velero get secret cloud-credentials -o json   # 僅驗證結構
keys: cloud (len 3), credentials (len >0)   # 值不印出
```

## 3. BSL 問題與修正（重要踩坑）

```
$ kubectl -n velero get bsl default
PHASE: Unavailable
message: BackupStorageLocation "default" is unavailable:
         Backup store contains invalid top-level directories: [etcd]
```

原因：values.yaml 指定的 `hwyuan-lab-artifacts-175827184138` 桶頂层已有 `etcd/`（etcd 快照測試産物，179MB）與 `ip-172-31-8-178/` 目錄；Velero 要求備份桶頂层只能有其自身的 `backups/`、`restores/`。規則禁止刪除／搬移他人檔案 → 新建专用桶：

```
$ aws s3api create-bucket --bucket hwyuan-velero-175827184138 \
    --create-bucket-configuration LocationConstraint=us-west-2
{ "Location": "http://hwyuan-velero-175827184138.s3.amazonaws.com/", "BucketArn": "arn:aws:s3:::hwyuan-velero-175827184138" }

$ kubectl -n velero patch bsl default --type=merge \
    -p '{"spec":{"objectStorage":{"bucket":"hwyuan-velero-175827184138"}}}'
# 踩坑：只 patch spec.config.bucket 無效（Warning: unknown field "spec.bucket"；
#       且 spec.objectStorage 會覆写 spec.config）→ 必須改 spec.objectStorage.bucket
$ kubectl -n velero get bsl default
PHASE: Available
$ kubectl -n velero get vsl default
PHASE: Available（空 message）
```

## 4. Backup 實測

### 4.1 demo ns（67 items）

```
$ kubectl apply -f -   # Backup CR: bs-demo-backup, includedNamespaces: [demo],
                       # snapshotVolumes: false, defaultVolumesToFsBackup: false, ttl: 24h
backup.velero.io/bs-demo-backup created

$ kubectl -n velero get backup bs-demo-backup -o jsonpath='{.status}'
{"completionTimestamp":"2026-12-16T06:41:14Z","expiration":"2026-12-17T06:41:12Z",
 "formatVersion":"1.1.0","phase":"Completed",
 "progress":{"itemsBackedUp":67,"totalItems":67},
 "startTimestamp":"2026-12-16T06:41:12Z","version":1}
```

S3 産物驗證：

```
$ aws s3 ls s3://hwyuan-velero-175827184138/ --recursive
backups/bs-demo-backup/bs-demo-backup.tar.gz            (26399 B)
backups/bs-demo-backup/velero-backup.json               (4094 B)
backups/bs-demo-backup/bs-demo-backup-{logs,results,resource-list,itemoperations,podvolumebackups,volumeinfo,volumesnapshots}.gz ...
backups/bs-src-backup/...（見 4.2）
restores/...
```

### 4.2 小 ns 干净測試（bs-restore-src，4 items）

```
$ kubectl -n velero get backup bs-src-backup -o jsonpath='{.status.phase} ...'
Completed 4/4
```

## 5. Restore 實測

### 5.1 demo → bs-restore-demo（namespace 映射）

```
$ velero restore create bs-restore-demo --from-backup bs-demo-backup \
    --namespace-mappings demo:bs-restore-demo --wait
Restore completed with status: PartiallyFailed.

$ velero restore describe bs-restore-demo
Total items to be restored: 50 / Items restored: 50
Errors:
  bs-restore-demo: error restoring services/bs-restore-demo/nginx:
    spec.ports[0].nodePort: Invalid value: 30080: provided port is already allocated
  bs-restore-demo: error restoring services/bs-restore-demo/whoami:
    spec.ports[0].nodePort: Invalid value: 30081: provided port is already allocated
Warnings:
  CRD policyreports.wgpolicyk8s.io already exists（版本差異警告）
  ConfigMap kube-root-ca.crt already exists（版本差異警告）
```

→ nodePort 冲突為預期行爲（原 demo ns 的 Service 仍占 30080/30081）。工作负载全部還原且 Running：

```
$ kubectl -n bs-restore-demo get deploy,pods
deployment.apps/nginx          3/3   3   3   44s
deployment.apps/whoami         2/2   2   2   44s
deployment.apps/whoami-loadgen 1/1   1   1   44s
pods: nginx×3 Running、whoami×2 Running、whoami-loadgen×1 Running
```

### 5.2 删除 ns 後完整重建（干净验収 → Completed）

```
$ kubectl delete ns bs-restore-src --wait=false && kubectl wait --for=delete ns/bs-restore-src
namespace/bs-restore-src condition met
$ kubectl get ns bs-restore-src
Error from server (NotFound): namespaces "bs-restore-src" not found

$ velero restore create bs-restore-src-clean --from-backup bs-src-backup --wait
Restore completed with status: Completed.

$ kubectl get ns bs-restore-src
bs-restore-src
$ kubectl -n bs-restore-src get cm bs-marker -o jsonpath='{.data.note}'
velero restore test 2.1        # ← 還原数据驗收正確
```

## 6. 最终叢集狀態

```
$ kubectl -n velero get pods
node-agent-56lmp   1/1  Running   0   8m47s   (ip-172-31-0-41)
node-agent-cz8l6   1/1  Running   0   8m47s   (ip-172-31-30-184)
node-agent-lpqh4   1/1  Running   0   8m47s   (ip-172-31-8-178)
node-agent-vch8w   1/1  Running   0   8m47s   (ip-172-31-38-199)
velero-85bdbdc6f6-xhsrg  1/1  Running  0  6m31s

$ kubectl -n velero get backups,restores,schedules
backup bs-demo-backup / bs-src-backup（皆 Completed，ttl 24h 自動清理）
restore bs-restore-demo（PartiallyFailed，僅 nodePort）/ bs-restore-src-clean（Completed）
schedule daily-backup  Enabled  "0 3 * * *"  LASTBACKUP:（尚未到時）
```

## 7. 遗留事项

1. voclabs 臨時憑証逾期後需重建 `cloud-credentials` secret（程序見 WORKPKG-BS.md §二.3）；正式環境改 IRSA。
2. `values.yaml` bucket 需從 `hwyuan-lab-artifacts-175827184138` 改 `hwyuan-velero-175827184138`（本包未改檔，見 WORKPKG-BS.md §三 drift 表）。
3. Schedule 的 FSB 路径（defaultVolumesToFsBackup）未實測；手工備份关闭了 volume 備份。
4. 測試残留：ns `bs-restore-demo`（還原自 demo）與 `bs-restore-src`（還原自 bs-src-backup）保留未刪（不 teardown 規則）；backup ttl 24h 後自動清理。
5. velero CLI v1.18.2 已裝於操作機 `/usr/local/bin/velero`。
