#!/usr/bin/env python3
"""產生首頁用的 AWS 架構圖 site/assets/diagrams/aws-poster.svg。

圖示來自 AWS 官方 Architecture Icons（npm 套件 aws-svg-icons，2021-07-30 版）。
用法：python3 tools/render_poster.py <圖示資料夾 Architecture-Service-Icons_07302021> [輸出 svg]
實線 = 已部署；虛線 = 被 Learner Lab 擋住（只畫出位置）。
"""
import html
import re
import sys
from pathlib import Path

ICON_ROOT = Path(sys.argv[1])
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent.parent / "site/assets/diagrams/aws-poster.svg"

ICONS = {
    "r53": "Arch_Networking-Content-Delivery/48/Arch_Amazon-Route-53_48.svg",
    "elb": "Arch_Networking-Content-Delivery/48/Arch_Elastic-Load-Balancing_48.svg",
    "waf": "Arch_Security-Identity-Compliance/48/Arch_AWS-WAF_48.svg",
    "cog": "Arch_Security-Identity-Compliance/48/Arch_Amazon-Cognito_48.svg",
    "cf": "Arch_Networking-Content-Delivery/48/Arch_Amazon-CloudFront_48.svg",
    "ec2": "Arch_Compute/48/Arch_Amazon-EC2_48.svg",
    "rds": "Arch_Database/48/Arch_Amazon-RDS_48.svg",
    "ecr": "Arch_Containers/48/Arch_Amazon-Elastic-Container-Registry_48.svg",
    "apigw": "Arch_App-Integration/Arch_48/Arch_ Amazon-API-Gateway_48.svg",
    "lam": "Arch_Compute/48/Arch_AWS-Lambda_48.svg",
    "ddb": "Arch_Database/48/Arch_Amazon-DynamoDB_48.svg",
    "sfn": "Arch_App-Integration/Arch_48/Arch_AWS-Step-Functions_48.svg",
    "cfn": "Arch_Management-Governance/48/Arch_AWS-CloudFormation_48.svg",
    "s3": "Arch_Storage/48/Arch_Amazon-Simple-Storage-Service_48.svg",
    "bak": "Arch_Storage/48/Arch_AWS-Backup_48.svg",
    "iam": "Arch_Security-Identity-Compliance/48/Arch_AWS-Identity-and-Access-Management_48.svg",
    "sm": "Arch_Security-Identity-Compliance/48/Arch_AWS-Secrets-Manager_48.svg",
    "ct": "Arch_Management-Governance/48/Arch_AWS-CloudTrail_48.svg",
    "gd": "Arch_Security-Identity-Compliance/48/Arch_Amazon-GuardDuty_48.svg",
    "bud": "Arch_AWS-Cost-Management/48/Arch_AWS-Budgets_48.svg",
    "ce": "Arch_AWS-Cost-Management/48/Arch_AWS-Cost-Explorer_48.svg",
}


def icon_body(key: str) -> str:
    raw = (ICON_ROOT / ICONS[key]).read_text(encoding="utf-8")
    inner = re.search(r"<svg[^>]*>(.*)</svg>", raw, re.S).group(1)
    inner = re.sub(r"<title>.*?</title>|<desc>.*?</desc>|<!--.*?-->", "", inner, flags=re.S)
    # 每個圖示的 gradient id 加前綴，避免合併後互相覆蓋
    inner = re.sub(r'id="(linearGradient-\d+)"', rf'id="{key}-\1"', inner)
    inner = re.sub(r'url\(#(linearGradient-\d+)\)', rf'url(#{key}-\1)', inner)
    inner = re.sub(r'xlink:href="#(linearGradient-\d+)"', rf'xlink:href="#{key}-\1"', inner)
    return inner.strip()


W, H = 1500, 850
parts: list[str] = []
add = parts.append


def group(x, y, w, h, title, stroke="#7C8BA8", fill="none", dash="", tcolor="#34405C", right=False):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{fill}" stroke="{stroke}" stroke-width="1.6"{d}/>')
    tx, anc = (x + w - 16, "end") if right else (x + 16, "start")
    add(f'<text x="{tx}" y="{y+26}" font-size="15" font-weight="700" text-anchor="{anc}" fill="{tcolor}">{html.escape(title)}</text>')


