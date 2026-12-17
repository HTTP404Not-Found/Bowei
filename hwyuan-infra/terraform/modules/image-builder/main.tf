# 0.20a EC2 Image Builder AMI 管線（只寫程式碼、未 apply）
#
# DoD（tasks.md 0.20a）：Ubuntu 24.04 Linux AMI 內含鎖定版 RKE2、airgap 映像
# tarball、ecr-credential-provider（放在 RKE2 預設目錄）；每次建置跑漏洞掃描
# 並產生版本號；Launch Template 以參數選 AMI。
#
# 設計：
# - 三个 component（install-rke2 / airgap-images / ecr-credential-provider）
#   以 var.rke2_version、var.ecr_provider_version 參數化，元件版本號固定，
#   Image Builder 每次建置自動產生新的 image version number（version 遞增）。
# - image pipeline 開啟 image_scanning_configuration（每次建置漏洞掃描）。
# - distribution 把最新 AMI id 寫入 SSM 參數（var.ssm_parameter_name），
#   lab-cluster 的 var.ami_id 即「Launch Template 以參數選 AMI」的消費端。
# - Learner Lab 不能建 IAM role：instance_profile_name 必填、指向既有 role。

locals {
  name = "${var.name_prefix}-rke2-ami"

  rke2_release_dir = "${var.rke2_download_base_url}/${var.rke2_version}"
}

data "aws_ssm_parameter" "parent_image" {
  name = var.parent_image_ssm_parameter
}

# --- Component 1：安裝鎖定版 RKE2 二進位 ---
resource "aws_imagebuilder_component" "install_rke2" {
  name     = "${local.name}-install-rke2"
  platform = "Linux"
  version  = "1.0.0"

  data = jsonencode({
    schemaVersion = "1.0"
    phases = [{
      name = "build"
      steps = [{
        name      = "InstallRKE2-${var.rke2_version}"
        onFailure = "Abort"
        action = {
          name = "ExecuteBash"
          inputs = {
            commands = [
              "set -eux",
              "curl -fL '${local.rke2_release_dir}/rke2.linux-amd64.tar.gz' -o /tmp/rke2.tar.gz",
              "mkdir -p /usr/local/lib/rke2 /usr/local/bin",
              "tar -xzf /tmp/rke2.tar.gz -C /tmp/rke2-extract",
              "install -m 0755 /tmp/rke2-extract/bin/rke2 /usr/local/bin/rke2",
              "/usr/local/bin/rke2 --version",
              "rm -rf /tmp/rke2.tar.gz /tmp/rke2-extract",
            ]
          }
        }
      }]
    }]
  })

  tags = { Project = "hwyuan" }
}

# --- Component 2：airgap 映像 tarball（離線部署用） ---
resource "aws_imagebuilder_component" "airgap_images" {
  name     = "${local.name}-airgap-images"
  platform = "Linux"
  version  = "1.0.0"

  data = jsonencode({
    schemaVersion = "1.0"
    phases = [{
      name = "build"
      steps = [{
        name      = "DownloadAirgapImages-${var.rke2_version}"
        onFailure = "Abort"
        action = {
          name = "ExecuteBash"
          inputs = {
            commands = [
              "set -eux",
              "mkdir -p /opt/rke2-airgap",
              # airgap tarball 由 RKE2 release 提供；实测（v1.31.5+rke2r1、v1.37.3+rke2r1）
              # 正式檔名為 rke2-images.linux-amd64.tar.zst（rke2-images-amd64.tar.zst 為 404）
              "curl -fL '${local.rke2_release_dir}/rke2-images.linux-amd64.tar.zst' -o /opt/rke2-airgap/rke2-images.linux-amd64.tar.zst",
              "ls -lh /opt/rke2-airgap/",
            ]
          }
        }
      }]
    }]
  })

  tags = { Project = "hwyuan" }
}

# --- Component 3：ecr-credential-provider（放入 RKE2 預設 bin 目錄） ---
resource "aws_imagebuilder_component" "ecr_provider" {
  name     = "${local.name}-ecr-credential-provider"
  platform = "Linux"
  version  = "1.0.0"

  data = jsonencode({
    schemaVersion = "1.0"
    phases = [{
      name = "build"
      steps = [{
        name      = "InstallEcrCredentialProvider-${var.ecr_provider_version}"
        onFailure = "Abort"
        action = {
          name = "ExecuteBash"
          inputs = {
            commands = [
              "set -eux",
              "mkdir -p ${var.ecr_provider_bin_dir}",
              # 【不確定】官方來源與雜湊見 var.ecr_provider_download_url 說明
              "curl -fL '${var.ecr_provider_download_url}' -o ${var.ecr_provider_bin_dir}/ecr-credential-provider",
              "chmod 0755 ${var.ecr_provider_bin_dir}/ecr-credential-provider",
              "${var.ecr_provider_bin_dir}/ecr-credential-provider --version || true",
            ]
          }
        }
      }]
    }]
  })

  tags = { Project = "hwyuan" }
}

