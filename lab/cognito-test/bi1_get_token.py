"""BI1 驗證用：SRP 取真 IdToken，存 600 權限檔案（不輸出 token 內容）。"""
import os, secrets, string, subprocess, json, sys

def gen():
    return (secrets.choice(string.ascii_uppercase) + secrets.choice(string.ascii_lowercase)
            + secrets.choice(string.digits) + secrets.choice("!@$%^&*")
            + ''.join(secrets.choice(string.ascii_letters + string.digits + "!@$%^&*") for _ in range(12)))

env = dict(os.environ, AWS_PROFILE="hwyuan", AWS_DEFAULT_REGION="us-west-2", AWS_PAGER="")
POOL = "us-west-2_XAPWZNwj1"; CLIENT = "43imsqu445q9202lagpnidgnu1"; USER = "test@example.com"
pw = gen()
r = subprocess.run(["aws", "cognito-idp", "admin-set-user-password", "--user-pool-id", POOL,
                    "--username", USER, "--password", pw, "--permanent"], env=env, capture_output=True, text=True)
assert r.returncode == 0, r.stderr
print("admin-set-user-password: OK", file=sys.stderr)

import boto3
from pycognito.aws_srp import AWSSRP
cli = boto3.client("cognito-idp")
srp = AWSSRP(**{"username": USER, "password": pw}, pool_id=POOL, client_id=CLIENT, client=cli)
tokens = srp.authenticate_user()["AuthenticationResult"]
print("SRP: OK", file=sys.stderr)

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bi1_token.json")
fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    json.dump({"id_token": tokens["IdToken"]}, f)
print(f"token 已存 {out}（0600，內容未輸出）", file=sys.stderr)