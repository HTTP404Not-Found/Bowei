# dedicated-node — 專屬節點 Launch Templates（1.25）

三個節點池各一份 `aws_launch_template`：

| 池        | 變數                        | 預設 instance type |
|-----------|-----------------------------|--------------------|
| x86       | `x86_instance_type` / `x86_ami_id` | `m6i.large`   |
| GPU       | `gpu_instance_type` / `gpu_ami_id` | `g5.xlarge`    |
| Graviton  | `graviton_instance_type` / `graviton_ami_id` | `m7g.large` |

## 安全假設

- **不指定 public IP**：NIC 掛私有 subnet，`associate_public_ip_address = false`。
- **user_data 無 token**：內容不得含任何 token／密碼／憑證；節點註冊憑證由
  node-attestor（1.27a）於執行期另行取得。預設 null。
- **IMDSv2 強制**：`http_tokens = "required"`，hop limit 2（供 pod 内 agent 使用）。
- EBS 預設加密（gp3）、instance 與 volume 皆掛 `NodePool` tag。
- **taint（DoD 1.25）**：`use_userdata_template = true` 時，`node_taints`
  預設含 `node-restriction.kubernetes.io/pool=dedicated:NoSchedule`（startup taint）；
  租戶 taint（`tenant=<租戶>`）由 node-broker／attestor 於注册時補上。
- **GPU 驅動（DoD 1.25）**：`gpu_install_nvidia = true`（預設）時，gpu 池的
  userdata 模板會安裝 NVIDIA 驅動＋nvidia-container-toolkit 並 configure containerd。

## 變數（1.25 DoD 補強）

| 變數 | 預設 | 說明 |
|---|---|---|
| `use_userdata_template` | `false` | true 時改用內建 `templates/dedicated-userdata.sh.tftpl`（不含 token） |
| `rke2_version` | `v1.31.5+rke2r1` | 模板安裝的 RKE2 版本 |
| `node_taints` | `["node-restriction.kubernetes.io/pool=dedicated:NoSchedule"]` | 寫入節點供 attestor 读取；实际 taint 由注册流程設定 |
| `gpu_install_nvidia` | `true` | gpu 池模板內安裝 NVIDIA 驅動＋container toolkit |

## 使用方式（lab 根模組）

```hcl
module "dedicated_nodes" {
  source             = "../modules/dedicated-node"
  name_prefix        = var.name_prefix
  subnet_ids         = var.subnet_ids
  security_group_ids = var.dedicated_node_sg_ids
  # AMI 與 instance type 可依池別覆蓋；未覆蓋時用預設值
}
```

## 驗證

```sh
cd terraform/lab
terraform init -backend=false
terraform validate
```

## 注意

- AMI 變數預設 `null`：validate 通過、但 **apply 前必須填入**（或改接
  SSM Parameter / `data.aws_ami`）。
- Learner Lab 不能建 IAM role，本模組不含任何 IAM 資源。
