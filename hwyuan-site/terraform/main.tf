# hwyuan 介紹網站（cloud.hwyuan.uk）：私有 S3 ＋ CloudFront（OAC）＋ ACM
# 對應任務 1.65。只建立基礎設施，不涉及套用（apply）。
# 注意：CloudFront 需要的 ACM 憑證必須在 us-east-1，故用 provider alias。

terraform {
  required_version = ">= 1.5"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }
}

# 主區域：S3 bucket 所在區域（見 variables.tf 的 aws_region）
provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project   = "hwyuan-site"
      ManagedBy = "terraform"
    }
  }
}

# CloudFront 憑證固定放 us-east-1（AWS 限制）
provider "aws" {
  alias  = "us_east_1"
  region = "us-east-1"

  default_tags {
    tags = {
      Project   = "hwyuan-site"
      ManagedBy = "terraform"
    }
  }
}

# 隨機後綴，確保 bucket 名稱全域唯一
resource "random_string" "bucket_suffix" {
  length  = 6
  lower   = true
  numeric = true
  special = false
  upper   = false
}

# ---------- S3：私有 bucket ----------

resource "aws_s3_bucket" "site" {
  bucket = "hwyuan-site-${random_string.bucket_suffix.id}"
}

# 封鎖所有公開存取（DoD：直接用 S3 網址存取被拒）
resource "aws_s3_bucket_public_access_block" "site" {
  bucket = aws_s3_bucket.site.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "site" {
  bucket = aws_s3_bucket.site.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "site" {
  bucket = aws_s3_bucket.site.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# ---------- CloudFront：OAC ----------

resource "aws_cloudfront_origin_access_control" "site" {
  name                              = "hwyuan-site-oac"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

# 只允許這個 distribution 經 OAC 讀取物件；其他來源（含匿名）一律拒絕
resource "aws_s3_bucket_policy" "site_oac_only" {
  bucket = aws_s3_bucket.site.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "AllowCloudFrontOACRead"
        Effect    = "Allow"
        Principal = { Service = "cloudfront.amazonaws.com" }
        Action    = "s3:GetObject"
        Resource  = "${aws_s3_bucket.site.arn}/*"
        Condition = {
          StringEquals = {
            "AWS:SourceArn" = aws_cloudfront_distribution.site.arn
          }
        }
      }
    ]
  })
}

# ---------- 回應標頭政策：CSP、HSTS、nosniff、Referrer-Policy ----------
# 網站無 JavaScript、無外部資源（見 deploy.yml 的檢查），
# 所以 script-src 'none'；樣式與字型都是 'self'。

resource "aws_cloudfront_response_headers_policy" "site_security" {
  name = "hwyuan-site-security-headers"

  security_headers_config {
    strict_transport_security {
      access_control_max_age_sec = 31536000
      include_subdomains         = true
      preload                    = true
      override                   = true
    }

    content_type_options {
      override = true # X-Content-Type-Options: nosniff
    }

    referrer_policy {
      referrer_policy = "strict-origin-when-cross-origin"
      override        = true
    }

    frame_options {
      frame_option = "DENY"
      override     = true
    }

    xss_protection {
      mode_block = true
      override   = true
      protection = true
      report_uri = null
    }
  }

  custom_headers_config {
    items {
      header   = "Content-Security-Policy"
      value    = "default-src 'self'; script-src 'none'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'none'; base-uri 'self'; form-action 'none'; frame-ancestors 'none'"
      override = true
    }
  }
}

# ---------- ACM 憑證（us-east-1，DNS 驗證） ----------

resource "aws_acm_certificate" "site" {
  provider          = aws.us_east_1
  domain_name       = var.domain_name
  validation_method = "DNS"

  lifecycle {
    create_before_destroy = true
  }
}

# Cloudflare 需建立的驗證 CNAME：見 outputs.tf 的 acm_validation_records。
# Terraform 不管理 Cloudflare DNS；CNAME 建立後憑證才會通過驗證。
# （不放入 aws_acm_certificate_validation，避免 apply 卡在等待 DNS 生效。）

# ---------- CloudFront Distribution ----------

resource "aws_cloudfront_distribution" "site" {
  enabled             = true
  is_ipv6_enabled     = true
  comment             = "hwyuan 介紹網站 cloud.hwyuan.uk"
  default_root_object = "index.html"
  aliases             = [var.domain_name]
  price_class         = "PriceClass_100" # 只在北美／歐洲邊際節點；臺灣流量延遲可接受，如需可改

  origin {
    origin_id                = "s3-hwyuan-site"
    domain_name              = aws_s3_bucket.site.bucket_regional_domain_name
    origin_access_control_id = aws_cloudfront_origin_access_control.site.id
  }

  default_cache_behavior {
    target_origin_id       = "s3-hwyuan-site"
    viewer_protocol_policy = "redirect-to-https" # HTTP → HTTPS 轉址
    allowed_methods        = ["GET", "HEAD"]
    cached_methods         = ["GET", "HEAD"]
    compress               = true

    response_headers_policy_id = aws_cloudfront_response_headers_policy.site_security.id

    min_ttl     = 0
    default_ttl = 300 # HTML 短快取（與 deploy.yml 的 cache-control 一致）
    max_ttl     = 3600
  }

  # 403／404 都導到 /404.html，且回 404 狀態碼
  custom_error_response {
    error_code         = 403
    response_code      = 404
    response_page_path = "/404.html"
  }

  custom_error_response {
    error_code         = 404
    response_code      = 404
    response_page_path = "/404.html"
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    acm_certificate_arn      = aws_acm_certificate.site.arn
    ssl_support_method       = "sni-only"
    minimum_protocol_version = "TLSv1.2_2021" # TLS 1.2
  }
}