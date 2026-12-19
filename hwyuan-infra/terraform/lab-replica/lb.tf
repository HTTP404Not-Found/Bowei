# 與線上一致的 console ALB（掛 WAF 的那個）與 apps NLB。
# 線上這兩個是 2026-12 手動建的（task BH-1.6），Traefik Service 的 NLB（k8s-traefik-traefik-*）由 alb-controller 建，不在此。
# 對照：docs/LIVE-AWS-SNAPSHOT-2026-12-19.md

locals {
  lb_azs     = toset(["a", "b", "c"]) # 線上 ALB/NLB 掛在 a、b、c 三個子網路
  workers    = { for k, v in var.nodes : k => v if v.role == "worker" }
  lb_subnets = [for z in data.aws_subnet.lb : z.id]
}

data "aws_subnet" "lb" {
  for_each          = local.lb_azs
  vpc_id            = data.aws_vpc.default.id
  availability_zone = "${var.region}${each.key}"
  default_for_az    = true
}

# ───────────── 安全群組 ─────────────
resource "aws_security_group" "console_alb" {
  name        = "${var.name_prefix}-console-alb-sg"
  description = "console/admin ALB: 80/443 inbound"
  vpc_id      = data.aws_vpc.default.id
  tags        = { Name = "${var.name_prefix}-console-alb-sg", task = "BH-1.6" }
}

resource "aws_security_group" "apps_nlb" {
  name        = "${var.name_prefix}-apps-nlb-sg"
  description = "Traefik public NLB 80/443"
  vpc_id      = data.aws_vpc.default.id
}

resource "aws_vpc_security_group_ingress_rule" "alb_80" {
  security_group_id = aws_security_group.console_alb.id
  ip_protocol       = "tcp"
  from_port         = 80
  to_port           = 80
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_ingress_rule" "alb_443" {
  security_group_id = aws_security_group.console_alb.id
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_egress_rule" "alb_all" {
  security_group_id = aws_security_group.console_alb.id
  ip_protocol       = "-1"
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_ingress_rule" "nlb_80" {
  security_group_id = aws_security_group.apps_nlb.id
  ip_protocol       = "tcp"
  from_port         = 80
  to_port           = 80
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_ingress_rule" "nlb_443" {
  security_group_id = aws_security_group.apps_nlb.id
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_egress_rule" "nlb_all" {
  security_group_id = aws_security_group.apps_nlb.id
  ip_protocol       = "-1"
  cidr_ipv4         = "0.0.0.0/0"
}

# 節點 SG 的 LB 來源規則（線上 hwyuan-lab-sg 的 8443／30091／30879）
resource "aws_vpc_security_group_ingress_rule" "node_8443_from_alb" {
  security_group_id            = aws_security_group.node.id
  ip_protocol                  = "tcp"
  from_port                    = 8443
  to_port                      = 8443
  referenced_security_group_id = aws_security_group.console_alb.id
}

resource "aws_vpc_security_group_ingress_rule" "node_30091_from_nlb" {
  security_group_id            = aws_security_group.node.id
  ip_protocol                  = "tcp"
  from_port                    = 30091
  to_port                      = 30091
  referenced_security_group_id = aws_security_group.apps_nlb.id
}

resource "aws_vpc_security_group_ingress_rule" "node_30091_from_alb" {
  security_group_id            = aws_security_group.node.id
  ip_protocol                  = "tcp"
  from_port                    = 30091
  to_port                      = 30091
  referenced_security_group_id = aws_security_group.console_alb.id
}

resource "aws_vpc_security_group_ingress_rule" "node_30879_from_nlb" {
  security_group_id            = aws_security_group.node.id
  ip_protocol                  = "tcp"
  from_port                    = 30879
  to_port                      = 30879
  referenced_security_group_id = aws_security_group.apps_nlb.id
}

# 專屬節點 SG（UA3 1.25）：只收節點 SG／自己；出站限 6443、9345、53、443
resource "aws_security_group" "dedicated" {
  name        = "${var.name_prefix}-dedicated-nodes-sg"
  description = "UA3 1.25 dedicated node SG: ingress from lab SG/self only"
  vpc_id      = data.aws_vpc.default.id
  tags        = { Managed = "ua3-tf-harness", Project = "hwyuan", Task = "1.25" }
}

resource "aws_vpc_security_group_ingress_rule" "ded_from_node" {
  security_group_id            = aws_security_group.dedicated.id
  ip_protocol                  = "-1"
  referenced_security_group_id = aws_security_group.node.id
}

