
# -*- coding: utf-8 -*-
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
import os

NAVY = RGBColor(0x23, 0x2F, 0x3E)
ORANGE = RGBColor(0xFF, 0x99, 0x00)
BLUE = RGBColor(0x14, 0x6E, 0xB4)
TEAL = RGBColor(0x0F, 0x8B, 0x8D)
GREEN = RGBColor(0x3F, 0x86, 0x24)
RED = RGBColor(0xDD, 0x34, 0x4C)
GRAY = RGBColor(0x5A, 0x66, 0x77)
LIGHT = RGBColor(0xF4, 0xF6, 0xF9)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
LINE = RGBColor(0xD9, 0xDE, 0xE6)
FONT = "Noto Sans TC"

W = Inches(13.333); H = Inches(7.5)

prs = Presentation()
prs.slide_width = W; prs.slide_height = H
BLANK = prs.slide_layouts[6]

def new_slide(bg=LIGHT):
    s = prs.slides.add_slide(BLANK)
    fill = s.background.fill; fill.solid(); fill.fore_color.rgb = bg
    return s

def rect(s, l, t, w, h, color, shape=MSO_SHAPE.RECTANGLE, line=None, lw=0.75, radius=None):
    sp = s.shapes.add_shape(shape, l, t, w, h)
    sp.fill.solid(); sp.fill.fore_color.rgb = color
    if line is None:
        sp.line.fill.background()
    else:
        sp.line.color.rgb = line; sp.line.width = Pt(lw)
    sp.shadow.inherit = False
    return sp

