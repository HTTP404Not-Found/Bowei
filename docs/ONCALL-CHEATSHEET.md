# ONCALL-CHEATSHEET — 值班常用指令速查

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 〔WORKPKG-HT 註記（2026-12-16）〕本檔「4 節點／4 台／四節點」等敘述為 2026-12-16 第 5 台加入前的舊快照文字，依「只插入、不刪舊字」原則保留原文。叢集現況實為 **5 節點**：第 5 台 `hwyuan-worker-kvm`（`i-0eacd984ee9376403`、`m8i.large`、Nested Virtualization enabled、`172.31.6.23`／`184.35.219.188`、us-west-2c、RKE2 worker、Ready、供 Kata/KVM 驗證）。⚠️ 此節點為手動 launch、不在 terraform 管理內，**Lab 重設後可能消失**；是否長期保留待 owner 確認。權威值見 `docs/WORKPKG-GG.md` §2.1，詳情見 `docs/WORKPKG-GV.md`、`docs/WORKPKG-HT.md`。

> 來源：`lab/*.md`、`docs/runbooks/*.md`、`docs/demo-guide.md`、`docs/known-issues.md`。
> 所有指令皆以既有文件實測過者為準；本檔不含任何金鑰／token。

## 0. 環境前置（每次值班先設定）

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml   # 含 client token，chmod 600，勿外流
export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2 AWS_PAGER=""
# 一鍵唯讀健康檢查（4 節點 × 4 NodePort + kubectl）：
bash /home/ubuntu/hwyuan/lab/smoke.sh
```

- 集群：RKE2 `v1.37.3+rke2r1`，4 節點（1 control-plane + 3 worker），帳號 `175827184138`、區域 `us-west-2`。
- NodePort 對照：30080=demo/nginx、30081=demo/whoami、30082=site-demo/hwyuan-site、30090=hwyuan-portal/frontend。

## 1. 集群健康檢查

```bash
# 節點狀態（應看到 4 台 Ready）＋內部 IP／版本
kubectl get nodes -o wide

# 資源用量（metrics-server 已運行）
kubectl top nodes
kubectl top pods -A

# 各 namespace 工作負載
kubectl get pods -n demo -o wide
kubectl get pods -n site-demo -o wide
kubectl get pods -n hwyuan-portal -o wide

# 全集群 pod 狀態總覽（看有無 CrashLoop / Evicted）
kubectl get pods -A
kubectl -n kube-system get pods | grep -v Running

# Service / NodePort 清單
kubectl get svc -A | grep NodePort

# 事件（DiskPressure / eviction 線索）
kubectl get events -n site-demo --sort-by=.lastTimestamp | tail

# NodePort 連通實測（從本機打 4 個 public IP）
for ip in 44.247.27.229 184.35.35.55 44.243.34.0 34.221.146.47; do curl -sS -o /dev/null -m 15 -w "$ip -> %{http_code}\n" http://$ip:30082/; done
curl -sS -o /dev/null -w "%{http_code}\n" http://44.247.27.229:30080/

# backend 是 ClusterIP，用 port-forward 測 /health
kubectl -n hwyuan-portal port-forward svc/<backend-service> 8080:80 &
curl -sS http://127.0.0.1:8080/health   # 應回 {"status":"ok","version":"0.1.0"}
```

## 2. 常見故障處置

### 2.1 DiskPressure（本集群最常見：根碟僅 ~7.2GB）

```bash
# 檢查各節點 DiskPressure 狀態（True 會導致 kubelet 拒絕／驅逐 pod）
kubectl get nodes -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.status.conditions[?(@.type=="DiskPressure")].status}{"\n"}{end}'

# 看節點 taint 與磁碟佔用來源
kubectl describe node <節點名> | grep -A5 Taints
kubectl get pods -A --field-selector spec.nodeName=<節點名> -o wide

