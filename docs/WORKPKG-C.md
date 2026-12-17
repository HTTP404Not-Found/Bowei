# WORKPKG-C：RKE2 叢集正式化＋端到端驗收（工作包 C 交付報告）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 執行日期：2026-12-16（Asia/Taipei）｜依據：`docs/WORK-BREAKDOWN-REMAIN.md` §C（11 項、33h）
> 交付物：本檔＋`docs/RKE2-FINAL-DECISION.md`（0.3 定案）＋`hwyuan-infra/terraform/lab-cluster/`（0.20–0.23/0.27 正式化程式碼，**未 apply**）＋`lab/k8s/hpa-test.yaml`（HPA 實測素材）。
> 未刪除任何資源；HPA 測試資源（`demo/whoami-hpa-test`、`demo/whoami-loadgen`）已建立，因控制節點失聯**尚未清理**（见 §12 待办）。

## 0. 執行時叢集狀態（actual kubectl 輸出）

### 07:00 CST —— 控制節點失聯前（最後一次成功觀測）

```console
$ KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml kubectl get nodes -o wide
NAME               STATUS   ROLES                AGE     VERSION          INTERNAL-IP     EXTERNAL-IP     OS-IMAGE             KERNEL-VERSION           CONTAINER-RUNTIME
ip-172-31-0-41     Ready    <none>               3h25m   v1.37.3+rke2r1   172.31.0.41     <none>          Ubuntu 24.04.5 LTS   7.0.0-1021-aws (amd64)   containerd://2.3.7-k3s1
ip-172-31-30-184   Ready    <none>               3h25m   v1.37.3+rke2r1   172.31.30.184   <none>          Ubuntu 24.04.5 LTS   7.0.0-1021-aws (amd64)   containerd://2.3.7-k3s1
ip-172-31-38-199   Ready    <none>               3h25m   v1.37.3+rke2r1   172.31.38.199   <none>          Ubuntu 24.04.5 LTS   7.0.0-1021-aws (amd64)   containerd://2.3.7-k3s1
ip-172-31-8-178    Ready    control-plane,etcd   3h26m   v1.37.3+rke2r1   172.31.8.178    44.247.27.229   Ubuntu 24.04.5 LTS   7.0.0-1021-aws (amd64)   containerd://2.3.7-k3s1
```

DiskPressure（07:00 觀測，2/4 節點 True；另一子代理修复中）：

```console
$ kubectl get nodes -o custom-columns='NAME:.metadata.name,DISKP:.status.conditions[?(@.type=="DiskPressure")].status,TAINTS:.spec.taints[*].key'
NAME               DISKP   TAINTS
ip-172-31-0-41     False   <none>
ip-172-31-30-184   False   <none>
ip-172-31-38-199   True    node.kubernetes.io/disk-pressure
ip-172-31-8-178    True    node.kubernetes.io/disk-pressure
```

端到端驗收（1.55 重跑，07:00 CST，全部實測）：

```console
$ kubectl get svc -A | grep -E "NodePort|LoadBalancer"
demo            nginx                       NodePort    10.43.127.76    <none>        80:30080/TCP   3h12m
demo            whoami                      NodePort    10.43.160.201   <none>        80:30081/TCP   3h12m
hwyuan-portal   frontend                    NodePort    10.43.4.184     <none>        3000:30090/TCP 3h10m
site-demo       hwyuan-site                 NodePort    10.43.185.130   <none>        80:30082/TCP   71m

$ for p in 30080 30081 30090; do curl -s -o /dev/null -w "%{http_code}\n" -m 8 http://44.247.27.229:$p; done
200
200
200
```

### 07:02–07:27 CST —— 控制節點失聯（BLOCKED 主因；每 60 秒輪詢 kubectl 共 15 次全超時，至 07:27 未恢复）

