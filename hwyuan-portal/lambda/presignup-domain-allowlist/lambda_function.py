"""WORKPKG-RP：Cognito PreSignUp trigger — email 域名白名單。

需求（2026-12-17 更新）：仍然允許自助註冊，但只允許
@asia.edu.tw 與 @live.asia.edu.tw 兩個域名，其他一律拒絕。

行為：
- 检查 request.userAttributes.email 的域名（小写、去空白）。
- 在白名单内 → 放行（可选 autoConfirm，见 ALLOW_AUTOCONFIRM 环境变量，默认关）。
- 不在 → raise Exception（Cognito 會把訊息回给使用者／Hosted UI 错误页）。

部署：Lambda 执行角色用既有 LabRole（信任 lambda.amazonaws.com 与
cognito-idp.amazonaws.com；本 lab 账号 iam:CreateRole 被拒，无法新建角色）。
"""
import os

ALLOWED_DOMAINS = {
    d.strip().lower().lstrip("@")
    for d in os.environ.get("ALLOWED_EMAIL_DOMAINS", "@asia.edu.tw,@live.asia.edu.tw").split(",")
    if d.strip()
}
# 默认不自动确认（池已 auto-verify email，维持原行为）
AUTO_CONFIRM = os.environ.get("ALLOW_AUTOCONFIRM", "false").lower() == "true"


def lambda_handler(event, context):
    email = (event.get("request", {}).get("userAttributes", {}).get("email") or "").strip().lower()
    domain = email.rsplit("@", 1)[-1] if "@" in email else ""
    if domain in ALLOWED_DOMAINS:
        if AUTO_CONFIRM:
            event["response"]["autoConfirmUser"] = True
        return event
    allowed = ", ".join(sorted(d.lstrip("@") for d in ALLOWED_DOMAINS))
    raise Exception(
        f"此註冊邮箱域名不在允许范围；仅接受 {allowed} 的邮箱（收到：{domain or '无效邮箱'}）。"
    )
