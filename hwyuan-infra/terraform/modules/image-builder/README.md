# modules/image-builder — 0.20a EC2 Image Builder AMI 管線

> 只寫程式碼、未 apply（Learner Lab 限制＋本工作包「不 apply」規則）。
> DoD：Ubuntu 24.04 AMI 內含鎖定版 RKE2、airgap 映像 tarball、ecr-credential-provider；
> 每次建置跑漏洞掃描並產生版本號；Launch Template 以參數選 AMI。

## 資源結構

| 資源 | 內容 |
|---|---|
| `aws_imagebuilder_component` ×3 | install-rke2（`${rke2_download_base_url}/${rke2_version}/rke2.linux-amd64.tar.gz`）、airgap-images（`rke2-images.linux-amd64.tar.zst`→`/opt/rke2-airgap/`，实测档名含 `.linux-`）、ecr-credential-provider（→`var.ecr_provider_bin_dir`，預設 `/var/lib/rancher/credentialprovider/bin`） |
| `aws_imagebuilder_image_recipe.this` | parent image＝Ubuntu 24.04（SSM 參數 `var.parent_image_ssm_parameter`）；gp3 加密根磁碟；三个 component 挂接 |
| `aws_imagebuilder_infrastructure_configuration.this` | build instance（IMDSv2 required）；`instance_profile_name` 必填 |
| `aws_imagebuilder_image_pipeline.this` | `image_scanning_configuration`（漏洞掃描，`var.enable_image_scanning`）；可選 `schedule`（cron 定期重建） |
| `aws_imagebuilder_distribution_configuration.this` | 最新 AMI id 写入 SSM 参数 `var.ssm_parameter_name`（預設 `/hwyuan/rke2-ami/latest-ami-id`） |

## 版本號設計（DoD「產生版本號」）

- 三個 component 與 recipe 的 `version` 固定为 `1.0.0`（内容变更时由调用端递增）。
- Image Builder 每次 pipeline 建置自动产生递增的 image build version number；
  distribution 的 AMI 名称含 `{{ imagebuilder:buildDate }}`，便于追溯。

## Launch Template 以參數選 AMI（消費端）

- `lab-cluster/main.tf` 已有 `var.ami_id`；正式接法：
  - `data "aws_ssm_parameter" "rke2_ami" { name = "/hwyuan/rke2-ami/latest-ami-id" }`，
    再 `ami_id = data.aws_ssm_parameter.rke2_ami.value`；或
  - pipeline 输出 `latest_ami_ssm_parameter` 由根模组 wiring。
- 注意：本模块的 `http_put_response_hop_limit` 是 **builder instance** 的设定（預設 2）；
  0.20 节点 Launch Template 的 DoD 要求 hop limit 1 是另一个物件，两者不冲突。

## 使用前提（Learner Lab 限制）

1. **IAM role**：Learner Lab 不能建 IAM role → `var.instance_profile_name` 必须指向既有 role
   （需含 Image Builder 服务角色＋instance profile 权限；正式环境建议单独建
   `AmazonImageBuilderLoggingPolicy` + SSM + ECR pull role）。【不確定】Lab 账号是否有可用 role。
2. **漏洞扫描**：EC2 Image Builder scanning 需服务 linked role；Lab 是否可用【不確定】，
   不可用时把 `var.enable_image_scanning = false` 并在 WORKPKG 记录差异。
3. **Region**：`var.distribution_region` 预設 us-west-2，依 0.2 Region 决策调整。
4. **ecr-credential-provider 来源**：awslabs 未发布独立二进制（官方 EKS AMI 从内部 S3 取）；
   `var.ecr_provider_download_url` 必填（社群 fork 有 Linux amd64 产物），正式环境前建议加
   sha256 校验（component 内可加 `sha256sum -c`）。【不確定】最终采用来源。

## 验证方式（本工作包只 validate）

```bash
cd terraform/modules/image-builder
terraform init -backend=false
terraform validate
terraform fmt -check
```