```console
$ kubectl apply -f lab/k8s/hpa-test.yaml
horizontalpodautoscaler.autoscaling/whoami-hpa-test created
deployment.apps/whoami-loadgen created
（此后所有 kubectl 调用超时）

$ kubectl get nodes
Unable to connect to the server: net/http: request canceled while waiting for connection (Client.Timeout exceeded while awaiting headers)

$ ping -c2 -W2 44.247.27.229
2 packets transmitted, 0 received, 100% packet loss   # 公網 IP 完全不通，非仅 API 层

$ aws ec2 describe-instances --instance-ids i-089739bd5c907ece9
An error occurred (UnauthorizedOperation): ... explicit deny in an identity-based policy: voc-cancel-cred
（本機 AWS 憑證被 Lab 撤銷，無法從 AWS 侧確認实例状态／无法自行重启）
```

研判：控制節點（i-089739bd5c907ece9）在 07:00–07:02 間失聯。時間點與另一子代理的磁碟修復重疊（先前 DiskPressure 87%、APPLY_STATE.md 記載 control plane 根碟僅 ~949M 空餘）。可能原因：重開機／resize 中、或 rke2-server 因磁碟滿崩潰。**本工作包無 AWS 權限可自行確認或修復** → 依赖磁盘修复子代理或使用者介入。

依任務規則「DiskPressure 仍 True 或 API 異常→只做不依赖叢集的部分，blocked 寫進本檔」：以下 11 項中，叢集依赖項標 **BLOCKED**，文件／程式碼項已完成。

## 1. 十一項狀態總表

| # | 任務 | 狀態 | 交付／证据 |
|---|---|---|---|
| 0.3 | RKE2 細節定案 | ✅ **完成（文件層）**；`[待實測]` 6 小項待叢集恢复 | `docs/RKE2-FINAL-DECISION.md`（版本、config.yaml 欄位、CNI 偏差、安全、0.26 参数） |
| 0.20 | 控制節點 LT／userdata／etcd 資料卷 | ✅ **程式碼完成（未 apply）**；Lab 現況仍為直接 EC2 | `hwyuan-infra/terraform/lab-cluster/main.tf`（aws_launch_template.control、aws_ebs_volume.etcd_data）＋`templates/control-userdata.sh.tftpl`（tag 查卷→attach→mkfs-if-needed→掛載 /var/lib/rancher/rke2，冪等）；`terraform validate` 通過 |
| 1.11 | 三工作節點 | 🟡 **部分**：3 台 worker Ready 已验（§0 輸出）；ASG/LT 正式化程式碼完成（未 apply）；`/dev/kvm`、attestor `pool=shared` 标记写入 userdata 模板（`hwyuan.uk/pool=shared` label＋ASG tag Pool=shared），實測待办 | main.tf（aws_launch_template.worker、aws_autoscaling_group.worker 3–6）＋templates/worker-userdata.sh.tftpl |
| 1.55 | 端到端驗收 | 🟡 **部分**：4 節點 Ready、demo/portal/site 全部 200（§0 實測）；**HPA 實測已部署測試資源但被 control node 失聯中斷**；postgres 持久卷 BLOCKED（無 StorageClass，見 §5）；停控制節點演練 BLOCKED（§6）；截圖存檔 BLOCKED | §0 kubectl/curl 輸出；`lab/k8s/hpa-test.yaml` |
| 0.21 | 內部 NLB（9345+6443） | ✅ **程式碼完成（未 apply）**；Lab 未建（ELBv2 建立權限此前未實測，且憑證現已撤銷） | main.tf（aws_lb.rke2_internal internal network LB＋9345/6443 listeners＋2 target groups）；outputs：internal_nlb_dns_name/zone_id |
| 0.22 | 控制節點 ASG（大小 1） | ✅ **程式碼完成（未 apply）** | main.tf（aws_autoscaling_group.control min=max=desired=1、ELB health check、grace 600s、Rolling refresh）；terraform validate 通過 |
| 0.23 | 控制節點自動復原驗證 | 🔴 **BLOCKED**：需 ASG 實際 apply 後才能演練（Lab 憑證撤銷＋NLB 未建）；設計已定案（NLB target group 自動掛載新實例＋ASG ELB health check 補替） | main.tf（aws_autoscaling_attachment×2、health_check_type=ELB）；演练计划見 §6 |
| 0.24 | etcd 快照上傳 S3 | 🔴 **BLOCKED**：需改 control node config.yaml（etcd-s3）＋instance profile 权限；控制節點失聯无法操作；LabRole 是否有 s3:PutObject 未實測（IAM 受限，关键測試點保留给正式環境） | 方案写入 RKE2-FINAL-DECISION.md §3 `[待實測]`；bucket 可用 `hwyuan-lab-artifacts`（Q 包 2.1 已建） |
| 0.25 | Calico 驗證 | 🟡 **決策定案**：Lab 接受 rke2-canal 偏差（重装 Calico 属破坏性、超范围）；正式環境 Calico 方案与 GNP 延後策略已写定案 | RKE2-FINAL-DECISION.md §4；canal 跨節點連通間接证据（§0 demo pods 跨節點 Running）；vxlanMode/MTU 8951/deny-all/WireGuard 標不適用（Lab） |
| 0.26 | 資源保護 | 🟡 **定案完成（參數层）**：kubelet system-reserved/kube-reserved/eviction-hard/pids-limit＋控制節點 taint＋平台元件 priorityClass 方案已定案；集群 apply 待恢复 | RKE2-FINAL-DECISION.md §7 |
| 0.27 | CCM | 🟡 **決策定案**：Lab 不启用（service type LoadBalancer 不可用→NodePort，維持現況）；正式環境 RKE2 内建 CCM enable 方案已記錄 | RKE2-FINAL-DECISION.md §2/§6；main.tf 尾注 |