# 處置（依 CHART-TEST.md 事故教訓）：
# 1) 清掉各 ns 的 Failed/Succeeded（Evicted/Completed）pod 物件釋放日誌
kubectl delete pod -A --field-selector=status.phase=Failed   # 若 webhook 故障見 §2.2
# 2) 縮小會持續寫碟的工作負載（例：停掉壓測／無限迴圈 workload）
kubectl -n site-demo scale deploy hwyuan-site --replicas=0
# 3) 根碟擴容 ≥ 額外 2–3GB，或清理節點影像／apt cache（known-issues #2）
# 4) 恢復後把 replicas 改回：kubectl -n site-demo scale deploy hwyuan-site --replicas=2
```

### 2.2 Kyverno webhook 502 / InternalError（known-issues #1）

症狀：所有 create/patch/delete 回 InternalError；`mutate.kyverno.svc-fail` / `validate.kyverno.svc-fail` webhook 無 endpoints（fail 模式）。

```bash
# 確認 Kyverno controller pod 狀態
kubectl -n kyverno get pods
kubectl get mutatingwebhookconfigurations,validatingwebhookconfigurations | grep kyverno

# 處置：修復 Kyverno controller pod，或移除故障 webhook configuration 後再清理殘骸
# 寫入類操作（部署、清理、scale）前先確認 Kyverno pod 健康
```

### 2.3 Pod 被 Evicted（DiskPressure 驅逐殘骸）

```bash
# 統計 Evicted 殘骸分佈
kubectl get pods -A | grep -c Evicted
kubectl get pods -n img-compat | head

# 殘骸屬 disk-pressure 事件遺留，不影響展示；清理方式（需先解 §2.2）：
kubectl delete ns img-compat   # 一次清除 653+ 個殘骸
```

### 2.4 NodePort 掛掉（curl 回 000）

```bash
# 1) 先確認 rke2-traefik（NodePort 入口元件）是否存活——CLUSTER-STATUS.md 事故：全數 Evicted
kubectl -n kube-system get pods | grep traefik

# 2) traefik 掛掉通常是 DiskPressure 所致 → 先解 §2.1，讓 kubelet 不再驅逐
# 3) 確認 Service 存在且 endpoint 非空
kubectl get svc -A | grep NodePort
kubectl get endpoints -n demo nginx
# 4) 確認安全組有開 NodePort（30080–30090）
aws ec2 describe-security-groups --group-ids sg-0a0ded879f15b2787 --query 'SecurityGroups[].IpPermissions[].FromPort'
# 5) 修好後重跑 smoke.sh 驗證 4×4 全 OK
bash /home/ubuntu/hwyuan/lab/smoke.sh
```

### 2.5 節點 NotReady

```bash
kubectl get nodes   # 找未 Ready 或帶 startup taint 的節點
# 實例 running 但節點 NotReady → 經 SSM 登入檢查 rke2 agent 服務（見 §4）
# 控制節點故障 → 依 docs/runbooks/control-node-replacement.md 置換
```

## 3. 日誌

```bash
# pod 日誌（含前一次 crash 的容器）
kubectl logs <pod> -n <namespace>
kubectl logs job/<import-job> -n <namespace> --tail=100
kubectl logs <pod> -n <namespace> --previous

# 集群層日誌：經 SSM 上看節點（kubectl 與緊急維護只經 SSM）
aws ssm start-session --target <instance-id>
# session 內（control-plane）：
journalctl -u rke2-server -f
```

## 4. SSM 指令

```bash
# 列出受管實例
aws ssm describe-instance-information --query 'InstanceInformationList[].{Id:InstanceId,Ping:PingStatus}'

# 開啟 interactive shell（Linux 節點；Windows 節點需 SSM Agent）
aws ssm start-session --target <instance-id>

# 遠端執行單指令（範例：看磁碟）
aws ssm send-command --instance-ids <instance-id> \
  --document-name "AWS-RunShellProtocol" \
  --parameters 'commands=["df -h"]' --query 'Command.CommandId'