resource "aws_vpc_security_group_ingress_rule" "ded_self" {
  security_group_id            = aws_security_group.dedicated.id
  ip_protocol                  = "-1"
  referenced_security_group_id = aws_security_group.dedicated.id
}

resource "aws_vpc_security_group_egress_rule" "ded_6443" {
  security_group_id            = aws_security_group.dedicated.id
  ip_protocol                  = "tcp"
  from_port                    = 6443
  to_port                      = 6443
  referenced_security_group_id = aws_security_group.node.id
}

resource "aws_vpc_security_group_egress_rule" "ded_9345" {
  security_group_id            = aws_security_group.dedicated.id
  ip_protocol                  = "tcp"
  from_port                    = 9345
  to_port                      = 9345
  referenced_security_group_id = aws_security_group.node.id
}

resource "aws_vpc_security_group_egress_rule" "ded_dns_tcp" {
  security_group_id = aws_security_group.dedicated.id
  ip_protocol       = "tcp"
  from_port         = 53
  to_port           = 53
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_egress_rule" "ded_dns_udp" {
  security_group_id = aws_security_group.dedicated.id
  ip_protocol       = "udp"
  from_port         = 53
  to_port           = 53
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_egress_rule" "ded_443" {
  security_group_id = aws_security_group.dedicated.id
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  cidr_ipv4         = "0.0.0.0/0"
}

# ───────────── console ALB ─────────────
resource "aws_lb" "console" {
  name               = "${var.name_prefix}-console-alb"
  load_balancer_type = "application"
  internal           = false
  security_groups    = [aws_security_group.console_alb.id]
  subnets            = local.lb_subnets

  idle_timeout                     = 60
  enable_http2                     = true
  enable_cross_zone_load_balancing = true
  drop_invalid_header_fields       = false

  tags = { Name = "${var.name_prefix}-console-alb", task = "BH-1.6" }
}

locals {
  alb_tgs = {
    "hwyuan-console-tg-http"    = { port = 30090, proto = "HTTP", hc_proto = "HTTP", hc_port = "traffic-port", matcher = "200-399" }
    "hwyuan-console-traefik-tg" = { port = 30091, proto = "HTTPS", hc_proto = "HTTPS", hc_port = "30091", matcher = "200,404" }
    "hwyuan-admin-tg"           = { port = 30091, proto = "HTTPS", hc_proto = "HTTPS", hc_port = "traffic-port", matcher = "200,404" }
    "hwyuan-admin-traefik-tg"   = { port = 8443, proto = "HTTPS", hc_proto = "HTTPS", hc_port = "8443", matcher = "200,404" }
  }
}

resource "aws_lb_target_group" "alb" {
  for_each    = local.alb_tgs
  name        = each.key
  port        = each.value.port
  protocol    = each.value.proto
  target_type = "ip"
  vpc_id      = data.aws_vpc.default.id

  health_check {
    protocol            = each.value.hc_proto
    port                = each.value.hc_port
    path                = "/"
    interval            = 30
    healthy_threshold   = 5
    unhealthy_threshold = 2
    matcher             = each.value.matcher
  }
}

# 目標：worker 節點私有 IP（admin-traefik-tg 例外，只指 control 的 8443 hostNetwork traefik-admin）
resource "aws_lb_target_group_attachment" "alb_workers" {
  for_each = {
    for p in setproduct(["hwyuan-console-tg-http", "hwyuan-console-traefik-tg", "hwyuan-admin-tg"], keys(local.workers)) :
    "${p[0]}|${p[1]}" => { tg = p[0], node = p[1] }
  }
  target_group_arn = aws_lb_target_group.alb[each.value.tg].arn
  target_id        = aws_instance.node[each.value.node].private_ip
  port             = local.alb_tgs[each.value.tg].port
}

resource "aws_lb_target_group_attachment" "alb_admin_traefik" {
  target_group_arn = aws_lb_target_group.alb["hwyuan-admin-traefik-tg"].arn
  target_id        = aws_instance.control[local.control_name].private_ip
  port             = 8443
}

resource "aws_lb_listener" "https" {
  load_balancer_arn = aws_lb.console.arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = var.console_cert_arn
  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.alb["hwyuan-console-tg-http"].arn
  }
}

resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.console.arn
  port              = 80
  protocol          = "HTTP"
  default_action {
    type = "redirect"
    redirect {
      protocol    = "HTTPS"
      port        = "443"
      host        = "#{host}"
      path        = "/#{path}"
      query       = "#{query}"
      status_code = "HTTP_301"
    }
  }
}

