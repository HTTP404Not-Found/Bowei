# 0.18 Cognito 租戶帳號池（Email 登入）
#
# 計畫另要求：Google 聯合登入【待確認】、營運者帳號池（強制 MFA + client secret）。
# 此處先實作租戶池 basic 骨架；營運者池可重複使用本模組並開啟進階參數。

variable "name" {
  description = "User pool 名稱"
  type        = string
}

variable "client_name" {
  description = "App client 名稱（Lab 現況為 hwyuan-portal-client）"
  type        = string
  default     = null
}

variable "enable_oauth" {
  description = "是否啟用 OAuth code flow（Lab 現況 client 為纯 SRP，無 OAuth flows；正式環境 SPA 才需要）"
  type        = bool
  default     = false
}

variable "callback_urls" {
  description = "OAuth callback URLs"
  type        = list(string)
  default     = []
}

variable "allowed_oauth_scopes" {
  description = "允許的 OAuth scopes"
  type        = list(string)
  default     = ["email", "openid", "profile"]
}

variable "enable_email_verification" {
  description = "是否以 Email 驗證作為登入方式"
  type        = bool
  default     = true
}

variable "enable_mfa" {
  description = "0.18 DoD：強制 MFA（TOTP）；營運者帳號池設 true，租戶池維持 false"
  type        = bool
  default     = false
}

variable "admin_create_user_only" {
  description = "0.18 DoD：不開放自行註冊（僅系統管理員建立使用者）；營運者帳號池設 true"
  type        = bool
  default     = false
}

variable "generate_secret" {
  description = "0.18 DoD：App client 是否產生 client secret（confidential client）；營運者池 true，租戶池（SPA）false"
  type        = bool
  default     = false
}

resource "aws_cognito_user_pool" "this" {
  name = var.name

  username_attributes      = ["email"]
  auto_verified_attributes = var.enable_email_verification ? ["email"] : []

  # 0.18 DoD（營運者池）：強制 MFA；OFF 時不产生 software token 區塊
  mfa_configuration = var.enable_mfa ? "ON" : "OFF"

  dynamic "software_token_mfa_configuration" {
    for_each = var.enable_mfa ? [1] : []
    content {
      enabled = true
    }
  }

  # 0.18 DoD（營運者池）：不開放自行註冊；false＝維持預設行為（租戶池可 Email 註冊）
  admin_create_user_config {
    allow_admin_create_user_only = var.admin_create_user_only
  }

  password_policy {
    minimum_length    = 12
    require_lowercase = true
    require_numbers   = true
    require_symbols   = false
    require_uppercase = true
  }

  schema {
    name                = "email"
    attribute_data_type = "String"
    required            = true
    mutable             = true
  }

  tags = {
    Project = "hwyuan"
  }
}

resource "aws_cognito_user_pool_client" "this" {
  name         = coalesce(var.client_name, "${var.name}-client")
  user_pool_id = aws_cognito_user_pool.this.id

  # 租戶池為 SPA/行動 App，不發 client secret；0.18 DoD 營運者池以 generate_secret=true 发 confidential client
  generate_secret = var.generate_secret

  allowed_oauth_flows                  = var.enable_oauth ? ["code"] : []
  allowed_oauth_flows_user_pool_client = var.enable_oauth
  allowed_oauth_scopes                 = var.enable_oauth ? var.allowed_oauth_scopes : []
  callback_urls                        = var.enable_oauth ? var.callback_urls : []
  supported_identity_providers         = ["COGNITO"]

  explicit_auth_flows = [
    "ALLOW_USER_SRP_AUTH",
    "ALLOW_REFRESH_TOKEN_AUTH",
  ]
}

output "user_pool_id" {
  value = aws_cognito_user_pool.this.id
}

output "user_pool_client_id" {
  value = aws_cognito_user_pool_client.this.id
}

output "user_pool_endpoint" {
  value = aws_cognito_user_pool.this.endpoint
}
