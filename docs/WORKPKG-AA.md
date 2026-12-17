# WORKPKG-AA — 1.25 專屬節點 Launch Templates／1.7 萬用 DNS 與測試應用／0.24 etcd 快照上 S3

日期：2026-12-16　位置：`hwyuan-infra`、`hwyuan-gitops`、`docs/`
性質：**repo 層交付，未 apply**（Learner Lab STS 憑證已撤、叢集 API timeout；
所有驗證為 `terraform validate`／`kubectl kustomize`／`bash -n`，未呼叫 AWS CLI 或 kubectl 連叢集）。

---

## 1. 任務 1.25 — 專屬節點 Launch Templates（Linux）

### 現況盤點（避免重複建）

- `terraform/lab-cluster/` 只含 control LT＋ASG、worker ASG、內部 NLB、etcd 資料卷
  （任務 0.20–0.23、1.11），**沒有**專屬節點（dedicated pool）資源。
- 1.25 已由先前的工作包建立 `terraform/modules/dedicated-node/`（x86／GPU／Graviton
  三份 `aws_launch_template`，for_each），並接入 `terraform/lab/` 根模組
  （見 `hwyuan-infra/STATUS-1.25.md`）。**本工作包不重建**，只補 DoD 缺口。

### 本次補強（DoD 缺口：taint 與 GPU 驅動）

原模組已滿足：私有子網＋`associate_public_ip_address = false`（無公開 IP）、
user_data 不含 token（變數說明禁止，預設 null）、IMDSv2 required、EBS 加密、tag。
缺兩項 DoD：「註冊帶 startup taint 與租戶 taint」、「GPU 版裝 NVIDIA 驅動與 container toolkit」。

新增／修改：

- `terraform/modules/dedicated-node/templates/dedicated-userdata.sh.tftpl`（新檔）：
  - 安裝 RKE2 agent（版本變數化），**不含任何 token／憑證**；registration 留白，
    等待 node-broker／node-attestor（1.26–1.27a）經 SSM 交付。
  - `install_nvidia = "true"`（仅 gpu 池）时安装 NVIDIA 驱动＋nvidia-container-toolkit
    并 `nvidia-ctk runtime configure --runtime=containerd`。
  - 把 `node_taints` 清单写入 `/etc/rancher/rke2/dedicated-node-taints.txt` 供 attestor 读取；
    实际 taint 由注册流程（attestor 比对登录表后）设定——Launch Template 本身无法直接
    设定 Kubernetes taint，这是架构上的正确分工。
- `terraform/modules/dedicated-node/variables.tf`：新增 `use_userdata_template`（默认 false，
  向后相容）、`rke2_version`、`node_taints`（默认含 startup taint
  `node-restriction.kubernetes.io/pool=dedicated:NoSchedule`）、`gpu_install_nvidia`（默认 true）。
- `terraform/modules/dedicated-node/main.tf`：`user_data` 改为条件选择模板或原变数。
- `terraform/lab/main.tf`：`module "dedicated_nodes"` 启用 `use_userdata_template = true`
  并显式传入 startup taint。
- `terraform/modules/dedicated-node/README.md`：补变数表与 DoD 对应说明。

租戶 taint（`tenant=<租戶>`）属于 1.27a（attestor 比对 node-broker 登录表后设定），
不在 Launch Template 层预写——模板只保留 startup taint 预设。

### 驗證

```
cd terraform/modules/dedicated-node && terraform validate  → Success（exit 0）
cd terraform/lab                  && terraform validate  → Success（exit 0）
terraform fmt                     → 已格式化（fmt 后复验通过）
```

---

## 2. 任務 1.7 — 萬用 DNS 與測試應用

### Terraform（`terraform/dns/`，WORKPKG-B 已有基础，本次补 ALIAS）

既有 `wildcard_records` 变数只支持 A／CNAME 静态值；DoD 要求
`*.apps.hwyuan.uk` **ALIAS → 公網 NLB**（Route 53 ALIAS 免费、自动跟随 NLB IP 变化，
是对 NLB 的标准做法）。新增：

- `terraform/dns/variables.tf`：`apps_wildcard_alias`（object：`nlb_dns_name`＋`nlb_zone_id`；
  默认 `null` = 尚未建 NLB，略过该记录，不 apply）。
- `terraform/dns/main.tf`：`aws_route53_record.apps_wildcard_alias`（`*.apps` A record，
  alias block，`evaluate_target_health = true`）。
- `terraform/dns/outputs.tf`：`apps_wildcard_alias_fqdn`。
- `terraform/dns/terraform.tfvars.example`：补注释範例（NLB 建立后回填）。

NLB 本体属 1.5（Traefik 公網 NLB，目标为三个工作节点 ASG），本工作包不重建；
`apps_wildcard_alias` 的目标值届时从 1.5 的 NLB output 回填。

### 測試應用（`hwyuan-gitops/platform/test-app/`，新目錄）

- `kustomization.yaml`：namespace `test-app`＋4 个资源（ApplicationSet 1.2 会自动成为
  一个 Application）。
- `namespace.yaml`、`deployment.yaml`（traefik/whoami:v1.10.2，2 replicas，
  nodeAffinity 限定 `pool=shared` 工作节点，restricted securityContext）、`service.yaml`。
- `ingressroute.yaml`：Traefik `IngressRoute`（`whoami.apps.hwyuan.uk`，entrypoint
  `websecure`＝租戶 30443，对应 1.5 DoD）＋ `IngressRouteTCP` gRPC 骨架
  （`grpc.apps.hwyuan.uk`，h2 呼叫验证 `[待实测]`，与 tasks.md 1.7 标记一致）。

### 驗證