# 1 admin 站：Cognito 登入 → traefik-admin
resource "aws_lb_listener_rule" "admin" {
  listener_arn = aws_lb_listener.https.arn
  priority     = 1
  condition {
    host_header {
      values = [var.admin_host]
    }
  }
  action {
    type  = "authenticate-cognito"
    order = 1
    authenticate_cognito {
      user_pool_arn              = var.operators_user_pool_arn
      user_pool_client_id        = var.operators_client_id
      user_pool_domain           = var.operators_domain_prefix
      scope                      = "openid email profile"
      session_timeout            = 86400
      on_unauthenticated_request = "authenticate"
    }
  }
  action {
    type             = "forward"
    order            = 2
    target_group_arn = aws_lb_target_group.alb["hwyuan-admin-traefik-tg"].arn
  }
}

# 2 grafana
resource "aws_lb_listener_rule" "grafana" {
  listener_arn = aws_lb_listener.https.arn
  priority     = 2
  condition {
    host_header {
      values = [var.grafana_host]
    }
  }
  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.alb["hwyuan-admin-tg"].arn
  }
}

# 3 console 站的後台路徑一律 403
resource "aws_lb_listener_rule" "console_admin_deny" {
  listener_arn = aws_lb_listener.https.arn
  priority     = 3
  condition {
    host_header {
      values = [var.console_host]
    }
  }
  condition {
    path_pattern {
      values = ["/admin*", "/api/v1/admin*", "/v1/admin*"]
    }
  }
  action {
    type = "fixed-response"
    fixed_response {
      content_type = "text/plain"
      message_body = "403 Forbidden"
      status_code  = "403"
    }
  }
}

# 4 console 站 → traefik
resource "aws_lb_listener_rule" "console" {
  listener_arn = aws_lb_listener.https.arn
  priority     = 4
  condition {
    host_header {
      values = [var.console_host]
    }
  }
  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.alb["hwyuan-console-traefik-tg"].arn
  }
}

# 100 其他 Host 一律 403
resource "aws_lb_listener_rule" "catch_all" {
  listener_arn = aws_lb_listener.https.arn
  priority     = 100
  condition {
    path_pattern {
      values = ["*"]
    }
  }
  action {
    type = "fixed-response"
    fixed_response {
      content_type = "text/plain"
      message_body = "403 Forbidden"
      status_code  = "403"
    }
  }
}

# ───────────── apps NLB（公網 80/443 → Traefik NodePort）─────────────
resource "aws_lb" "apps" {
  name               = "${var.name_prefix}-apps-nlb"
  load_balancer_type = "network"
  internal           = false
  security_groups    = [aws_security_group.apps_nlb.id]
  subnets            = [for k in ["a", "b", "c"] : data.aws_subnet.lb[k].id]
}

resource "aws_lb_target_group" "traefik_80" {
  name        = "${var.name_prefix}-traefik-80"
  port        = 30879
  protocol    = "TCP"
  target_type = "ip"
  vpc_id      = data.aws_vpc.default.id
  health_check {
    protocol            = "TCP"
    port                = "30879"
    interval            = 30
    healthy_threshold   = 5
    unhealthy_threshold = 2
  }
}

resource "aws_lb_target_group" "traefik_443" {
  name        = "${var.name_prefix}-traefik-443"
  port        = 30091
  protocol    = "TCP"
  target_type = "ip"
  vpc_id      = data.aws_vpc.default.id
  health_check {
    protocol            = "TCP"
    port                = "30091"
    interval            = 30
    healthy_threshold   = 5
    unhealthy_threshold = 2
  }
}

resource "aws_lb_target_group_attachment" "traefik_80" {
  for_each         = local.workers
  target_group_arn = aws_lb_target_group.traefik_80.arn
  target_id        = aws_instance.node[each.key].private_ip
  port             = 30879
}

resource "aws_lb_target_group_attachment" "traefik_443" {
  for_each         = local.workers
  target_group_arn = aws_lb_target_group.traefik_443.arn
  target_id        = aws_instance.node[each.key].private_ip
  port             = 30091
}

resource "aws_lb_listener" "apps_80" {
  load_balancer_arn = aws_lb.apps.arn
  port              = 80
  protocol          = "TCP"
  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.traefik_80.arn
  }
}

resource "aws_lb_listener" "apps_443" {
  load_balancer_arn = aws_lb.apps.arn
  port              = 443
  protocol          = "TCP"
  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.traefik_443.arn
  }
}