```

## 5. AWS CLI 常用

```bash
# --- EC2 ---
# 列出本專案實例（tag project=hwyuan）
aws ec2 describe-instances --filters "Name=tag:project,Values=hwyuan" "Name=instance-state-name,Values=running,stopped,pending" \
  --query 'Reservations[].Instances[].{Id:InstanceId,State:State.Name,Priv:PrivateIpAddress,Pub:PublicIpAddress}'
# 節點 ↔ instance-id 對照
kubectl get nodes -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.spec.providerID}{"\n"}{end}'
# 查磁碟掛載 / 終止實例（teardown 用）
aws ec2 describe-volumes --filters Name=attachment.instance-id,Values=<instance-id>
aws ec2 terminate-instances --instance-ids <instance-id>

# --- SSM ---（見 §4）

# --- ECR ---
# 登入（push image 用）
aws ecr get-login-password --region us-west-2 | docker login --username AWS --password-stdin 175827184138.dkr.ecr.us-west-2.amazonaws.com
# 列 repo / 查 image digest
aws ecr describe-repositories --repository-names hwyuan-portal-backend hwyuan-portal-frontend
aws ecr describe-images --repository-name hwyuan-portal-backend
# 刪除映像（清空間）
aws ecr batch-delete-image --repository-name <repo> --image-ids imageDigest=<digest>

# --- RDS ---（hwyuan-portal-db，postgres 18.3，db.t3.micro）
aws rds describe-db-instances --db-instance-identifier hwyuan-portal-db \
  --query 'DBInstances[].{Status:DBInstanceStatus,Endpoint:Endpoint.Address}'
aws rds describe-db-engine-versions --engine postgres
# 密碼在 Secrets Manager（本檔刻意不含）：
aws secretsmanager get-secret-value --secret-id rds!db-...

# --- 其他共享資源（S3 / SNS / Cognito）---
aws s3 ls | grep hwyuan
aws s3 ls s3://hwyuan-rke2-etcd-snapshots/ --recursive | sort   # etcd 快照
aws sns publish --topic-arn arn:aws:sns:us-west-2:175827184138:hwyuan-platform-alerts --message "..."
aws cognito-idp list-user-pools --max-results 20   # pool: hwyuan-tenants (us-west-2_XAPWZNwj1)
```

## 6. Teardown（銷毀資源，勿自動執行）

```bash
export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2 AWS_PAGER=""

# 1) RKE2 集群：terminate 4 台 EC2 + 刪 SG hwyuan-lab-sg
bash /home/ubuntu/hwyuan/lab/teardown.sh

# 2) 共享資源：S3 bucket / ECR×2 / SNS / Cognito（執行前確認真的要刪）
bash /home/ubuntu/hwyuan/lab/teardown-shared.sh

# 3) RDS：hwyuan-portal-db 不在上述腳本內，需使用者決定是否刪除
# 4) 手動單項：
aws ec2 terminate-instances --instance-ids <instance-id>
aws s3 rb s3://hwyuan-lab-artifacts-175827184138 --force
```

## 7. 相關 Runbook 索引

| 情境 | 文件 |
|---|---|
| 控制節點置換 | `docs/runbooks/control-node-replacement.md` |
| etcd 還原 | `docs/runbooks/etcd-restore.md` |
| RKE2 升級 | `docs/runbooks/rke2-upgrade.md` |
| Windows 節點故障 | `docs/runbooks/windows-node-failure.md` |
| 映像匯入失敗 | `docs/runbooks/image-import-failure.md` |
| 租戶停權／ Abuse 處理 | `docs/runbooks/tenant-suspension.md`、`docs/runbooks/abuse-handling.md` |
| 已知問題總表 | `docs/known-issues.md` |
| 展示流程 | `docs/demo-guide.md` |