# --- Image Recipe：Ubuntu 24.04 ＋ 三个 component ＋ EBS ---
resource "aws_imagebuilder_image_recipe" "this" {
  name         = "${local.name}-recipe"
  version      = "1.0.0"
  parent_image = data.aws_ssm_parameter.parent_image.value

  block_device_mapping {
    device_name = "/dev/sda1"

    ebs {
      volume_size           = var.root_volume_size_gb
      volume_type           = "gp3"
      delete_on_termination = true
      encrypted             = true
    }
  }

  component {
    component_arn = aws_imagebuilder_component.install_rke2.arn

    parameter {
      name  = "rke2Version"
      value = var.rke2_version
    }
  }

  component {
    component_arn = aws_imagebuilder_component.airgap_images.arn

    parameter {
      name  = "rke2Version"
      value = var.rke2_version
    }
  }

  component {
    component_arn = aws_imagebuilder_component.ecr_provider.arn

    parameter {
      name  = "ecrProviderVersion"
      value = var.ecr_provider_version
    }
  }

  tags = { Project = "hwyuan" }
}

# --- Infrastructure Configuration：build instance（IMDSv2） ---
resource "aws_imagebuilder_infrastructure_configuration" "this" {
  name                          = "${local.name}-infra"
  description                   = "0.20a RKE2 AMI build instance"
  instance_profile_name         = var.instance_profile_name
  subnet_id                     = var.subnet_id
  security_group_ids            = var.security_group_ids
  instance_types                = var.instance_types
  terminate_instance_on_failure = var.terminate_instance_on_failure

  instance_metadata_options {
    http_tokens                 = "required"
    http_put_response_hop_limit = var.http_put_response_hop_limit
  }

  tags = { Project = "hwyuan" }
}

# --- Image Pipeline：每次建置漏洞掃描 ＋ 自動版本號 ---
resource "aws_imagebuilder_image_pipeline" "this" {
  name                             = "${local.name}-pipeline"
  image_recipe_arn                 = aws_imagebuilder_image_recipe.this.arn
  infrastructure_configuration_arn = aws_imagebuilder_infrastructure_configuration.this.arn
  status                           = "ENABLED"

  image_scanning_configuration {
    image_scanning_enabled = var.enable_image_scanning
  }

  image_tests_configuration {
    image_tests_enabled = var.image_tests_enabled
  }

  dynamic "schedule" {
    for_each = var.schedule_expression != null ? [1] : []
    content {
      pipeline_execution_start_condition = "EXTRA_MINOR_VERSIONS_EQUAL_0"
      schedule_expression                = var.schedule_expression
    }
  }

  tags = { Project = "hwyuan" }
}

# --- Distribution：最新 AMI id 寫入 SSM 參數，供 Launch Template 引用 ---
resource "aws_imagebuilder_distribution_configuration" "this" {
  name = "${local.name}-distribution"

  distribution {
    region = var.distribution_region

    ami_distribution_configuration {
      name        = "${local.name}-{{ imagebuilder:buildDate }}"
      description = "0.20a RKE2 AMI ({{ imagebuilder:buildDate }})"
    }

    ssm_parameter_configuration {
      parameter_name = var.ssm_parameter_name
      # WORKPKG-UA1 修正：API/provider 只接受小寫 "text" 或 "aws:ec2:image"；
      # 原 "TEXT" 在 plan 阶段直接報错（provider validation）。
      data_type = "text"
    }
  }

  tags = { Project = "hwyuan" }
}

output "image_pipeline_arn" {
  value       = aws_imagebuilder_image_pipeline.this.arn
  description = "0.20a Image Builder pipeline ARN"
}

output "latest_ami_ssm_parameter" {
  value       = var.ssm_parameter_name
  description = "建置成功後 AMI id 所在的 SSM 參數名（lab-cluster var.ami_id 消费端）"
}

output "component_arns" {
  value = {
    install_rke2            = aws_imagebuilder_component.install_rke2.arn
    airgap_images           = aws_imagebuilder_component.airgap_images.arn
    ecr_credential_provider = aws_imagebuilder_component.ecr_provider.arn
  }
}