def text(s, l, t, w, h, runs, size=14, color=NAVY, bold=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, spacing=1.15, space_after=4, font=FONT):
    """runs: str or list of paragraphs; each paragraph str or list of (txt, {opts}) tuples"""
    tb = s.shapes.add_textbox(l, t, w, h); tf = tb.text_frame; tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = 0; tf.margin_right = 0; tf.margin_top = 0; tf.margin_bottom = 0
    if isinstance(runs, str): runs = [runs]
    for i, para in enumerate(runs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = spacing
        p.space_after = Pt(space_after)
        if isinstance(para, str): para = [(para, {})]
        for txt, o in para:
            r = p.add_run(); r.text = txt
            f = r.font; f.name = o.get('font', font); f.size = Pt(o.get('size', size))
            f.bold = o.get('bold', bold); f.color.rgb = o.get('color', color)
    return tb

def slide_base(no, title, kicker=None, dark=False):
    s = new_slide(NAVY if dark else LIGHT)
    # top accent bar
    rect(s, 0, 0, W, Inches(0.09), ORANGE)
    # kicker
    if kicker:
        text(s, Inches(0.6), Inches(0.32), Inches(9), Inches(0.3), kicker, size=11, color=ORANGE, bold=True)
    text(s, Inches(0.6), Inches(0.58), Inches(12.1), Inches(0.7), title, size=26, color=WHITE if dark else NAVY, bold=True)
    # footer
    text(s, Inches(0.6), Inches(7.08), Inches(9), Inches(0.3),
         "hwyuan Cloud  ·  雲端服務期末報告  ·  2026-12-20", size=9, color=GRAY)
    text(s, Inches(11.9), Inches(7.08), Inches(0.85), Inches(0.3), "%02d / 28" % no, size=9, color=GRAY, align=PP_ALIGN.RIGHT)
    rect(s, Inches(0.6), Inches(6.98), Inches(12.13), Emu(9525), LINE)
    return s

def bullets(s, l, t, w, h, items, size=15, color=NAVY, gap=8, marker=ORANGE, msize=11):
    """items: list of (text, sub or None) ; draws as separate text boxes for marker control"""
    tb = s.shapes.add_textbox(l, t, w, h); tf = tb.text_frame; tf.word_wrap = True
    tf.margin_left = 0; tf.margin_right = 0; tf.margin_top = 0; tf.margin_bottom = 0
    first = True
    for item in items:
        sub = None
        if isinstance(item, tuple): item, sub = item
        p = tf.paragraphs[0] if first else tf.add_paragraph(); first = False
        p.space_after = Pt(gap); p.line_spacing = 1.18
        r = p.add_run(); r.text = "▪  "; r.font.size = Pt(msize); r.font.color.rgb = marker; r.font.name = FONT; r.font.bold = True
        r2 = p.add_run(); r2.text = item; r2.font.size = Pt(size); r2.font.color.rgb = color; r2.font.name = FONT
        if sub:
            p2 = tf.add_paragraph(); p2.space_after = Pt(gap); p2.line_spacing = 1.1
            r3 = p2.add_run(); r3.text = "     " + sub; r3.font.size = Pt(size-3); r3.font.color.rgb = GRAY; r3.font.name = FONT
    return tb

def kpi(s, l, t, w, h, value, label, vcolor=ORANGE, bg=WHITE, vsize=24, lsize=10.5):
    sp = rect(s, l, t, w, h, bg, shape=MSO_SHAPE.ROUNDED_RECTANGLE, line=LINE)
    sp.adjustments[0] = 0.08
    text(s, l+Inches(0.15), t+Inches(0.12), w-Inches(0.3), Inches(0.55), value, size=vsize, color=vcolor, bold=True)
    text(s, l+Inches(0.15), t+h-Inches(0.5), w-Inches(0.3), Inches(0.42), label, size=lsize, color=GRAY)

def table(s, l, t, w, rows_data, col_w=None, fs=10.5, hfs=10.5, row_h=0.32, header_bg=NAVY,
          accent_col=None, total_row=False, aligns=None):
    nrows = len(rows_data); ncols = len(rows_data[0])
    tbl_shape = s.shapes.add_table(nrows, ncols, l, t, w, Inches(row_h*nrows))
    tbl = tbl_shape.table
    if col_w:
        tot = sum(col_w)
        for i, cw in enumerate(col_w):
            tbl.columns[i].width = Emu(int(w * cw / tot))
    for r_i, row in enumerate(rows_data):
        tbl.rows[r_i].height = Inches(row_h if r_i else row_h+0.03)
        for c_i, val in enumerate(row):
            cell = tbl.cell(r_i, c_i)
            cell.margin_left = Inches(0.06); cell.margin_right = Inches(0.04)
            cell.margin_top = Inches(0.02); cell.margin_bottom = Inches(0.02)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            tf = cell.text_frame; tf.word_wrap = True
            p = tf.paragraphs[0]
            if aligns: p.alignment = aligns[c_i]
            r = p.add_run(); r.text = str(val)
            r.font.name = FONT
            if r_i == 0:
                cell.fill.solid(); cell.fill.fore_color.rgb = header_bg
                r.font.color.rgb = WHITE; r.font.size = Pt(hfs); r.font.bold = True
            else:
                cell.fill.solid()
                if total_row and r_i == nrows-1:
                    cell.fill.fore_color.rgb = RGBColor(0xFF, 0xF3, 0xDC)
                    r.font.bold = True; r.font.size = Pt(fs); r.font.color.rgb = NAVY
                else:
                    cell.fill.fore_color.rgb = WHITE if r_i % 2 == 1 else RGBColor(0xEE, 0xF2, 0xF7)
                    r.font.size = Pt(fs); r.font.color.rgb = NAVY
    return tbl

def note(s, l, t, w, txt, size=9.5):
    text(s, l, t, w, Inches(0.4), txt, size=size, color=GRAY)

# ---------------- Slide 1: Title ----------------
s = new_slide(NAVY)
rect(s, 0, 0, W, Inches(0.12), ORANGE)
rect(s, Inches(0.9), Inches(2.15), Inches(0.12), Inches(2.2), ORANGE)
text(s, Inches(1.25), Inches(2.05), Inches(11), Inches(0.5), "雲端服務 期末報告", size=18, color=ORANGE, bold=True)
text(s, Inches(1.25), Inches(2.6), Inches(11), Inches(1.0), "hwyuan Cloud 多租戶應用共享平台", size=44, color=WHITE, bold=True)
text(s, Inches(1.25), Inches(3.7), Inches(11), Inches(0.9), "AWS 雲端架構  ·  Well-Architected 六大支柱  ·  真實成本分析", size=20, color=RGBColor(0xC9, 0xD4, 0xE0))
text(s, Inches(1.25), Inches(5.7), Inches(11), Inches(0.5), "把 Docker Image 變成可公開存取的 HTTPS 網址", size=15, color=RGBColor(0x9F, 0xB0, 0xC4))
text(s, Inches(1.25), Inches(6.5), Inches(11), Inches(0.4), "2026-12-20  ·  Region: us-west-2  ·  AWS Academy Learner Lab", size=12, color=RGBColor(0x9F, 0xB0, 0xC4))

# ---------------- Slide 2: Team ----------------
s = slide_base(2, "團隊成員", "02 · TEAM MEMBERS")
for i, role in enumerate(["組長 / 組員 A", "組員 B", "組員 C"]):
    l = Inches(0.6 + i*4.1)
    rect(s, l, Inches(1.7), Inches(3.8), Inches(3.4), WHITE, MSO_SHAPE.ROUNDED_RECTANGLE, line=LINE)
    rect(s, l+Inches(1.25), Inches(2.05), Inches(1.3), Inches(1.3), RGBColor(0xE3, 0xE9, 0xF1), MSO_SHAPE.OVAL)
    text(s, l+Inches(1.25), Inches(2.5), Inches(1.3), Inches(0.4), "照片待補", size=10, color=GRAY, align=PP_ALIGN.CENTER)
    text(s, l, Inches(3.55), Inches(3.8), Inches(0.4), role, size=15, color=NAVY, bold=True, align=PP_ALIGN.CENTER)
    text(s, l, Inches(4.0), Inches(3.8), Inches(0.4), "個人貢獻（待補）", size=11, color=GRAY, align=PP_ALIGN.CENTER)
rect(s, Inches(0.6), Inches(5.45), Inches(12.13), Inches(1.25), WHITE, MSO_SHAPE.ROUNDED_RECTANGLE, line=LINE)
text(s, Inches(0.85), Inches(5.6), Inches(11.6), Inches(0.3), "git 貢獻統計（HTTP404Not-Found/Bowei，59 commits，HEAD 9ec0597）", size=12, color=NAVY, bold=True)
text(s, Inches(0.85), Inches(5.98), Inches(11.6), Inches(0.5),
     [[("HTTP404", {"bold": True, "color": ORANGE}), (" — 41 commits    ", {}), ("Zero", {"bold": True, "color": BLUE}), (" — 15 commits    ", {}), ("Claude", {"bold": True, "color": GREEN}), (" — 3 commits", {})]],
     size=13, color=NAVY)

# ---------------- Slide 3: Motivation ----------------
s = slide_base(3, "動機 Motivation", "03 · MOTIVATION")
bullets(s, Inches(0.6), Inches(1.75), Inches(7.2), Inches(4.8), [
    ("Docker Image → 公開 HTTPS 網址", "開發者只想交付映像，不想自己處理 DNS、TLS、反向代理"),
    ("多租戶共享運算資源", "同一組節點服務多個租戶，攤薄固定成本"),
    ("自架伺服器維運複雜", "部署、隔離、配額、計費與監控都要自建"),
    ("在 AWS Learner Lab 驗證可行性", "us-west-2、LabRole、每月 $50 預算上限"),
], size=16, gap=12)
for i, (v, l) in enumerate([("Docker Hub", "36 個應用範本"), ("多租戶", "6 種方案"), ("HTTPS", "自動 TLS 入口")]):
    kpi(s, Inches(8.2), Inches(1.8 + i*1.45), Inches(4.5), Inches(1.25), v, l, vcolor=[ORANGE, BLUE, GREEN][i])

# ---------------- Slide 4: Objectives ----------------
s = slide_base(4, "專案目標 Project Objectives", "04 · PROJECT OBJECTIVES")
cards = [("一鍵部署", "Docker Hub 36 個範本，從商店直接部署"), ("Private Registry", "ECR 私有映像倉庫，保存平台與租戶映像"),
         ("Docker Compose", "支援 compose 堆疊部署與正規化"), ("Logs · Terminal", "應用管理、日誌與終端機能"),
         ("Multi-tenancy", "6 種方案、配額與 namespace 隔離"), ("Auto Scaling · Billing", "叢集自動擴縮與計費模型")]
for i, (h1, d1) in enumerate(cards):
    r, c = divmod(i, 3)
    l = Inches(0.6 + c*4.1); t = Inches(1.75 + r*2.45)
    sp = rect(s, l, t, Inches(3.8), Inches(2.15), WHITE, MSO_SHAPE.ROUNDED_RECTANGLE, line=LINE)
    rect(s, l, t, Inches(0.1), Inches(2.15), [ORANGE, BLUE, TEAL, GREEN, RED, NAVY][i])
    text(s, l+Inches(0.3), t+Inches(0.25), Inches(3.35), Inches(0.5), h1, size=17, color=NAVY, bold=True)
    text(s, l+Inches(0.3), t+Inches(0.95), Inches(3.35), Inches(1.0), d1, size=12.5, color=GRAY)

# ---------------- Slide 5: POC via AWS infra ----------------
s = slide_base(5, "POC via AWS Infrastructure", "05 · POC INFRASTRUCTURE", dark=True)
k = [("6", "EC2 節點 running"), ("3 × t3.large", "control / worker-1 / worker-3"), ("3 × m8i.large", "worker-kvm ×3（Kata / KVM）"), ("368 GB", "EBS gp3 ×10 顆")]
for i, (v, l) in enumerate(k):
    kpi(s, Inches(0.6 + i*3.08), Inches(1.75), Inches(2.85), Inches(1.5), v, l, bg=RGBColor(0x2E, 0x3B, 0x4E), vcolor=ORANGE, lsize=10)
bullets(s, Inches(0.6), Inches(3.65), Inches(12.1), Inches(2.9), [
    ("AWS Academy Learner Lab：帳戶 430998106816，Region us-west-2，全部以 LabRole 運作", None),
    ("RKE2 叢集 1 控制節點 + 5 工作節點；6 台 LaunchTime 2026-12-20T05:30:45Z", None),
    ("每個節點一個子網預設環境：default VPC 172.31.0.0/16（4 個 default 子網）", None),
    ("公有 IPv4 ×12（6 個 EC2 自動公網 IP + 6 個已關聯 EIP）", None),
], size=14.5, color=WHITE, gap=10)

# ---------------- Slide 6: Architecture diagram ----------------
s = slide_base(6, "AWS Architecture Diagram", "06 · ARCHITECTURE")
if os.path.exists("diagram.png"):
    s.shapes.add_picture("diagram.png", Inches(0.6), Inches(1.6), width=Inches(7.6))
    text(s, Inches(0.6), Inches(6.0), Inches(7.6), Inches(0.4), "aws-poster.svg（來源：cloud.apps.hwyuan.uk/assets/diagrams/aws-poster.svg）", size=9.5, color=GRAY)
    bullets(s, Inches(8.5), Inches(1.7), Inches(4.25), Inches(4.6), [
        ("入口：Route 53 → ALB → WAF → Cognito → RKE2", None),
        ("儲存：ECR、S3、DynamoDB", None),
        ("安全營運：CloudTrail、GuardDuty、Budgets、Cost Explorer", None),
        ("示範 API：CloudFormation → API Gateway / Lambda / Step Functions", None),
    ], size=13, gap=10)
    note(s, Inches(8.5), Inches(5.55), Inches(4.25), "⚠ 圖上「RDS、示範 API、私有子網路」與 12-20 實況有差異，見第 27 頁。", size=11)
else:
    bullets(s, Inches(0.6), Inches(1.75), Inches(12), Inches(4.8), [
        ("入口：Route 53 → ALB（hwyuan-console-alb）→ WAF → Cognito → RKE2 上的 portal", None),
        ("儲存：ECR、S3、DynamoDB；備份：AWS Backup / Velero", None),
        ("安全營運：CloudTrail、GuardDuty、Budgets、Cost Explorer", None),
        ("圖檔來源：https://cloud.apps.hwyuan.uk/assets/diagrams/aws-poster.svg（實測 HTTP 200，79,709 bytes）", None),
        ("⚠ 圖上「RDS、示範 API、私有子網路」與 12-20 實況有差異，見第 27 頁", None),
    ], size=15, gap=12)

# ---------------- Slide 7: Network & Traffic Flow ----------------
s = slide_base(7, "Network & Traffic Flow", "07 · NETWORK")
bullets(s, Inches(0.6), Inches(1.75), Inches(6.3), Inches(4.9), [
    ("3 個 hosted zone：node.hwyuan.uk、tcp.hwyuan.uk、apps.hwyuan.uk", None),
    ("ALB 1 個（hwyuan-console-alb，internet-facing）", None),
    ("NLB 2 個（hwyuan-apps-nlb internet-facing、hwyuan-rke2-reg internal）", None),
    ("default VPC vpc-0951a2f6b5840bcd9（172.31.0.0/16），0.0.0.0/0 → IGW", None),
    ("6 個 EIP 全部已關聯；6 台 EC2 各有公有 IPv4", None),
], size=14.5, gap=11)
box = rect(s, Inches(7.25), Inches(1.7), Inches(5.5), Inches(4.9), WHITE, MSO_SHAPE.ROUNDED_RECTANGLE, line=LINE)
text(s, Inches(7.55), Inches(1.9), Inches(5), Inches(0.35), "流量路徑（實際部署）", size=14, color=NAVY, bold=True)
flow = ["使用者 → Route 53（3 zones）", "→ ALB hwyuan-console-alb", "→ WAF hwyuan-console-waf", "→ Cognito（2 pools）", "→ RKE2（EC2 ×6）"]
for i, f in enumerate(flow):
    yy = Inches(2.42 + i*0.62)
    rect(s, Inches(7.6), yy, Inches(4.8), Inches(0.5), RGBColor(0xE8, 0xF0, 0xFA), MSO_SHAPE.ROUNDED_RECTANGLE, line=None)
    text(s, Inches(7.75), yy+Inches(0.08), Inches(4.6), Inches(0.4), f, size=13, color=NAVY, bold=True)
note(s, Inches(7.6), Inches(5.65), Inches(4.8), "註：實況為 default 子網 + 公開 IP（與設計圖「私有子網路」不同）", size=10.5)

# ---------------- Slide 8: Services overview ----------------
s = slide_base(8, "AWS Cloud Services Overview", "08 · SERVICES")
rows = [
 ["服務", "實際數量 / 規格（2026-12-20 17:52 快照）"],
 ["EC2", "6 台 running：t3.large ×3、m8i.large ×3"],
 ["EBS", "gp3 10 顆，合計 368 GB"],
 ["ELB", "ALB ×1、NLB ×2（全部 active）"],
 ["Route 53", "3 個 hosted zone"],
 ["WAF", "1 個 regional ACL、6 條規則"],
 ["Cognito", "2 個 user pool（tenants、operators）"],
 ["ECR", "5 個 repository（約 710.6 MB 映像）"],
 ["S3", "5 個 bucket（約 689.3 MB）"],
 ["DynamoDB", "2 張表（demo-items、tfstate-lock）"],
 ["Lambda", "3 個函式（128 MB、python3.12）"],
 ["其他", "CloudTrail、GuardDuty、KMS ×4（AWS 管理）、ACM、SNS、CloudWatch Logs、AWS Backup、Budgets、Cost Explorer"],
]
table(s, Inches(0.6), Inches(1.6), Inches(12.13), rows, col_w=[1.6, 10.5], fs=10.5, hfs=11, row_h=0.37)

# ---------------- Slide 9: Operational Excellence ----------------
s = slide_base(9, "Operational Excellence", "09 · WELL-ARCHITECTED")
bullets(s, Inches(0.6), Inches(1.75), Inches(12), Inches(4.9), [
    ("基礎設施即程式碼：Terraform 11 個模組（cognito、dedicated-node、ecr、eventbridge、guardduty、image-builder、network、rds、rke2-node、s3、sns）", None),
    ("CI/CD：GitHub Actions；GitOps：Argo CD（hwyuan-gitops 為單一真相來源）", None),
    ("稽核：CloudTrail hwyuan-trail 記錄 API 呼叫，日誌寫入 S3", None),
    ("專案治理：STATUS-MATRIX 166 項工作（完成 92、Lab 降級 14、部分完成 47、未開始 2、不做 11）", None),
    ("文件化：docs/ 722 檔，含 REBUILD、DECISIONS、WORKPKG 系列", None),
], size=15, gap=14)

# ---------------- Slide 10: Security ----------------
s = slide_base(10, "Security", "10 · WELL-ARCHITECTED")
bullets(s, Inches(0.6), Inches(1.75), Inches(12), Inches(4.9), [
    ("身分：Cognito 2 個 user pool（hwyuan-tenants、hwyuan-operators）；OAuth2 PKCE；學校信箱登入", None),
    ("邊界防護：WAF hwyuan-console-waf — 6 條規則（CommonRuleSet、KnownBadInputs、rate-limit-2000、admin 路徑封鎖、注入防護 ×2）", None),
    ("威脅偵測：GuardDuty detector 啟用；告警經 SNS topic hwyuan-platform-alerts", None),
    ("稽核與加密：CloudTrail hwyuan-trail；KMS 4 把 AWS 管理金鑰；ACM 憑證 console.hwyuan.uk", None),
    ("權限：所有資源以 AWS Academy LabRole 運行（無自建 IAM 角色）", None),
], size=15, gap=13)

# ---------------- Slide 11: Reliability ----------------
s = slide_base(11, "Reliability", "11 · WELL-ARCHITECTED")
bullets(s, Inches(0.6), Inches(1.75), Inches(12), Inches(4.9), [
    ("運算：RKE2 叢集 6 節點（1 control + 5 worker），跨 us-west-2a / 2c", None),
    ("入口：3 個 ELB（ALB + 2 NLB）皆 active，分散流量", None),
    ("備份：AWS Backup 計畫 hwyuan-lab-plan、vault hwyuan-lab-vault；Velero bucket 存在", None),
    ("實際狀態：AWS Backup 目前 0 個 recovery point；目前無 RDS 執行個體", None),
    ("觀察：EC2 全部於 12-20 05:30Z 重建，顯示 Lab 重設情境需可重建（Terraform + REBUILD.md）", None),
], size=15, gap=13)

# ---------------- Slide 12: Performance Efficiency ----------------
s = slide_base(12, "Performance Efficiency", "12 · WELL-ARCHITECTED")
for i, (v, l) in enumerate([("t3.large ×3", "1 control + 2 worker（2 vCPU / 8 GiB）"), ("m8i.large ×3", "Kata / KVM 工作節點（2 vCPU / 8 GiB）"), ("3 ELB", "ALB + 2 NLB 分流"), ("5 ECR repos", "0.71 GB 映像就近拉取")]):
    kpi(s, Inches(0.6 + i*3.08), Inches(1.75), Inches(2.85), Inches(1.45), v, l, vcolor=[ORANGE, BLUE, TEAL, GREEN][i], vsize=20)
bullets(s, Inches(0.6), Inches(3.55), Inches(12), Inches(3.1), [
    ("Kata microVM 隔離租戶應用（worker-kvm 節點）", None),
    ("DynamoDB on-demand、Lambda 3 個函式（128 MB, 3 秒 timeout）", None),
    ("ECR 存放平台前後端映像，節點下載延遲低", None),
], size=15, gap=12)

# ---------------- Slide 13: Cost Optimization ----------------
s = slide_base(13, "Cost Optimization", "13 · WELL-ARCHITECTED")
bullets(s, Inches(0.6), Inches(1.75), Inches(6.5), Inches(4.9), [
    ("成本結構：EC2 75.4%（$414.00/月）", None),
    ("ELB 9.0% · 公有 IPv4 8.0% · EBS 5.4% · WAF 2.0%", None),
    ("夜停 3 台 t3 worker（每日 12h）→ 省 $91.10/月", None),
    ("EC2 全停 → 固定成本降至 $135.10/月", None),
    ("再釋放 6 個 EIP → $113.20/月（省 $21.90）", None),
], size=15, gap=12)
for i, (v, l) in enumerate([("$549.10", "目前固定月成本（預估）"), ("$458.00", "夜停 3 台 t3 worker"), ("$135.10", "EC2 全停")]):
    kpi(s, Inches(7.4 + (i%2)*2.8), Inches(1.8 + (i//2)*1.75), Inches(2.6), Inches(1.5), v, l, vcolor=[ORANGE, GREEN, BLUE][i], vsize=20, lsize=10)
kpi(s, Inches(7.4), Inches(5.35), Inches(5.4), Inches(1.25), "12 → 15 租戶", "每租戶分攤 $54.91 → $36.61", vcolor=TEAL, vsize=20, lsize=11)

# ---------------- Slide 14: Sustainability ----------------
s = slide_base(14, "Sustainability", "14 · WELL-ARCHITECTED")
bullets(s, Inches(0.6), Inches(1.75), Inches(12), Inches(4.9), [
    ("多租戶共享池提高資源利用率：一部節點服務多個租戶", None),
    ("Kata microVM 輕量隔離，減少重複運算與閒置", None),
    ("時間型排程：夜間停 worker 可省 $91.10/月", None),
    ("按需計價（on-demand）隨用量調整，資源生命週期以 Terraform 管理", None),
    ("持續量測：Cost Explorer、Budgets（hwyuan-monthly，$50 上限）", None),
], size=15, gap=14)

# ---------------- Slide 15: Cost breakdown ----------------
s = slide_base(15, "AWS Infrastructure Cost Breakdown", "15 · COST")
rows = [
 ["項目", "用量", "單價 (USD)", "月費 (USD)"],
 ["EC2 t3.large", "3 台 × 730h", "0.0832 /hr", "182.21"],
 ["EC2 m8i.large", "3 台 × 730h", "0.10584 /hr", "231.79"],
 ["EBS gp3", "368 GB-月", "0.08 /GB-月", "29.44"],
 ["Public IPv4（in-use）", "12 × 730h", "0.005 /hr", "43.80"],
 ["ELB（ALB×1 + NLB×2）", "3 個 × 730h", "0.0225 /hr", "49.28"],
 ["Route 53 hosted zone", "3 zones", "0.50 /月", "1.50"],
 ["WAF WebACL + 規則", "1 ACL + 6 rules", "5.00 + 1.00", "11.00"],
 ["ECR 儲存", "0.7106 GB-月", "0.10 /GB-月", "0.07"],
 ["S3 標準儲存", "0.6893 GB-月", "0.023 /GB-月", "0.02"],
 ["合計（固定項目）", "730 hr/月", "—", "549.10"],
]
table(s, Inches(0.6), Inches(1.55), Inches(7.5), rows, col_w=[2.35, 1.55, 1.6, 1.45], fs=10, hfs=10, row_h=0.4, total_row=True)
note(s, Inches(0.6), Inches(6.25), Inches(7.5), "來源：AWS 官方 us-west-2 牌價（Price List API / awsstatic 定價資料，讀取 2026-12-20）；不含稅與資料傳出；用量依存項目另計（見第 16 頁註記）", size=9.5)
# chart
cd = CategoryChartData()
cd.categories = ["EC2", "ELB", "IPv4", "EBS", "WAF", "R53", "ECR+S3"]
cd.add_series("月費 USD", (414.00, 49.28, 43.80, 29.44, 11.00, 1.50, 0.09))
gf = s.shapes.add_chart(XL_CHART_TYPE.DOUGHNUT, Inches(8.35), Inches(1.6), Inches(4.4), Inches(4.4), cd)
ch = gf.chart
ch.has_title = True; ch.chart_title.text_frame.text = "成本結構（$549.10/月）"
ch.chart_title.text_frame.paragraphs[0].runs[0].font.size = Pt(12); ch.chart_title.text_frame.paragraphs[0].runs[0].font.bold = True
ch.chart_title.text_frame.paragraphs[0].runs[0].font.color.rgb = NAVY; ch.chart_title.text_frame.paragraphs[0].runs[0].font.name = FONT
ch.has_legend = True; ch.legend.position = XL_LEGEND_POSITION.RIGHT; ch.legend.include_in_layout = False
ch.legend.font.size = Pt(10); ch.legend.font.name = FONT
colors = [ORANGE, BLUE, TEAL, GREEN, RED, RGBColor(0x8C, 0x4F, 0xFF), GRAY]
for i, ser in enumerate(ch.plots[0].series):
    for j, pt in enumerate(ser.points):
        pt.format.fill.solid(); pt.format.fill.fore_color.rgb = colors[j % len(colors)]

# ---------------- Slide 16: Actual cost & monthly estimation ----------------
s = slide_base(16, "Actual Cost & Monthly Estimation", "16 · COST")
k = [("$0", "Actual AWS Cost（Cost Explorer API）"), ("$0.012", "Budgets ForecastedSpend"), ("$50", "Budget hwyuan-monthly 上限/月"), ("$549.10", "Estimated Infrastructure（預估）")]
for i, (v, l) in enumerate(k):
    kpi(s, Inches(0.6 + i*3.08), Inches(1.75), Inches(2.85), Inches(1.55), v, l, vcolor=[NAVY, BLUE, GREEN, ORANGE][i], vsize=26, lsize=10)
bullets(s, Inches(0.6), Inches(3.7), Inches(12), Inches(3.0), [
    ("Cost Explorer：2026-11-20 → 12-20 全部服務 USD 0；12/01 → 12/21 依服務分組 7 組全部 $0", None),
    ("Budgets hwyuan-monthly：ActualSpend $0.0、ForecastedSpend $0.012", None),
    ("Learner Lab 沙盒帳戶不會向學生出帳 →「實際帳單」只能是 $0，不能把估算寫成帳單", None),
    ("月估算 $549.10 = $0.7522/hr = $18.30/日（官方牌價 × 實際資源，730 hr/月）", None),
    ("未計入（用量依存）：ELB LCU、WAF 請求數、Route 53 查詢、Lambda 呼叫、GuardDuty 事件量", None),
], size=14, gap=11)

# ---------------- Slide 17: Cost comparison ----------------
s = slide_base(17, "Cost Comparison", "17 · COST")
rows = [
 ["項目", "repo 舊模型 2026-12-16", "本次實測 2026-12-20", "差異"],
 ["EC2", "$320.21（4 t3 + 1 m8i）", "$414.00（3 t3 + 3 m8i）", "+$93.79"],
 ["EBS gp3", "$14.96（187 GB）", "$29.44（368 GB）", "+$14.48"],
 ["RDS", "$29.42（Multi-AZ）", "$0（查無 RDS）", "−$29.42"],
 ["公有 IPv4", "$40.15（11 個）", "$43.80（12 個）", "+$3.65"],
 ["ELB", "$32.85（2 個）", "$49.28（3 個）", "+$16.43"],
 ["Secrets Manager", "$1.60（4 個）", "$0（查無）", "−$1.60"],
 ["WAF", "未計入", "$11.00", "+$11.00"],
 ["Route 53", "$1.50", "$1.50", "$0"],
 ["合計", "$440.87", "$549.10", "+$108.23（+24.6%）"],
]
table(s, Inches(0.6), Inches(1.55), Inches(12.13), rows, col_w=[2.0, 3.6, 3.9, 2.0], fs=11, hfs=11, row_h=0.4, total_row=True)
note(s, Inches(0.6), Inches(6.35), Inches(12), "舊模型單價多為【推定】；本次全部改以 AWS 官方 us-west-2 牌價查得（t3.large $0.0832、m8i.large $0.10584、gp3 $0.08、IPv4 $0.005、ELB $0.0225、WAF $5+$1/rule）", size=9.5)

# ---------------- Slide 18: Cost optimization strategy ----------------
s = slide_base(18, "Cost Optimization Strategy", "18 · COST")
rows = [
 ["情境", "月費", "說明"],
 ["現況全時運行（固定項目）", "$549.10", "見第 15 頁"],
 ["夜停 3 台 t3 worker（每日 12h）", "$458.00", "省 $91.10/月"],
 ["EC2 全停（EBS/ELB/IPv4/WAF/R53 續留）", "$135.10", "省 $414.00/月"],
 ["EC2 全停 + 釋放 6 個 EIP", "$113.20", "再省 $21.90/月"],
 ["邊際：t3.large + 1 公有 IPv4", "$64.39", "$0.0832×730 + $0.005×730"],
 ["邊際：m8i.large + 1 公有 IPv4", "$80.91", "$0.10584×730 + $0.005×730"],
]
table(s, Inches(0.6), Inches(1.55), Inches(7.5), rows, col_w=[3.6, 1.3, 2.6], fs=10.5, hfs=10.5, row_h=0.42)
rows2 = [
 ["租戶數 N", "每戶分攤", "$49 方案毛利"],
 ["5", "$109.82", "負"],
 ["10", "$54.91", "約 −12%"],
 ["15", "$36.61", "約 +25%"],
 ["20", "$27.45", "約 +44%"],
]
table(s, Inches(8.45), Inches(1.55), Inches(4.3), rows2, col_w=[1.1, 1.5, 1.7], fs=11, hfs=11, row_h=0.42)
note(s, Inches(8.45), Inches(4.5), Inches(4.3), "兩平：shared-std $49 需 12 個租戶；shared-pro $99 需 6 個", size=11)
note(s, Inches(0.6), Inches(4.85), Inches(7.5), "備註：成本分攤假設皆以 $549.10/月為基準；plans.yaml 的 price_cents 目前全為 null（尚未定價）。", size=10)

# ---------------- Slide 19: Cognito ----------------
s = slide_base(19, "Cognito 身分驗證", "19 · FEATURE")
bullets(s, Inches(0.6), Inches(1.75), Inches(12), Inches(4.9), [
    ("2 個 user pool：hwyuan-tenants（EstimatedNumberOfUsers 3）、hwyuan-operators（1）", None),
    ("Hosted domain：hwyuan-tenants.auth.us-west-2.amazoncognito.com；OAuth2 PKCE；redirect /login", None),
    ("學校信箱登入：@asia.edu.tw 或 @live.asia.edu.tw；在下一頁註冊", None),
    ("/admin 入口僅 operators 群組可見（前端路由依群組判斷）", None),
    ("費用：4 MAU → Cognito 免費層（10,000 MAU）內 → $0/月", None),
], size=15, gap=13)

# ---------------- Slide 20: Docker Hub one click ----------------
s = slide_base(20, "Docker Hub 一鍵部署", "20 · FEATURE")
kpi(s, Inches(0.6), Inches(1.75), Inches(3.1), Inches(1.6), "36", "Docker Hub 應用範本（templates.yaml）", vcolor=ORANGE, vsize=40)
bullets(s, Inches(4.0), Inches(1.75), Inches(8.7), Inches(4.9), [
    ("範本清單：hwyuan-portal/backend/data/templates.yaml（36 個 id）", None),
    ("映像例：nginx:latest、httpd:latest、mysql:8.4 …", None),
    ("流程：console 商店 → 選範本 → 一鍵部署到租戶空間", None),
    ("品質註記（repo 文件）：3 個 image 死引用、8 個 ports 不符、25 個一致", None),
], size=15, gap=12)

# ---------------- Slide 21: Private Registry ----------------
s = slide_base(21, "Private Registry", "21 · FEATURE")
rows = [
 ["ECR repository", "Images", "大小"],
 ["hwyuan-portal-backend", "3", "257.9 MB"],
 ["hwyuan-portal-frontend", "3", "349.9 MB"],
 ["docker-hub/library-nginx", "1", "28.8 MB"],
 ["docker-hub/library-redis", "1", "45.4 MB"],
 ["tenants/t-e2eb1797760900/e2esite", "1", "28.5 MB"],
 ["合計", "9", "710.6 MB"],
]
table(s, Inches(0.6), Inches(1.55), Inches(7.4), rows, col_w=[4.2, 1.2, 1.6], fs=11, hfs=11, row_h=0.42, total_row=True)
bullets(s, Inches(8.3), Inches(1.7), Inches(4.4), Inches(4.5), [
    ("儲存單價：$0.10/GB-月", None),
    ("月費：0.7106 GB ≈ $0.07/月", None),
    ("平台與租戶映像分開存放", None),
], size=14, gap=12)
note(s, Inches(0.6), Inches(5.2), Inches(12), "大小 = describe-images imageSizeInBytes 加總（含各層，估算值）", size=10)

# ---------------- Slide 22: Compose ----------------
s = slide_base(22, "Docker Compose", "22 · FEATURE")
bullets(s, Inches(0.6), Inches(1.75), Inches(12), Inches(4.9), [
    ("運算子：compose-converter、compose-normalizer（把 compose 檔轉成平台可部署格式）", None),
    ("方案上限（plans.yaml，以 shared-mini 為例）：每堆疊 5 個服務、compose 檔 256 KiB、專案壓縮檔 10 MiB", None),
    ("主控台提供 Compose 頁面（console 導覽：Compose）", None),
    ("共享方案限制：pods 5、services 5、PVC 1、requests 1 vCPU / 1 GiB（shared-mini）", None),
], size=15, gap=14)

# ---------------- Slide 23: Logs terminal app mgmt ----------------
s = slide_base(23, "Logs、Terminal、Application Management", "23 · FEATURE")
navs = ["商店", "我的應用", "部署", "Compose", "映像建置", "自訂網域", "私有 Registry", "用量儀表板", "帳單", "帳號與資料", "檢舉濫用"]
for i, n in enumerate(navs):
    r, c = divmod(i, 4)
    l = Inches(0.6 + c*3.08); t = Inches(1.75 + r*0.95)
    rect(s, l, t, Inches(2.85), Inches(0.72), WHITE, MSO_SHAPE.ROUNDED_RECTANGLE, line=LINE)
    text(s, l+Inches(0.15), t+Inches(0.18), Inches(2.55), Inches(0.4), n, size=14, color=NAVY, bold=True)
bullets(s, Inches(0.6), Inches(5.05), Inches(12), Inches(1.8), [
    ("console.hwyuan.uk（Next.js）— 實測 HTTP 200，頁面標題「hwyuan 容器租借平台」", None),
    ("日誌：CloudWatch Logs log group /aws/lambda/hwyuan-rp-presignup（storedBytes 458）", None),
], size=13.5, gap=10)

# ---------------- Slide 24: Multitenancy autoscaling billing ----------------
s = slide_base(24, "Multi-tenancy、Auto Scaling、Billing", "24 · FEATURE")
rows = [
 ["方案（plans.yaml）", "v2 建議價【推定】"],
 ["shared-mini", "$0"],
 ["shared-std", "$49"],
 ["shared-pro", "$99"],
 ["dedicated-linux", "$219"],
 ["dedicated-gpu", "$869"],
 ["dedicated-win2022", "$299"],
]
table(s, Inches(0.6), Inches(1.55), Inches(6.3), rows, col_w=[3.5, 2.8], fs=11, hfs=11, row_h=0.42)
bullets(s, Inches(7.2), Inches(1.65), Inches(5.5), Inches(5.0), [
    ("6 種方案；plans.yaml 的 price_cents 全部為 null（尚未定價）", None),
    ("建議價出自 docs/pricing.md v2（2026-12-16，全部標【推定】）", None),
    ("GitOps 內含 cluster-autoscaler、usage-dashboard、billing-worker 元件", None),
    ("以 $549.10/月 新基準重算：std $49 兩平 12 戶、pro $99 兩平 6 戶", None),
], size=13.5, gap=12)

# ---------------- Slide 25: POC results ----------------
s = slide_base(25, "POC Results & Validation", "25 · VALIDATION")
bullets(s, Inches(0.6), Inches(1.75), Inches(12), Inches(4.9), [
    ("AWS 實測：6 台 EC2 running；console.hwyuan.uk HTTP 200；aws-poster.svg HTTP 200（79,709 bytes）", None),
    ("repo：HEAD 9ec0597（2026-12-20T06:02Z），3,198 個追蹤檔、982,670 行（含 vendored manifests）", None),
    ("STATUS-MATRIX：166 項工作（完成 92 / Lab 降級 14 / 部分 47 / 未開始 2 / 不做 11）", None),
    ("測試紀錄（repo 文件，本次未重跑）：Python 825 / Go 47 / Helm 103 / Kyverno 31", None),
    ("⚠「756 Tests Passed」無法從 repo 重現；40,108 行、741 檔僅出自 12-16 PROJECT-STATS.md", None),
    ("Terraform 11 模組、Docker Hub 36 範本：confirmed", None),
], size=14.5, gap=12)

# ---------------- Slide 26: Team contributions ----------------
s = slide_base(26, "Team Contributions", "26 · TEAM")
kpi(s, Inches(0.6), Inches(1.75), Inches(3.1), Inches(1.55), "59", "git commits（完整歷史）", vcolor=ORANGE, vsize=36)
kpi(s, Inches(3.9), Inches(1.75), Inches(2.85), Inches(1.55), "41", "HTTP404", vcolor=BLUE, vsize=30)
kpi(s, Inches(6.95), Inches(1.75), Inches(2.85), Inches(1.55), "15", "Zero", vcolor=GREEN, vsize=30)
kpi(s, Inches(10.0), Inches(1.75), Inches(2.73), Inches(1.55), "3", "Claude", vcolor=TEAL, vsize=30)
bullets(s, Inches(0.6), Inches(3.65), Inches(12), Inches(3.0), [
    ("repo：https://github.com/HTTP404Not-Found/Bowei（公開）", None),
    ("個人貢獻文字：待補（可用 git shortlog 與工作包紀錄補充）", None),
    ("組員照片：待補", None),
], size=15, gap=13)

# ---------------- Slide 27: Limitations & Future work ----------------
s = slide_base(27, "Limitations & Future Work", "27 · LIMITATIONS")
bullets(s, Inches(0.6), Inches(1.75), Inches(6.0), Inches(4.9), [
    ("實況 vs 設計圖：目前查無 RDS、CloudFormation／API Gateway／Step Functions 示範 API、Secrets Manager", None),
    ("「私有子網路、節點無公開 IP」在 12-20 實況不成立（default VPC＋公開 IP）", None),
    ("CloudFront、Pricing API 被 Learner Lab 拒絕", None),
], size=14, gap=11)
bullets(s, Inches(6.9), Inches(1.75), Inches(5.8), Inches(4.9), [
    ("無實際帳單（Cost Explorer 回 $0）；ELB LCU、WAF 請求等用量依存項目未計", None),
    ("ECR 儲存為映像大小估算、非帳單實測", None),
    ("未來：正式環境 NAT Gateway、彙出真實帳單", None),
    ("未來：補組員照片與貢獻、修正架構圖與現況差異", None),
], size=14, gap=11, marker=BLUE)

# ---------------- Slide 28: References & AI disclosure ----------------
s = slide_base(28, "References & AI Disclosure", "28 · REFERENCES")
bullets(s, Inches(0.6), Inches(1.65), Inches(6.3), Inches(5.0), [
    ("GitHub：https://github.com/HTTP404Not-Found/Bowei", None),
    ("主控台：https://console.hwyuan.uk", None),
    ("架構圖：https://cloud.apps.hwyuan.uk/assets/diagrams/aws-poster.svg", None),
    ("AWS Well-Architected Framework：https://aws.amazon.com/architecture/well-architected/", None),
], size=13, gap=10)
bullets(s, Inches(7.0), Inches(1.65), Inches(5.7), Inches(5.0), [
    ("AWS Pricing（us-west-2）、Price List API、awsstatic 定價資料", None),
    ("AWS Cost Explorer API、AWS Budgets API（2026-12-20 實查）", None),
    ("原簡報：《網站系統建置與規劃3A》（Canva）", None),
    ("AI Disclosure：本報告之查核、成本計算與簡報初稿以 AI 代理工具協助完成；數字以 2026-12-20 實際查詢為準", None),
], size=13, gap=10, marker=GREEN)

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "hwyuan-cloud-final-report.pptx")
prs.save(out)
print("saved", out, "slides", len(prs.slides.__iter__.__self__._sldIdLst))
