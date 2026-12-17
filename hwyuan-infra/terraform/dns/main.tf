# ============================================================
# 工作包 B／AP：DNS／TLS／網域（0.14 三子網域委派、0.14a ACM、1.7 萬用 DNS）
#
# 已對齊工作包 BB 用 AWS CLI＋Cloudflare API 建立的實際狀態（docs/WORKPKG-BB.md）：
#   - 父網域 hwyuan.uk 由 Cloudflare 擔任 authoritative DNS；
#   - apps／tcp／node 三個子網域各自委派到独立的 Route 53 public zone；
#   - Cloudflare 父 zone 內已有 12 筆 NS 委派記錄（每子網域 4 筆）。
#
# 本檔只寫程式碼、未 apply；BB 已建的資源用 terraform import 收編，
# 指令列於 README「import 收編」一節（本工作包只寫指令、不執行）。
# ============================================================

locals {
  # nonsensitive：token 是否提供只轉成 bool，避免敏感值流入 for_each key。
  cf_enabled      = nonsensitive(var.cloudflare_api_token != "") || var.cf_zone_id != ""
  subdomain_fqdns = { for s in var.delegated_subdomains : s => "${s}.${var.parent_domain}" }
}

# ---------- 0.14 Cloudflare 父網域 ----------

data "cloudflare_zone" "this" {
  count = local.cf_enabled && var.cf_zone_id == "" ? 1 : 0
  name  = var.parent_domain
}

locals {
  cf_zone_id = var.cf_zone_id != "" ? var.cf_zone_id : (length(data.cloudflare_zone.this) > 0 ? data.cloudflare_zone.this[0].id : "")
}

# ---------- 0.14 三個子網域的 Route 53 public zone ----------
# 每個委派子網域一個 zone；已由 CLI 建立者以 import 收編，
# 資源位址：aws_route53_zone.delegated["<label>"]（見 README）。

resource "aws_route53_zone" "delegated" {
  for_each = local.subdomain_fqdns

  name = each.value
  tags = merge(var.tags, { Subdomain = each.key })
}

# 把每個 zone 的 4 組 Route 53 NS 寫回 Cloudflare 父網域（記錄名＝子網域 label）。
# BB 已用 API 建好這 12 筆；收編方式見 README。

# WORKPKG-HG 修正：for_each key 改為靜態（"${subdomain}|${idx}"，idx 0–3），
# 不再走訪 computed 屬性 aws_route53_zone.delegated[*].name_servers 當 key。
# Route 53 public zone 恆有 4 組 NS，key 只由 var.delegated_subdomains 決定，
# 部分 state（zone 尚未全部 import）下 terraform 仍能通過設定驗證
# （WORKPKG-GD.md 結論 #2）。NS 值本身仍引用資源屬性，只作為屬性值、不當 key。

resource "cloudflare_record" "ns_delegation" {
  for_each = local.cf_enabled && length(local.cf_zone_id) > 0 ? {
    for pair in flatten([
      for s in var.delegated_subdomains : [
        for idx in range(4) : {
          key       = "${s}|${idx}"
          subdomain = s
          idx       = idx
        }
      ]
    ]) : pair.key => pair
  } : {}

  zone_id = local.cf_zone_id
  name    = each.value.subdomain
  type    = "NS"
  content = aws_route53_zone.delegated[each.value.subdomain].name_servers[each.value.idx]
  ttl     = 300
}

# ---------- 0.14a ACM 憑證（DNS 驗證） ----------
# 每張憑證可指定 validation_subdomain：驗證 CNAME 寫入該 Route 53 委派 zone
# （如 apps 憑證 → apps zone）；null → 寫入 Cloudflare 父網域（如 console 憑證）。
# 已由 CLI 建立且 ISSUED 的憑證以 import 收編（見 README）。

resource "aws_acm_certificate" "this" {
  for_each = { for c in var.acm_certificates : c.domain_name => c }

  domain_name               = each.value.domain_name
  subject_alternative_names = each.value.subject_alternative_names
  validation_method         = "DNS"
  tags                      = var.tags

  lifecycle {
    create_before_destroy = true
  }
}