統計：完成 2（0.3、0.20 程式碼層）、部分 5（1.11、1.55、0.25、0.26、0.27）、BLOCKED 3（0.23、0.24、0.21 apply 層）、0.22 程式碼完成。

## 2. 交付檔案清單

| 檔案 | 內容 |
|---|---|
| `docs/WORKPKG-C.md` | 本檔 |
| `docs/RKE2-FINAL-DECISION.md` | 0.3 RKE2 定案（版本、架構、config.yaml、CNI 偏差、教訓、安全、0.26 参数） |
| `hwyuan-infra/terraform/lab-cluster/main.tf` | 0.20/0.21/0.22/0.23＋1.11 正式化：NLB、LT×2、ASG×2、etcd 卷、userdata 模板引用；`terraform validate` ✅（未 apply，Lab 憑證撤銷） |
| `hwyuan-infra/terraform/lab-cluster/templates/control-userdata.sh.tftpl` | 控制節點 userdata：etcd 卷冪等 attach/掛載＋rke2-server 安装＋config.yaml（无 node-external-ip） |
| `hwyuan-infra/terraform/lab-cluster/templates/worker-userdata.sh.tftpl` | worker userdata：rke2-agent＋NLB server 位址＋pool=shared label |
| `lab/k8s/hpa-test.yaml` | 1.55 HPA 實測：whoami HPA（2–5、CPU 70%）＋loadgen（20 平行 wget，nodeAffinity 避开 DiskPressure 節點） |

Terraform 验证输出（actual）：

```console
$ cd hwyuan-infra/terraform/lab-cluster && terraform init -backend=false && terraform validate
Success! The configuration is valid.
```

## 3. 0.3 RKE2 定案摘要（詳見 docs/RKE2-FINAL-DECISION.md）

- 版本：Lab 實測 v1.37.3+rke2r1（满足 ≥v1.37.2+rke2r1）；正式環境 pin 版本。
- 架构：Lab 簡化部署（直接 EC2）维持；正式環境定案＝控制 LT+ASG(1)+etcd 独立 gp3 卷+內部 NLB(9345/6443)+worker ASG(3–6, ≥50GB 根碟)。
- **关键定案：任何環境不设 node-external-ip**（Lab 實測 hairpin 事故）。
- DoD 殘留 6 小項標 `[待實測]`（bootstrap token 细节、etcd-s3 profile、calico values 路徑、system-default-registry、NodeRestriction、SA issuer S3）。

## 4. Terraform 正式化程式碼（未 apply）

`hwyuan-infra/terraform/lab-cluster/`：

