# lab-replica：照線上現況重建 EC2 層（預設 VPC、單一 SG、6 台 EC2）

對照基準：`docs/LIVE-AWS-SNAPSHOT-2026-12-19.md`（2026-12-19 從線上 Lab 匯出）。
和 `lab-control-asg`／`lab-cluster*` 的差別：那些是「理想設計」（3 AZ 私有子網路、NAT、ASG）；本模組**照 Lab 實際長相**建，目的是下次開新 Learner Lab 時一鍵得到一樣的環境。

## 建出什麼

- 預設 VPC 內的 6 台 EC2：`hwyuan-control`（t3.large）、`hwyuan-worker-1`／`-3`（t3.large）、`hwyuan-worker-kvm`／`-2`／`-3`（m8i.large，巢狀虛擬化 enabled）；Ubuntu 24.04、gp3 根碟（3000 IOPS／125 MB/s）、IMDSv2 required／hop 2、公網 IP、`LabInstanceProfile`、tags `Name／project=hwyuan／role`。
- 單一節點安全群組 `hwyuan-lab-sg`（80／443 全開；6443、9345 限 VPC；自我參照全通；全部出站）。
- internal NLB `hwyuan-rke2-reg`（9345／6443 → control）。
- RKE2 token：Terraform 自動產生並存進 SSM `/hwyuan/rke2-token`，不需事先準備任何秘密。
- userdata：`templates/control-userdata.sh.tftpl`、`worker-userdata.sh.tftpl`，內容取自線上實際的 user-data 與 `/etc/rancher/rke2/config.yaml`（kubelet 預留資源、GC 門檻、etcd S3 每小時快照、control 的 bind-address 等）。

## 用法（憑證只放環境變數）

```bash
export AWS_ACCESS_KEY_ID=… AWS_SECRET_ACCESS_KEY=… AWS_SESSION_TOKEN=…
cd hwyuan-infra/terraform/lab-replica
terraform init -backend-config="bucket=<tfstate bucket>" -backend-config="key=lab-replica.tfstate" -backend-config="region=us-west-2"
terraform apply -var etcd_snapshot_bucket=hwyuan-lab-artifacts-<帳號ID>   # 該 bucket 需先由 lab 模組建立
```

接著：用 `terraform output control_public_ip` 取 control 位址，等 `BOOTSTRAP_DONE`，再照 `docs/NEW-ACCOUNT-REBUILD-RUNBOOK.md` §8 起裝 Argo CD 與 gitops。

## 公網 IP 不寫死（2026-12-19）

EC2 停止再啟動後公網 IP 會變。control 的 `tls-san` 不再寫進 `config.yaml`，而是由 `rke2-server` 的 `ExecStartPre`（`templates/refresh-rke2-san.sh`）在每次啟動前從 IMDS 取得目前公網 IP，寫到 `/etc/rancher/rke2/config.yaml.d/10-public-ip.yaml`（`tls-san+` 為附加）。**刻意不設 `node-external-ip`**：設了之後 apiserver 的 advertise-address 變成公網 IP，`kubernetes` Service 的 endpoint 指向公網 IP，節點 SG 只放行 VPC 內來源，Pod 經 `10.43.0.1` 會連線逾時（2026-12-19 實測，造成 Pod 沙箱建立失敗）。線上 control 已套用同一做法並驗證憑證 SAN 為新 IP。若改用 Elastic IP，這支腳本仍然適用。

## 負載平衡器（`lb.tf`，2026-12-19 補，來自線上匯出）

- **console ALB `hwyuan-console-alb`**：443（TLS13-1-2-2021-06＋ACM 憑證）／80 轉 443；規則 1 admin 站（Cognito 登入→traefik-admin 8443）、2 grafana、3 console 站後台路徑 403、4 console 站→traefik、100 其他一律 403；4 個 target group（ip 型）與線上同名同埠同健康檢查。
- **apps NLB `hwyuan-apps-nlb`**：80→30879、443→30091（ip 型，指 worker 節點）。
- SG：`hwyuan-console-alb-sg`、`hwyuan-apps-nlb-sg`、`hwyuan-dedicated-nodes-sg`，以及節點 SG 的 8443／30091／30879 來源規則。
- 必填變數：`console_cert_arn`（先在 `dns` 模組簽好 ACM）、`operators_user_pool_arn`、`operators_client_id`。
- 把 `terraform output console_alb_arn` 帶給 `../account-extras` 的 `alb_arn`，WAF 就會關聯。

## 不在這裡建的東西

- **節點上額外的 EBS 卷**（control 的 2 GiB、worker 的 1／2／5／20 GiB 等）是 EBS CSI 動態配置的 PVC，叢集重建後自動產生。
- **Traefik Service 的 NLB `k8s-traefik-traefik-*` 與它的 SG**：由 alb-controller 依 Service 建立（線上帶 `REPLACE_CLUSTER_NAME` 的占位名，重建時請在 alb-controller 的 clusterName 填真實值）。
- WAF／CloudTrail／Backup／Budgets：見 `../account-extras`。RDS、ECR、S3、SNS：見 `../lab`。

## 已知與線上不同、待核對

- 線上 worker-1／worker-3 的 user-data 是較舊版本（無 `node-label`、無 GC 參數），pool 標籤是後來手動補的；本模組一律用最新版的 worker 樣板。
- 線上 hwyuan-worker-kvm／-3 的 user-data 未逐字比對（以 kvm-2 為準）；已實際讀過 kvm、kvm-2 的節點設定（與樣板一致，見快照 §7）。Kata／containerd 設定由 gitops 的 `platform/kata-deploy` 安裝。
- 線上 ALB／NLB 的 target 還留著一個已退役節點的 IP（172.31.30.184）；Terraform 只註冊現有 worker。
