# DEPLOY_STATE — hwyuan RKE2 4-node cluster (AWS Learner Lab)

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 〔WORKPKG-HT 註記（2026-12-16）〕本檔「4 節點／4 台／四節點」等敘述為 2026-12-16 第 5 台加入前的舊快照文字，依「只插入、不刪舊字」原則保留原文。叢集現況實為 **5 節點**：第 5 台 `hwyuan-worker-kvm`（`i-0eacd984ee9376403`、`m8i.large`、Nested Virtualization enabled、`172.31.6.23`／`184.35.219.188`、us-west-2c、RKE2 worker、Ready、供 Kata/KVM 驗證）。⚠️ 此節點為手動 launch、不在 terraform 管理內，**Lab 重設後可能消失**；是否長期保留待 owner 確認。權威值見 `docs/WORKPKG-GG.md` §2.1，詳情見 `docs/WORKPKG-GV.md`、`docs/WORKPKG-HT.md`。

更新時間：2026-12-16（初始化）

## 資源 ID
| 項目 | 值 |
|---|---|
| Account / Region | 175827184138 / us-west-2 |
| VPC | vpc-054b65e2735f9464e（default） |
| Security Group | sg-0a0ded879f15b2787（hwyuan-lab-sg） |
| IAM Instance Profile | LabInstanceProfile |
| AMI | ami-07c8d811e6ed3823c（Ubuntu 24.04 amd64） |

## EC2 實例
| Name | InstanceId | AZ | Private IP | Public IP | Role |
|---|---|---|---|---|---|
| hwyuan-control | i-089739bd5c907ece9 | us-west-2c | 172.31.8.178 | 44.247.27.229 | control |
| hwyuan-worker-1 | i-0be8fe69d3ce5fab2 | us-west-2a | 172.31.38.199 | 184.35.35.55 | worker |
| hwyuan-worker-2 | i-09ea8faaf36422b4e | us-west-2b | 172.31.30.184 | 44.243.34.0 | worker |
| hwyuan-worker-3 | i-0e7dea754142475b3 | us-west-2c | 172.31.0.41 | 34.221.146.47 | worker |

## RKE2 設定
- Token：[REDACTED — WORKPKG-OB 依 BL-074 與「严禁明文 token」鐵律移除明碼；權威來源：SSM SecureString `/hwyuan/rke2-token`（WORKPKG-LJ）或節點上 `/etc/rancher/rke2/token`；舊「写在 userdata 內」方式已由 control/worker-userdata.sh 的三來源注入（env → file → SSM）取代]
- Control：rke2-server，tls-san = 44.247.27.229，node-external-ip = 44.247.27.229
- Worker：rke2-agent，server = https://172.31.8.178:9345

## 本機檔案
- kubeconfig：/home/ubuntu/hwyuan/lab/kubeconfig.yaml（待建立）
- SG ingress（BZ4 2026-12-17 收緊後）：same-SG all traffic、0.0.0.0/0 tcp 80/443、VPC 172.31.0.0/16 tcp 6443/9345（僅內部 NLB 健康檢查）、LB SG only tcp 30091/30879/8443；已移除 0.0.0.0/0 tcp 30080/30081/30082/30090 及 140.245.120.154/32 tcp 9345（詳見 docs/WORKPKG-BZ4.md）

## 進度
- [x] SG + rules
- [x] control EC2 launched (running)
- [x] 3 worker EC2 launched
- [x] SSM 4 台上線（全部 Online）
- [x] kubectl get nodes 4 台 Ready ✅（2026-12-16，本機 kubectl 經 control 公網 IP 44.247.27.229:6443 實測）

## 最終驗證（本機 kubectl 實測輸出）
```
NAME               STATUS   ROLES                AGE   VERSION          INTERNAL-IP     EXTERNAL-IP     OS-IMAGE             KERNEL-VERSION           CONTAINER-RUNTIME
ip-172-31-0-41     Ready    <none>               12m   v1.37.3+rke2r1   172.31.0.41     <none>          Ubuntu 24.04.5 LTS   7.0.0-1021-aws (amd64)   containerd://2.3.7-k3s1
ip-172-31-30-184   Ready    <none>               12m   v1.37.3+rke2r1   172.31.30.184   <none>          Ubuntu 24.04.5 LTS   7.0.0-1021-aws (amd64)   containerd://2.3.7-k3s1
ip-172-31-38-199   Ready    <none>               12m   v1.37.3+rke2r1   172.31.38.199   <none>          Ubuntu 24.04.5 LTS   7.0.0-1021-aws (amd64)   containerd://2.3.7-k3s1
ip-172-31-8-178    Ready    control-plane,etcd   13m   v1.37.3+rke2r1   172.31.8.178    44.247.27.229   Ubuntu 24.04.5 LTS   7.0.0-1021-aws (amd64)   containerd://2.3.7-k3s1
```
kube-system：rke2-canal 4 台全 2/2 Running、coredns Running。

## 部署過程修正（两个坑）
1. **IMDS 在 userdata 階段回空** → config.yaml 的 node-external-ip 為空字串，rke2-server 卡在 "invalid node-external-ip: invalid ip format ''"。经 SSM 改写 config.yaml 修复。
2. **node-external-ip 导致 ClusterIP 不通**：kube-proxy 把 10.43.0.1:443 endpoint 指向公網 IP 44.247.27.229:6443，节点自身 hairpin 不通 → canal install-cni init 超时（i/o timeout）、Canal CNI 起不来、全部 node NotReady。**移除 node-external-ip（保留 tls-san）并 restart rke2-server 后**，control 先恢复，worker 的 kube-proxy endpoint 随后刷新，4 台转 Ready。
   - 结论：此环境下 config.yaml 不要设 node-external-ip；tls-san 保留公網 IP 供本機 kubectl 使用。
3. SSM 文件名为 `AWS-RunShellScript`（不是 AWS-RunShellCommand）。

## kubeconfig
- 节点上：/etc/rancher/rke2/rke2.yaml（server 127.0.0.1:6443）
- 本機：/home/ubuntu/hwyuan/lab/kubeconfig.yaml（server 已改为 https://44.247.27.229:6443，chmod 600，含 cluster CA 与 client token——勿外流）
- 使用：`export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml; kubectl get nodes -o wide`
- SG 已开放 6443 给本機 IP 140.245.120.154/32（IP 变动需更新规则）