- **0.21 內部 NLB**：`aws_lb`（internal、network）＋TCP 9345/6443 listeners＋`aws_lb_target_group`×2；outputs 提供 `internal_nlb_dns_name`（回填 tls-san 與 worker server）。
- **0.20 控制 LT＋etcd 卷**：`aws_launch_template.control`（gp3 30GB encrypted 根碟、IMDSv2 hop-limit 2、user_data 模板）；`aws_ebs_volume.etcd_data`（gp3 20GB、tag Name=hwyuan-etcd-data）；attach 刻意由 userdata 冪等处理（避免 TF 狀態與 ASG 動態实例競態，见 main.tf 注釋）。
- **0.22 控制 ASG**：min=max=desired=1、health_check_type=ELB（grace 600s）、instance_refresh Rolling 100%。
- **0.23 自動復原基礎**：`aws_autoscaling_attachment`×2（新實例自动掛 NLB target group）＋ELB health check 觸發補替；实际驗證 BLOCKED（§6）。
- **1.11 worker ASG**：3–6 台、根碟 50GB（變數 `worker_disk_size_gb`）、IMDSv2、Pool=shared tag＋node-label。
- 未含任何 IAM role（Lab 限制）；token 為 sensitive 變數，正式環境改 Secrets Manager 注入。

## 5. 1.55 端到端驗收重跑結果

已完成部分（07:00 CST 實測，輸出見 §0）：
- ✅ 4 節點 Ready（v1.37.3+rke2r1）；2/4 DiskPressure（修复中，非本包引入）。
- ✅ demo nginx 3/3、whoami 2/2、portal backend/frontend 1/1、site 1/1（kubectl get pods 觀測，§0 前段）。
- ✅ NodePort 30080/30081/30090 外部 curl 全 200。

**HPA 實測（中斷）**：
- 已 `kubectl apply` `lab/k8s/hpa-test.yaml`：`demo/whoami-hpa-test`（min 2/max 5/CPU 70%）＋`demo/whoami-loadgen`（20 平行请求，affinity 避开 DiskPressure 節點 38-199/8-178）。
- apply 成功（`created`×2），但 45 秒后观测时控制節點已失聯 → **無法取得 scale-up 证据**。
- metrics-server 此前已验可用（rke2-metrics-server 1/1；CHART-TEST.md 记载 HPA 曾回 0%→30%/70%）。
- 待办：叢集恢复后跑 `kubectl get hpa -n demo whoami-hpa-test -w` 观测 scale-up，完成后 `kubectl delete -f lab/k8s/hpa-test.yaml` 清理。

**postgres 持久卷（BLOCKED）**：`kubectl get sc` → `No resources found`（無 StorageClass）。EBS CSI driver 属 E 包 1.3（未安装）；无 SC 则 PVC 无法绑定。→ 依赖 E-1.3，非本包可解；已记录为 1.55 残留阻塞项。

**project-brief 五項成功指標**：属 O 包 `docs/success-metrics-status.md` 管轄（0 已達/8 部分/5 未測/17 未達）；本包贡献：A1（控制節點自動復原）方案已定案但驗證 BLOCKED、A3（HPA）素材已备。

## 6. 停控制節點演練（BLOCKED，含恢复后计划）

**不執行原因**：
1. 控制節點現已失聯（§0），任何额外操作可能加重事故；
2. 本機 AWS 憑證被撤銷（voc-cancel-cred explicit deny），无法自行 stop/start 实例或確認状态；
3. Lab 無 ASG（0.22 未 apply），停机后无法自动補替，手動恢复需 SSM（同样受憑證限制）。

**恢复后演练计划**（供后续 agent／使用者执行，对应 docs/phase3/chaos-tests.md 3.5）：
1. 前置：确认 DiskPressure 已清、4 節點 Ready、`kubectl get --raw /readyz` ok。
2. 停机：经 SSM `AWS-RunShellScript` 或（凭證恢复后）`aws ec2 stop-instances --instance-ids i-089739bd5c907ece9`。
3. 观测：worker 节点上的既有 Pod 持续 Running（`kubectl get pods -A -w` 经 worker 不可行——API 在控制節點上，故以 SSM 在 worker 上 `crictl ps` 验证容器存活）；NodePort 30080 经 worker 公網 IP 仍 200（kube-proxy iptables 不依赖 API）。
4. 恢复：`aws ec2 start-instances`；rke2-server 自动拉起；`kubectl get nodes` 4/4 Ready；etcd 資料在本地卷未动（Lab 無独立卷，重開機即恢复）。
5. 记录 RTO；正式環境改以 0.22 ASG＋0.21 NLB 验证自动補替（target group 健康检查→新实例自动注册）。