```
cd terraform/dns && terraform validate  → Success（exit 0）
kubectl kustomize hwyuan-gitops/platform/test-app/
  → exit 0，产出 5 个资源：Namespace、Service、Deployment、IngressRoute、IngressRouteTCP
```

DoD 剩余项（需实机）：`whoami.apps.hwyuan.uk` 实际 HTTPS 存取、gRPC h2 呼叫——
依赖 1.5 NLB 与 ACM 凭证，属 apply 后验收。

---

## 3. 任務 0.24 — etcd 快照上傳 S3

### 交付

- `hwyuan-infra/scripts/etcd-snapshot-s3.sh`（新檔，`bash -n` 通过，已 `chmod +x`）：
  1. `etcdctl snapshot save`（RKE2 内建凭证路径 `/var/lib/rancher/rke2/server/tls/etcd/`，
     API=3，endpoint 127.0.0.1:2379）→ `snapshot status` 健康检查，失败不上传。
  2. **加密**：age 非对称加密（公钥经环境变量／SSM 注入；私钥只存营运者本机，
     不入库）。未设 recipient 时退化为客户端不加密＋依赖 S3 端加密（SSE）＋最小权限 IAM，
     并输出 WARN。
  3. **上传 S3**：key 结构 `etcd/<host>/<UTC timestamp>/<file>`。
  4. **保留数**：`RETENTION=24`（每小时一份 → 24 小时窗口），以上传后 list＋sort
     修剪过期份。
  5. **cron 註解**：脚本头部含 `5 * * * * /usr/local/bin/etcd-snapshot-s3.sh >> …` 範例。
  6. 脚本内不含任何 token／密码。

### 設計段（DoD 其余项，不在脚本范围）

- **每小时快照出现在 S3、保留 24 份**：cron 每小时执行脚本；24 份由脚本内修剪
  （或 S3 lifecycle rule 以 prefix＋age 过期，二选一；脚本修剪法不依赖 lifecycle 配置）。
- **etcd 资料卷每日 EBS 快照**：用 AWS DLM Lifecycle Policy（target 由 tag
  `Role=etcd-data` 筛选，每日一次、保留 7 天）；`lab-cluster` 的
  `aws_ebs_volume.etcd_data` 已带该 tag，可直接对接。
- **server token 跨 Region 複寫**：快照 bucket 启用 S3 Cross-Region Replication
  （Terraform `aws_s3_bucket_replication_configuration`；正式环境用
  `modules/s3/` 扩展）。脚本只写来源 bucket。
- **用 S3 快照还原成功一次**（还原演练步骤，实机时执行）：
  1. `aws s3 cp s3://<bucket>/etcd/<host>/<ts>/….db.age .`
  2. `age --decrypt -i <私钥> -o snapshot.db ….db.age`
  3. `etcdctl snapshot restore snapshot.db --data-dir /new-etcd-data`
  4. 以新 data-dir 启动单节点 etcd（或 RKE2 server 指向新卷），验证
     `etcdctl endpoint health` 与 key 数量一致。
  5. 记录还原耗时与 RPO（= 快照间隔 1 小时）。

### 驗證

```
bash -n hwyuan-infra/scripts/etcd-snapshot-s3.sh → OK
```

DoD 剩余项（需实机）：真实快照上传、EBS DLM、CRR、还原演练——依赖有效凭证与运行中叢集。

---

## 交付清單

| 檔案 | 動作 | 任務 |
|---|---|---|
| `hwyuan-infra/terraform/modules/dedicated-node/templates/dedicated-userdata.sh.tftpl` | 新增 | 1.25 |
| `hwyuan-infra/terraform/modules/dedicated-node/variables.tf` | 修改（＋4 变数） | 1.25 |
| `hwyuan-infra/terraform/modules/dedicated-node/main.tf` | 修改（user_data 条件化） | 1.25 |
| `hwyuan-infra/terraform/modules/dedicated-node/README.md` | 修改 | 1.25 |
| `hwyuan-infra/terraform/lab/main.tf` | 修改（启用模板＋taint） | 1.25 |
| `hwyuan-infra/terraform/dns/variables.tf` | 修改（＋`apps_wildcard_alias`） | 1.7 |
| `hwyuan-infra/terraform/dns/main.tf` | 修改（＋ALIAS record） | 1.7 |
| `hwyuan-infra/terraform/dns/outputs.tf` | 修改（＋output） | 1.7 |
| `hwyuan-infra/terraform/dns/terraform.tfvars.example` | 修改 | 1.7 |
| `hwyuan-gitops/platform/test-app/`（5 檔） | 新目錄 | 1.7 |
| `hwyuan-infra/scripts/etcd-snapshot-s3.sh` | 新增 | 0.24 |
| `docs/WORKPKG-AA.md` | 新檔 | 本文件 |

## 未解決事項（需實機／apply 後處理）

1. 1.25：各池 AMI 仍为 `null`（apply 前必须填入或改接 SSM Parameter／`data.aws_ami`）；
   `dedicated_node_sg_ids` 默认空清单；租戶 taint 由 1.27a 落实。
2. 1.7：`apps_wildcard_alias` 目标 NLB 待 1.5 建成后回填；`whoami.apps.hwyuan.uk`
   HTTPS 与 gRPC h2 实测待叢集可用。
3. 0.24：快照上传、EBS DLM、CRR、还原演练待有效凭证；脚本中 age 加密依赖
   营运者提供公钥。
4. 本机目录非 git repo（沿用先前工作包状态），变更未 commit/push。
5. `terraform fmt -check` 对 `lab-cluster/main.tf` 报未格式化——该档为既有档案、
   本工作包未修改，未动（避免扩大 diff）。
