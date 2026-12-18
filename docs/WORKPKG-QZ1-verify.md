# WORKPKG-QZ1 現狀驗証（唯讀，2026-12-18 17:5x 台北）

## 非 Running/Completed pod（全叢集，Pending 總數 2）
- kube-system / rke2-coredns-rke2-coredns-autoscaler-…-qnjfb：Error 0/1，restart 2（旧 pod；新 qd25w 已 Running 1/1）
- t-c88…02680 / …--git-d97fdc566-9qw6d：Pending，FailedScheduling：1 節點 untolerated taint、2 節點 node affinity 不符、3 節點 Insufficient cpu
- t-c88…02680 / …--my-stack-db-0：Pending；PVC db-data-…-my-stack-db-0 Pending（事件：storageclass "ebs-gp3" not found → 後轉 Insufficient cpu/unbound PVC）

## 目標 ns（t-c8818350d02170d02680）全部 pod
- app-…-w4ks8 1/1 Running 0r 21m；my-stack-app 1/1 Running 0r 4h3m；my-stack-cache 1/1 Running 0r 20m
- my-stack-redis 1/1 Running 1r 4h1m；my-stack-web 1/1 Running 0r 20m；ubuntu3/4/5 1/1 Running 0r
- git、my-stack-db-0：0/1 Pending（0 restart）

## PVC / StorageClass
- PVC：1 筆 Pending（db-data-c8818350d02170d02680--my-stack-db-0，gp3）；無其他
- SC：gp3（default，ebs.csi.aws.com，WaitForFirstConsumer）✓、efs-cb-sc；**無 ebs-gp3**

## 後端 DB（hwyuan-portal/backend /data/app.db，kubectl cp 唯讀取出）
- stacks 最新 5：65b526 my-stack error 12-18 09:34｜7b7177 my-stack error 05:53｜cb7c9d pc1-webcache deleted｜b53355 my-stack error｜879cab my-stack deleted（UTC）
- 最新 stack 65b526 deployment：failed，error「部署健康等待逾時（240s）：health 未達 Healthy」，updated 09:34:55
- apps tenant 9d7f21…：未刪除（deleted_at IS NULL）ERROR 1（git）／RUNNING 2（ubuntu4、app）；含軟刪除共 33 筆：CREATING 4／ERROR 21／RUNNING 8

## 節點（kubectl top / Allocated cpu requests）
- ip-172-31-0-41：usage 30%，req 1270m (63%)｜10-44：5%，req 86%｜38-199：45%，req 49%
- 5-33：5%，req 84%｜6-23：4%，req 75%｜8-178：49%，req 98%（最高）
- memory usage 35–74%。FailedScheduling 理由：Insufficient cpu（3 節點）為主要瓶頸

## coredns-autoscaler
- qnjfb（ip-172-31-10-44）仍 Error 0/1；qd25w Running 1/1（restart 1，3h19m 前）

## 結論
**未全部修復**：git pod 與 my-stack-db-0 仍 Pending（CPU 不足＋PVC/SC 名稱問題），最新 stack 部署 failed，git app ERROR，autoscaler 舊 pod 仍 Error。