## 7. 0.24 etcd 快照 S3（BLOCKED，方案已定）

- 方案：control node `/etc/rancher/rke2/config.yaml` 加 `etcd-s3: true`＋`etcd-s3-bucket: hwyuan-lab-artifacts`（已建，Q 包）＋region；RKE2 預設每小時快照、保留 24（與 docs/runbooks/etcd-restore.md 一致）。
- 阻塞點：① 控制節點失聯无法改 config；② LabRole 的 `s3:PutObject` 权限未實測（IAM 受限，正式環境用自建 role＋KMS）。
- 恢复后步骤：SSM 下发 config 变更→`systemctl restart rke2-server`（小心：重启期间 API 中断）→观测 `rke2 etcd-snapshot` 日志与 S3 对象出现。

## 8. 0.25 Calico 驗證（決策定案）

- Lab 現況 rke2-canal；**定案：接受偏差**（重装 Calico 需 drain＋换 CNI binary，破坏性，超出「非破壞性操作」范围）。
- 跨節點連通間接证据：demo nginx/whoami Pod 分散 4 節點 Running、NodePort 外部可达。
- Calico 专属项（vxlanMode、MTU 8951、GNP deny-all、WireGuard）：Lab 標「不適用（canal）」；正式環境方案与 GNP 测试延後策略写入 RKE2-FINAL-DECISION.md §4。
- 关联：G 包 1.19a（Calico GNP）在 Lab 无法实测，需同决策。

## 9. 0.26 資源保護（定案，待 apply）

参数定案见 RKE2-FINAL-DECISION.md §7（system-reserved/kube-reserved/eviction-hard/pids-limit＋taint＋平台 priorityClass）。集群恢复后经 SSM 写入 config.yaml 并 restart；DiskPressure 修复子代理完成后应一并落实（本次事件正是缺少 eviction 缓冲＋根碟过小的后果）。

## 10. 0.27 CCM（決策定案）

- Lab：不启用（无 ELB 权限／凭證撤銷；维持 NodePort）。
- 正式：RKE2 内建 cloud-controller-manager，`disable-cloud-controller: false`＋instance profile/IRSA 给 ELB 权限；service type LoadBalancer 对接 0.21 同款 internal NLB 或公网 NLB（E 包 1.5 Traefik 用）。

## 11. Terraform 未 apply 声明

`hwyuan-infra/terraform/lab-cluster/` 仅通过 `terraform validate`（无 backend、无 credentials 状态下）。未执行 plan/apply：Lab STS 凭證已撤銷（voc-cancel-cred）。正式環境 apply 前须：① 填 var.vpc_id/subnet_id/ami_id/instance_profile/security_group_ids；② rke2_token 改 Secrets Manager data source；③ prevent_destroy 改 true。

## 12. 待办（移交）

1. **控制節點恢复后**（优先）：清理 `demo/whoami-hpa-test`＋`demo/whoami-loadgen`（若 loadgen 仍在跑，会持续打 whoami）；补跑 HPA scale-up 观测；重跑 §0 全套验收集。
2. 0.23 演練（§6 计划）、0.24 etcd-s3（§7 步骤）。
3. 0.26 config 落实（随磁盘修复一起做最省事）。
4. `docs/decisions.md` 回填 CNI 偏差决策（O 包）。
5. STATUS-MATRIX 0.3/0.20/1.11/1.55 状态更新建议：0.3→部分（定案文件完成、DoD 6 小項待实測）；0.20/0.22→部分（程式碼完成未 apply）；0.21→未開始→部分（程式碼完成）；0.23/0.24→未開始（BLOCKED 記錄）；0.25/0.26/0.27→部分（決策定案）。