locals {
  # WORKPKG-HG（修 WORKPKG-GD 結論 #2／#5／#6）：
  # for_each key 一律取自 var（靜態設定值），不再走訪資源 computed 屬性
  # domain_validation_options——否則憑證未入 state 時 key 為 unknown，
  # terraform import／plan 會回 Invalid for_each argument。
  # 驗證網域清單＝憑證主網域＋SAN（皆為設定值）；name／type／value 才引用
  # dvo（以 domain_name 精確匹配），值未知不影響 key 的靜態性。
  acm_validation_raw = flatten([
    for c in var.acm_certificates : [
      for vd in concat([c.domain_name], c.subject_alternative_names) : {
        key                  = "${c.domain_name}|${vd}"
        cert                 = c.domain_name
        validation_subdomain = c.validation_subdomain
        name                 = try(one([for d in aws_acm_certificate.this[c.domain_name].domain_validation_options : d.resource_record_name if d.domain_name == vd]), null)
        type                 = try(one([for d in aws_acm_certificate.this[c.domain_name].domain_validation_options : d.resource_record_type if d.domain_name == vd]), null)
        value                = try(one([for d in aws_acm_certificate.this[c.domain_name].domain_validation_options : d.resource_record_value if d.domain_name == vd]), null)
      }
    ]
  ])

  # 同名記錄去重（WORKPKG-GD 結論 #6）：apps 憑證的 apps.hwyuan.uk 與
  # *.apps.hwyuan.uk 兩個 validation option 共用同一組 CNAME，若不去重會
  # 產生 2 個 name／records 完全相同的 aws_route53_record（allow_overwrite=true
  # 下互相覆寫）。以 (name,type) 保留第一筆；name 未知（憑證未入 state）時
  # 全部保留，key 仍為靜態，不影響 for_each 合法性。
  acm_validation = {
    for i, e in local.acm_validation_raw : e.key => e
    if i == 0 || try(
      index([for j, p in local.acm_validation_raw : "${p.name}|${p.type}" if j < i], "${e.name}|${e.type}"),
      null,
    ) == null
  }
}

resource "aws_route53_record" "acm_validation" {
  for_each = { for v in local.acm_validation : v.key => v if v.validation_subdomain != null }

  zone_id         = aws_route53_zone.delegated[each.value.validation_subdomain].zone_id
  name            = each.value.name
  type            = each.value.type
  records         = [each.value.value]
  ttl             = 60
  allow_overwrite = true
}

resource "cloudflare_record" "acm_validation" {
  for_each = {
    for v in local.acm_validation : v.key => v
    if v.validation_subdomain == null && local.cf_enabled && length(local.cf_zone_id) > 0
  }

  zone_id = local.cf_zone_id
  # WORKPKG-UA1 修正：d.resource_record_name 是含尾點的完整 FQDN（例
  # _975f....admin.hwyuan.uk.），但 Cloudflare 記錄的 name 为相對名稱
  # （_975f....admin）；直接沿用 FQDN 會與已收編 state 的 name 不符，
  # plan 出現「forces replacement」。此處去掉尾點與父網域後綴。
  # （Route53 側 aws_route53_record 仍用完整 FQDN，不改。）
  name    = trimsuffix(trimsuffix(each.value.name, "."), ".${var.parent_domain}")
  type    = each.value.type
  content = each.value.value
  ttl     = 60
}

resource "aws_acm_certificate_validation" "this" {
  for_each = { for c in var.acm_certificates : c.domain_name => c }

  certificate_arn = aws_acm_certificate.this[each.key].arn
  # WORKPKG-HG 修正（WORKPKG-GD 結論 #6）：dvo 的 resource_record_name 本身已是
  # 含尾點的完整 FQDN（例 _4adcf...console.hwyuan.uk.），不得再拼 parent_domain，
  # 否則產生 _....hwyuan.uk..hwyuan.uk 雙後綴。
  validation_record_fqdns = concat(
    [for k, r in aws_route53_record.acm_validation : r.fqdn if startswith(k, "${each.key}|")],
    [for v in local.acm_validation : v.name if v.cert == each.key && v.validation_subdomain == null],
  )
}

# ---------- 1.7 萬用 DNS ----------

# *.apps.hwyuan.uk → 公網 NLB ALIAS（1.5 產出回填）。
# 寫入 apps 委派 zone（記錄名 "*"）；require delegated_subdomains 含 "apps"。
# ALIAS（而非 CNAME）是 Route 53 對 NLB 的標準做法：免費、自動跟隨 NLB IP 變化。

resource "aws_route53_record" "apps_wildcard_alias" {
  count = var.apps_wildcard_alias != null ? 1 : 0

  zone_id = aws_route53_zone.delegated["apps"].zone_id
  name    = "*"
  type    = "A"

  alias {
    name                   = var.apps_wildcard_alias.nlb_dns_name
    zone_id                = var.apps_wildcard_alias.nlb_zone_id
    evaluate_target_health = true
  }
}

# 通用萬用記錄：zone_subdomain 有值 → 寫入該 Route 53 委派 zone；
# null → 寫入 Cloudflare 父網域。

resource "aws_route53_record" "wildcard" {
  for_each = {
    for wr in var.wildcard_records : "${wr.name}-${wr.type}" => wr
    if wr.zone_subdomain != null
  }

  zone_id = aws_route53_zone.delegated[each.value.zone_subdomain].zone_id
  name    = each.value.name
  type    = each.value.type
  records = each.value.values
  ttl     = each.value.ttl
}

resource "cloudflare_record" "wildcard" {
  for_each = {
    for wr in var.wildcard_records : "${wr.name}-${wr.type}" => wr
    if wr.zone_subdomain == null && local.cf_enabled
  }

  zone_id = local.cf_zone_id
  name    = each.value.name
  type    = each.value.type
  content = join(",", each.value.values)
  ttl     = each.value.ttl
}