def node(key, cx, y, name, sub="", dashed=False):
    x = cx - 28
    op = ' opacity="0.45"' if dashed else ""
    add(f'<g transform="translate({x},{y}) scale(0.875)"{op}>{icon_body(key)}</g>')
    if dashed:
        add(f'<rect x="{x-6}" y="{y-6}" width="68" height="68" rx="8" fill="none" stroke="#B45309" stroke-width="1.6" stroke-dasharray="5 4"/>')
    add(f'<text x="{cx}" y="{y+76}" font-size="13" font-weight="700" text-anchor="middle" fill="#15212C">{html.escape(name)}</text>')
    for i, line in enumerate(filter(None, sub.split("|"))):
        add(f'<text x="{cx}" y="{y+92+i*15}" font-size="11.5" text-anchor="middle" fill="#5A6A77">{html.escape(line)}</text>')


def badge(n, x, y):
    add(f'<circle cx="{x}" cy="{y}" r="11" fill="#0A1020"/><text x="{x}" y="{y+4.5}" font-size="12.5" font-weight="700" text-anchor="middle" fill="#fff">{n}</text>')


def arrow(d, dashed=False, color="#34405C"):
    da = ' stroke-dasharray="6 5"' if dashed else ""
    add(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="1.8"{da} marker-end="url(#ah)"/>')


add(f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-labelledby="t d" font-family="\'Noto Sans TC\',\'PingFang TC\',\'Microsoft JhengHei\',system-ui,sans-serif">')
add('<title id="t">hwyuan Cloud 的 AWS 架構與請求流程</title>')
add('<desc id="d">使用者經 Route 53、ALB 加 WAF、Cognito 登入後進入 RKE2 叢集上的 portal，資料存 RDS，映像存 ECR。另有一組由 CloudFormation 建立的 API Gateway、Lambda、DynamoDB、Step Functions 示範 API，以及 IAM、Secrets Manager、CloudTrail、GuardDuty、Budgets、Cost Explorer 等安全與營運服務。</desc>')
add('<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#34405C"/></marker></defs>')
add(f'<rect width="{W}" height="{H}" fill="#fff"/>')

# 外框
group(190, 14, 1296, 800, "AWS Cloud · us-west-2（AWS Academy Learner Lab，全部以 LabRole 運作）", stroke="#232F3E", tcolor="#232F3E")
group(10, 170, 160, 560, "使用者與工具", stroke="#9AA6BD", dash="6 5")

# 左欄
def person(cy, name, sub):
    add(f'<circle cx="90" cy="{cy-14}" r="15" fill="#5B7CFF"/><path d="M60 {cy+30}a30 26 0 0 1 60 0z" fill="#5B7CFF"/>')
    add(f'<text x="90" y="{cy+50}" font-size="13" font-weight="700" text-anchor="middle" fill="#15212C">{name}</text>')
    add(f'<text x="90" y="{cy+66}" font-size="11.5" text-anchor="middle" fill="#5A6A77">{sub}</text>')
person(270, "使用者", "瀏覽器、docker")
person(470, "營運者", "admin 入口")
add('<rect x="58" y="636" width="64" height="48" rx="8" fill="#24292F"/><text x="90" y="667" font-size="20" font-weight="700" text-anchor="middle" fill="#fff">GH</text>')
add('<text x="90" y="702" font-size="13" font-weight="700" text-anchor="middle" fill="#15212C">GitHub Actions</text><text x="90" y="718" font-size="11.5" text-anchor="middle" fill="#5A6A77">CI/CD、GitOps</text>')

# 入口與驗證
group(214, 62, 690, 200, "入口與驗證")
node("r53", 284, 100, "Route 53", "hwyuan.uk 網域")
node("elb", 440, 100, "ALB", "console 入口")
node("waf", 566, 100, "WAF", "hwyuan-console-waf")
node("cog", 706, 100, "Cognito", "租戶池｜營運者池")
node("cf", 846, 100, "CloudFront", "Lab 拒絕|改用 Cloudflare", dashed=True)

# VPC
group(214, 290, 690, 300, "VPC · 私有子網路（節點沒有公開 IP）", stroke="#248814", tcolor="#1D6F10", right=True)
node("ec2", 320, 336, "RKE2 叢集（EC2）", "1 控制＋5 工作節點|租戶應用在 Kata microVM")
node("rds", 790, 336, "RDS PostgreSQL", "Multi-AZ｜portal 資料庫")
node("ecr", 560, 436, "ECR", "平台與租戶映像")
add('<text x="560" y="568" font-size="12" text-anchor="middle" fill="#5A6A77">Argo CD 以 GitOps 同步 30 多個平台元件</text>')

# 示範 API（CloudFormation）
group(932, 62, 540, 290, "示範 API · CloudFormation stack「hwyuan-demo」", stroke="#C7511F", tcolor="#C7511F")
node("apigw", 1000, 100, "API Gateway", "REST｜GET、POST /items")
node("lam", 1170, 100, "Lambda", "hwyuan-demo-items")
node("ddb", 1340, 100, "DynamoDB", "hwyuan-demo-items")
node("sfn", 1170, 238, "Step Functions", "hwyuan-demo-flow（呼叫同一個 Lambda）")
node("cfn", 1340, 238, "CloudFormation", "建立資料表與流程")

# 儲存與備份
group(932, 376, 540, 214, "儲存與備份", stroke="#3F8624", tcolor="#2F6B1B")
node("s3", 1030, 416, "S3", "etcd 快照、artifacts|日誌（全部封鎖公開）")
node("bak", 1260, 416, "AWS Backup", "RDS／EBS 備份、跨區還原|另有 Velero")

# 安全與營運
group(214, 616, 1258, 176, "安全與營運", stroke="#DD344C", fill="#FFF7F8", tcolor="#C21F39")
node("iam", 300, 664, "IAM · STS", "LabRole／暫時憑證")
node("sm", 470, 664, "Secrets Manager", "資料庫密碼、token")
node("ct", 640, 664, "CloudTrail", "hwyuan-trail → S3")
node("gd", 810, 664, "GuardDuty", "威脅偵測，告警走 SNS")
node("bud", 980, 664, "Budgets", "hwyuan-monthly 預算")
node("ce", 1150, 664, "Cost Explorer", "用腳本查詢費用")
add('<text x="1330" y="700" font-size="12" fill="#5A6A77">Pricing API 被 Lab</text><text x="1330" y="716" font-size="12" fill="#5A6A77">拒絕，改用文件估算</text>')

# 流程箭頭
arrow("M122 270 H196 V130 H250")           # 1 使用者 → Route 53
arrow("M322 128 H400")                       # 2 → ALB
arrow("M480 128 H520")                       # ALB → WAF (同一組)
arrow("M610 128 H664", False)                # → Cognito
arrow("M440 206 V290 H320 V330")            # 4 ALB → 叢集
arrow("M356 364 H732")                       # 5 叢集 → RDS
arrow("M122 662 H150 V606 H700 V468 H598", True)  # 6 GitHub → ECR (推映像)
arrow("M532 466 H236 V360 H288", False)       # ECR → 叢集（拉映像）
arrow("M122 470 H170 V50 H918 V128 H968")         # 7 API 用戶端 → API Gateway
arrow("M1056 128 H1114")                     # 8 → Lambda
arrow("M1226 128 H1284")                     # 9 → DynamoDB
arrow("M1170 232 V196", True)               # Step Functions → Lambda
arrow("M1290 266 H1230", True)              # CloudFormation → 資料表（示意）
for n, x, y in [(1, 160, 262), (2, 360, 118), (3, 640, 118), (4, 440, 250), (5, 540, 364), (6, 456, 604), (7, 900, 50), (8, 1085, 118), (9, 1255, 118)]:
    badge(n, x, y)

add('<g font-size="12" fill="#5A6A77"><text x="1000" y="836" text-anchor="end">實線＝已部署　</text><rect x="1010" y="826" width="22" height="12" fill="none" stroke="#B45309" stroke-width="1.6" stroke-dasharray="5 4"/><text x="1040" y="836">虛線＝Learner Lab 拒絕</text></g>')
add("</svg>")
OUT.write_text("\n".join(parts), encoding="utf-8")
print("wrote", OUT, OUT.stat().st_size, "bytes")
