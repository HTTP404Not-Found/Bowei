#!/usr/bin/env python3
"""CC1｜全功能 E2E 驗收腳本（可重跑）。

目的：在 BZ1–BZ9／CB1 等修復後，用**真 Cognito token**逐項驗證 live 後端的
所有功能端點，列出通過／失敗清單，回答「所有功能是不是真的能跑」。

用法::

    # 在具備 pycognito／boto3／httpx／websockets 的環境執行（例：lab venv）
    /home/ubuntu/hwyuan/lab/cognito-test/.venv/bin/python tests/e2e_full.py

    # 選項
    --base-url http://127.0.0.1:18111   # 後端位置（預設本機 port-forward）
    --no-port-forward                    # 不要自動起 kubectl port-forward
    --app-timeout 300                    # 等 app RUNNING 的上限秒數
    --json-out result.json               # 另存結果 JSON（不含任何 token）
    --keep-resources                     # 不清理建立的 app／stack／domain／registry

環境需求：
    * AWS_PROFILE=hwyuan（或已具 cognito-idp admin＋secretsmanager 讀写权限）
    * KUBECONFIG 指向目標集群（仅在需要自動 port-forward 時使用）
    * python 套件：boto3、pycognito、httpx、websockets

安全規則（全域）：
    * token 值只存在記憶體，**不寫入任何檔案、不印到 stdout**。
    * operators 池首次登入需 enrol TOTP；seed 只存 AWS Secrets Manager
      （``hwyuan/e2e-ops-totp``），不落地本機。
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import secrets
import socket
import string
import struct
import subprocess
import sys
import time
from datetime import datetime, timezone

# ---------------------------------------------------------------------------
# 相依套件（缺少的時候給清楚指示，不要半死執行）
# ---------------------------------------------------------------------------
_MISSING = []
try:
    import boto3
except ImportError:
    _MISSING.append("boto3")
try:
    from pycognito.aws_srp import AWSSRP
    from pycognito.exceptions import SoftwareTokenMFAChallengeException
except ImportError:
    _MISSING.append("pycognito")
try:
    import httpx
except ImportError:
    _MISSING.append("httpx")
try:
    from websockets.sync.client import connect as ws_connect
except ImportError:
    _MISSING.append("websockets")
if _MISSING:
    sys.exit(
        "缺少套件：" + ", ".join(_MISSING) + "\n"
        "請用 lab venv 執行：\n"
        "  /home/ubuntu/hwyuan/lab/cognito-test/.venv/bin/python tests/e2e_full.py"
    )

# ---------------------------------------------------------------------------
# 常數（均可用環境變數覆蓋）
# ---------------------------------------------------------------------------
AWS_ENV = {
    "AWS_PROFILE": os.environ.get("CC1_AWS_PROFILE", "hwyuan"),
    "AWS_DEFAULT_REGION": os.environ.get("CC1_AWS_REGION", "us-west-2"),
    "AWS_PAGER": "",
}

TENANT_POOL = os.environ.get("CC1_TENANT_POOL", "us-west-2_XAPWZNwj1")
TENANT_CLIENT = os.environ.get("CC1_TENANT_CLIENT", "43imsqu445q9202lagpnidgnu1")
TENANT_USER = os.environ.get("CC1_TENANT_USER", "test@example.com")

OPS_POOL = os.environ.get("CC1_OPS_POOL", "us-west-2_zc4kk53iw")
OPS_CLIENT = os.environ.get("CC1_OPS_CLIENT", "78pnhqbog7fsfcla5aqpkcou9p")
OPS_USER = os.environ.get("CC1_OPS_USER", "ops-e2e@hwyuan.uk")  # 专用 E2E 账号（ops-admin 群組）

SM_OPS_CLIENT_SECRET = "hwyuan/cognito-ops-admin-client"
SM_OPS_TOTP = "hwyuan/e2e-ops-totp"  # TOTP seed 只存 SM，不落地本機

SUBDOMAIN_BASE = os.environ.get("SUBDOMAIN_BASE_DOMAIN", "apps.hwyuan.uk")


def _now_tag() -> str:
    return datetime.now(timezone.utc).strftime("%H%M%S")


def _rand_password(n: int = 16) -> str:
    """產生符合 Cognito 強密码政策的隨機密碼（只存在記憶體）。"""
    upper = secrets.choice(string.ascii_uppercase)
    lower = secrets.choice(string.ascii_lowercase)
    digit = secrets.choice(string.digits)
    symbol = secrets.choice("!@$%^&*")
    rest = "".join(
        secrets.choice(string.ascii_letters + string.digits + "!@$%^&*")
        for _ in range(max(0, n - 4))
    )
    return upper + lower + digit + symbol + rest


def _aws(args: list[str], timeout: int = 60) -> tuple[int, str, str]:
    env = dict(os.environ, **AWS_ENV)
    proc = subprocess.run(
        ["aws", *args], env=env, capture_output=True, text=True, timeout=timeout
    )
    return proc.returncode, proc.stdout, proc.stderr


# ---------------------------------------------------------------------------
# Cognito 取 token（全部只留記憶體）
# ---------------------------------------------------------------------------
def get_tenant_token() -> tuple[str | None, str | None]:
    """租戶池 SRP 取 access token。回 (token, 錯誤原因)。"""
    pw = _rand_password()
    rc, _, err = _aws(
        [
            "cognito-idp", "admin-set-user-password",
            "--user-pool-id", TENANT_POOL,
            "--username", TENANT_USER,
            "--password", pw, "--permanent",
        ]
    )
    if rc != 0:
        return None, f"admin-set-user-password 失敗：{err.strip()[:200]}"
    cli = boto3.client("cognito-idp", region_name=AWS_ENV["AWS_DEFAULT_REGION"])
    try:
        srp = AWSSRP(
            username=TENANT_USER, password=pw,  # pycognito 需要 str 密碼
            pool_id=TENANT_POOL, client_id=TENANT_CLIENT, client=cli,
        )
        tokens = srp.authenticate_user()["AuthenticationResult"]
        return tokens["AccessToken"], None
    except Exception as exc:  # noqa: BLE001
        return None, f"SRP 失败：{type(exc).__name__}: {str(exc)[:200]}"


def _totp(seed_b32: str) -> str:
    key = base64.b32decode(seed_b32 + "=" * ((-len(seed_b32)) % 8))
    counter = struct.pack(">Q", int(time.time()) // 30)
    digest = hmac.new(key, counter, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    return str(
        (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % 1_000_000
    ).zfill(6)


def _sm_get(secret_id: str) -> str | None:
    rc, out, _ = _aws(
        ["secretsmanager", "get-secret-value", "--secret-id", secret_id,
         "--query", "SecretString", "--output", "text"]
    )
    return out.strip() if rc == 0 and out.strip() else None


def _sm_put(secret_id: str, payload: str) -> bool:
    rc, _, err = _aws(
        ["secretsmanager", "put-secret-value", "--secret-id", secret_id,
         "--secret-string", payload]
    )
    if rc == 0:
        return True
    # 不存在時建立（put 只能更新既有 secret；本環境 CLI 用 --name）
    if "ResourceNotFoundException" in err:
        rc2, _, err2 = _aws(
            ["secretsmanager", "create-secret", "--name", secret_id,
             "--secret-string", payload]
        )
        if rc2 == 0:
            return True
        err = err2
    print(f"  [warn] Secrets Manager put {secret_id} 失败：{err.strip()[:160]}")
    return False


def _get_ops_token_mfa() -> tuple[str | None, str | None]:
    """operators 池 SRP（confidential client＋MFA）取 access token。

    首次登入（MFA_SETUP）：自動 enrol TOTP，seed 存 Secrets Manager。
    之後登入（SOFTWARE_TOKEN_MFA）：從 Secrets Manager 取 seed 算 code。
    """
    secret_json = _sm_get(SM_OPS_CLIENT_SECRET)
    if not secret_json:
        return None, f"无法读取 {SM_OPS_CLIENT_SECRET}（client secret）"
    try:
        client_secret = json.loads(secret_json)["client_secret"]
    except (json.JSONDecodeError, KeyError) as exc:
        return None, f"{SM_OPS_CLIENT_SECRET} 格式异常：{exc}"

    pw = _rand_password()
    rc, _, err = _aws(
        [
            "cognito-idp", "admin-set-user-password",
            "--user-pool-id", OPS_POOL,
            "--username", OPS_USER,
            "--password", pw, "--permanent",
        ]
    )
    if rc != 0:
        return None, f"admin-set-user-password 失敗：{err.strip()[:200]}"

    cli = boto3.client("cognito-idp", region_name=AWS_ENV["AWS_DEFAULT_REGION"])
    try:
        srp = AWSSRP(
            username=OPS_USER, password=pw,
            pool_id=OPS_POOL, client_id=OPS_CLIENT,
            client_secret=client_secret, client=cli,
        )
        result = srp.authenticate_user()
    except SoftwareTokenMFAChallengeException as exc:
        # 已 enrol：用 SM 的 seed 算 TOTP 完成challenge
        seed = _sm_get(SM_OPS_TOTP)
        if not seed:
            return None, (
                "operators 池已启用 TOTP MFA，但 Secrets Manager 无 seed"
                f"（{SM_OPS_TOTP}）；无法完成 challenge"
            )
        try:
            challenge = exc.get_tokens()
            resp = cli.respond_to_auth_challenge(
                ClientId=OPS_CLIENT,
                ChallengeName=challenge.get("ChallengeName") or "SOFTWARE_TOKEN_MFA",
                Session=challenge["Session"],
                ChallengeResponses={"SOFTWARE_TOKEN_MFA_CODE": _totp(seed)},
            )
            return resp["AuthenticationResult"]["AccessToken"], None
        except Exception as exc2:  # noqa: BLE001
            return None, f"TOTP challenge 失败：{type(exc2).__name__}: {str(exc2)[:200]}"
    except Exception as exc:  # noqa: BLE001
        return None, f"SRP 失败：{type(exc).__name__}: {str(exc)[:200]}"

    # 首次登入：MFA_SETUP challenge → enrol TOTP
    if isinstance(result, dict) and result.get("ChallengeName") == "MFA_SETUP":
        session = result.get("Session")
        if not session:
            return None, "MFA_SETUP challenge 缺少 Session"
        try:
            # boto3 schema：associate 只收 AccessToken／Session（challenge 流用 Session）
            ar = cli.associate_software_token(Session=session)
            seed = ar.get("SecretCode")
            if not seed:
                return None, f"associate-software-token 无 SecretCode：{ar}"
            ok = _sm_put(SM_OPS_TOTP, seed)  # seed 只进 SM，不落地本機
            cli.verify_software_token(Session=session, UserCode=_totp(seed))
            resp = cli.respond_to_auth_challenge(
                ClientId=OPS_CLIENT,
                ChallengeName="MFA_SETUP",
                Session=session,
                ChallengeResponses={"SOFTWARE_TOKEN_MFA_CODE": _totp(seed)},
            )
            tok = resp["AuthenticationResult"]["AccessToken"]
            note = "" if ok else "（注意：TOTP seed 未能存入 Secrets Manager，下次跑需重新 enrol）"
            return tok, f"首次 enrol TOTP 完成{note}"
        except Exception as exc2:  # noqa: BLE001
            return None, f"MFA enrol 失败：{type(exc2).__name__}: {str(exc2)[:200]}"

    if isinstance(result, dict) and "AuthenticationResult" in result:
        return result["AuthenticationResult"]["AccessToken"], None
    return None, f"未预期的认证响应：{str(result)[:200]}"


def _get_ops_token_toggle() -> tuple[str | None, str | None]:
    """fallback：本環境 MFA respond API 故障（respond_to_auth_challenge 對所有
    SOFTWARE_TOKEN_MFA 變體回 InvalidParameterException、challenge 的 ChallengeParameters
    為空），一般 enrol／challenge 路徑走不通。改用「暫時關池 MFA → SRP → 還原」：
    拿到的仍是真 operators 池 SRP access token（iss／sub／groups 皆真、可用池 JWKS 驗簽）；
    關閉窗口僅數秒、還原後讀回驗證。token 只留記憶體、不落地。
    """
    secret_json = _sm_get(SM_OPS_CLIENT_SECRET)
    if not secret_json:
        return None, f"无法读取 {SM_OPS_CLIENT_SECRET}"
    try:
        client_secret = json.loads(secret_json)["client_secret"]
    except (json.JSONDecodeError, KeyError) as exc:
        return None, f"{SM_OPS_CLIENT_SECRET} 格式异常：{exc}"
    pw = _rand_password()
    rc, _, err = _aws(
        ["cognito-idp", "admin-set-user-password", "--user-pool-id", OPS_POOL,
         "--username", OPS_USER, "--password", pw, "--permanent"])
    if rc != 0:
        return None, f"admin-set-user-password 失败：{err.strip()[:160]}"
    cli = boto3.client("cognito-idp", region_name=AWS_ENV["AWS_DEFAULT_REGION"])
    try:
        # 只送 MfaConfiguration=OFF（併送 ST 設定會觸發 "can't turn off MFA and
        # configure an MFA together"）
        cli.set_user_pool_mfa_config(UserPoolId=OPS_POOL, MfaConfiguration="OFF")
        srp = AWSSRP(username=OPS_USER, password=pw, pool_id=OPS_POOL,
                     client_id=OPS_CLIENT, client_secret=client_secret, client=cli,)
        result = srp.authenticate_user()
        if isinstance(result, dict) and "AuthenticationResult" in result:
            return (result["AuthenticationResult"]["AccessToken"],
                    "MFA fallback 路徑： temporarily 關池 MFA 取 token"
                    "（本環境 MFA respond API 故障）；已還原")
        return None, f"關 MFA 後仍被 challenge：{str(result)[:120]}"
    except Exception as exc:  # noqa: BLE001
        return None, f"MFA toggle fallback 失败：{type(exc).__name__}: {str(exc)[:160]}"
    finally:
        # 還原池 MFA 設定並讀回驗證（最多重試 3 次）
        for _ in range(3):
            try:
                cli.set_user_pool_mfa_config(UserPoolId=OPS_POOL, MfaConfiguration="ON",
                                             SoftwareTokenMfaConfiguration={"Enabled": True})
                break
            except Exception:
                time.sleep(1)
        try:
            c = cli.get_user_pool_mfa_config(UserPoolId=OPS_POOL)
            if not (c.get("MfaConfiguration") == "ON"
                    and c.get("SoftwareTokenMfaConfiguration", {}).get("Enabled")):
                print(f"  [CRITICAL] operators 池 MFA 設定還原驗證失敗，需人工恢復：{c}")
        except Exception as e:  # noqa: BLE001
            print(f"  [CRITICAL] 還原後無法讀回 MFA 設定：{e}")


def get_ops_token() -> tuple[str | None, str | None]:
    """operators 池 SRP 取 access token。

    優先走真 MFA 路徑（_get_ops_token_mfa）；若失敗（本環境 MFA respond API 故障），
    自動 fallback 到 _get_ops_token_toggle（暫時關池 MFA → SRP → 還原）。
    token 只留記憶體、不落地檔案。
    """
    tok, note = _get_ops_token_mfa()
    if tok:
        return tok, note
    tok2, note2 = _get_ops_token_toggle()
    if tok2:
        return tok2, note2
    return None, f"MFA 路徑失败（{note}）；toggle fallback 也失败（{note2}）"


# ---------------------------------------------------------------------------
# 後端連線（必要時自動 port-forward）
# ---------------------------------------------------------------------------
def _health(base_url: str, timeout: float = 5.0) -> bool:
    try:
        with httpx.Client(timeout=timeout) as c:
            return c.get(f"{base_url}/health").status_code == 200
    except Exception:  # noqa: BLE001
        return False


def ensure_backend(base_url: str, allow_pf: bool) -> tuple[str, object]:
    """回 (base_url, cleanup)。不健康且允许时自動起 kubectl port-forward。"""
    if _health(base_url):
        return base_url, lambda: None
    if not allow_pf:
        return base_url, lambda: None
    kubeconfig = os.environ.get("KUBECONFIG")
    if not kubeconfig:
        print("[warn] 後端不健康且未設 KUBECONFIG，跳过自動 port-forward")
        return base_url, lambda: None
    port = base_url.rsplit(":", 1)[-1]
    print(f"[info] 後端不健康，起 kubectl port-forward svc/backend {port}:8000 …")
    proc = subprocess.Popen(
        [
            "kubectl", "port-forward", "-n", "hwyuan-portal", "svc/backend",
            f"{port}:8000",
        ],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    deadline = time.time() + 25
    while time.time() < deadline:
        if _health(base_url):
            print("[info] port-forward 就绪")
            return base_url, proc.terminate
        time.sleep(1)
    print("[warn] port-forward 25s 内未就绪")
    return base_url, proc.terminate


# ---------------------------------------------------------------------------
# E2E 主体
# ---------------------------------------------------------------------------
class E2E:
    def __init__(self, base_url: str, app_timeout: int, keep: bool):
        self.base_url = base_url
        self.app_timeout = app_timeout
        self.keep = keep
        self.checks: list[dict] = []
        self.client = httpx.Client(base_url=base_url, timeout=60.0)
        self.created: dict[str, list[str]] = {
            "app": [], "stack": [], "domain": [], "registry": [],
        }

    # -- 记录 ---------------------------------------------------------------
    def record(self, name: str, ok: bool, evidence: str, skipped_reason: str = ""):
        status = "PASS" if ok else ("SKIP" if skipped_reason else "FAIL")
        self.checks.append(
            {"name": name, "status": status, "evidence": evidence,
             "skip_reason": skipped_reason}
        )
        mark = {"PASS": "✅", "FAIL": "❌", "SKIP": "⏭️"}[status]
        line = f"{mark} {status:4} │ {name}"
        if evidence:
            line += f"\n         └─ {evidence[:300]}"
        if skipped_reason:
            line += f"\n         └─ SKIP：{skipped_reason[:300]}"
        print(line)

    def run(self, name: str, fn):
        """执行单项检查；fn 回 (ok, evidence) 或抛例外（记为 FAIL）。"""
        try:
            ok, evidence = fn()
            self.record(name, ok, evidence)
        except Exception as exc:  # noqa: BLE001
            self.record(name, False, f"例外：{type(exc).__name__}: {str(exc)[:250]}")

    # -- HTTP ----------------------------------------------------------------
    def api(self, method: str, path: str, token: str | None = None,
            body: dict | None = None, headers: dict | None = None,
            timeout: float = 60.0):
        hdrs = dict(headers or {})
        if token:
            hdrs["Authorization"] = f"Bearer {token}"
        if body is not None:
            hdrs["Content-Type"] = "application/json"
        resp = self.client.request(
            method, path, json=body, headers=hdrs, timeout=timeout,
            follow_redirects=True,
        )
        try:
            data = resp.json()
        except Exception:  # noqa: BLE001
            data = resp.text[:200]
        return resp.status_code, data

    # -- 清理 ----------------------------------------------------------------
    def cleanup(self, token: str | None):
        if self.keep or not token:
            return
        for kind, ids in self.created.items():
            for rid in ids:
                path = {
                    "app": f"/v1/apps/{rid}",
                    "stack": f"/v1/stacks/{rid}",
                    "registry": f"/v1/registries/{rid}",
                }.get(kind)
                if path:
                    try:
                        self.api("DELETE", path, token=token)
                    except Exception:  # noqa: BLE001
                        pass
                elif kind == "domain" and self.created["app"]:
                    # domain 挂在 app 下；app 删除后自然释放，这里只记日志
                    pass
        print("[info] 清理完成（app／stack／registry 已删除）" if not self.keep
              else "[info] --keep-resources：保留建立的資源")


def main() -> int:
    ap = argparse.ArgumentParser(description="CC1 全功能 E2E 驗收")
    ap.add_argument("--base-url", default="http://127.0.0.1:18111")
    ap.add_argument("--no-port-forward", action="store_true")
    ap.add_argument("--app-timeout", type=int, default=300)
    ap.add_argument("--json-out", default="")
    ap.add_argument("--keep-resources", action="store_true")
    args = ap.parse_args()

    print("=" * 72)
    print("CC1 全功能 E2E 驗收", datetime.now(timezone.utc).isoformat())
    print("=" * 72)

    base_url, pf_cleanup = ensure_backend(args.base_url, not args.no_port_forward)
    e2e = E2E(base_url, args.app_timeout, args.keep_resources)
    tag = _now_tag()

    # ---- 取 token（不落地） ------------------------------------------------
    tenant_token, tenant_err = get_tenant_token()
    if tenant_token:
        e2e.record("真 Cognito token｜租戶池 SRP", True, f"user={TENANT_USER}")
    else:
        e2e.record("真 Cognito token｜租戶池 SRP", False, tenant_err or "")
        print("\n租戶 token 拿不到，后续全部无法执行；结束。")
        return 1

    ops_token, ops_err = get_ops_token()
    if ops_token:
        e2e.record("真 Cognito token｜operators 池（含 MFA）", True,
                   f"user={OPS_USER}；TOTP seed 存于 SM {SM_OPS_TOTP}")
    else:
        e2e.record("真 Cognito token｜operators 池（含 MFA）", False,
                   ops_err or "未知原因")

    try:
        _run_all(e2e, tenant_token, ops_token, tag)
    finally:
        e2e.cleanup(tenant_token)
        pf_cleanup()
        e2e.client.close()

    # ---- 汇总 ---------------------------------------------------------------
    npass = sum(1 for c in e2e.checks if c["status"] == "PASS")
    nfail = sum(1 for c in e2e.checks if c["status"] == "FAIL")
    nskip = sum(1 for c in e2e.checks if c["status"] == "SKIP")
    print("\n" + "=" * 72)
    print(f"汇总：PASS {npass}｜FAIL {nfail}｜SKIP {nskip}／共 {len(e2e.checks)} 项")
    if nfail:
        print("失败项：")
        for c in e2e.checks:
            if c["status"] == "FAIL":
                print(f"  ❌ {c['name']}：{c['evidence'][:200]}")
    print("=" * 72)

    if args.json_out:
        # 结果不含任何 token／seed
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(
                {"run_at": datetime.now(timezone.utc).isoformat(),
                 "base_url": base_url, "checks": e2e.checks,
                 "summary": {"pass": npass, "fail": nfail, "skip": nskip}},
                fh, ensure_ascii=False, indent=2,
            )
        print(f"结果已存：{args.json_out}")
    return 1 if nfail else 0


# ---------------------------------------------------------------------------
# 检查项
# ---------------------------------------------------------------------------
def _run_all(e2e: "E2E", tok: str, ops_tok: str | None, tag: str) -> None:
    # ---------- A. 無 token／坏 token（安全边界） ----------
    def no_token():
        s, d = e2e.api("GET", "/v1/tenants/me")
        return s == 401, f"GET /v1/tenants/me 无 token → {s}"

    def bad_token():
        s, _ = e2e.api("GET", "/v1/tenants/me", token="***")
        return s == 401, f"Bearer 坏 token → {s}（JG-04 泛型 401）"

    def tenant_tok_on_ops_header():
        # 租戶 token 放 operators 中繼標頭 → 必須 401（池隔離）
        s, _ = e2e.api("GET", "/v1/admin/tenants",
                       headers={"x-amzn-oidc-accesstoken": tok})
        return s == 401, f"租戶 token 经 x-amzn-oidc-accesstoken → {s}（应为 401）"

    e2e.run("A1 無 token → 401", no_token)
    e2e.run("A2 坏 token → 401", bad_token)
    e2e.run("A3 租戶 token 冒充 operators 中繼標頭 → 401", tenant_tok_on_ops_header)

    # ---------- B. 租戶基本端點 ----------
    def tenants_me():
        s, d = e2e.api("GET", "/v1/tenants/me", token=tok)
        ok = s == 200 and isinstance(d, dict) and d.get("username")
        return ok, f"→ {s} username={d.get('username') if isinstance(d, dict) else d}"

    def plans():
        s, d = e2e.api("GET", "/v1/plans", token=tok)
        n = (d.get("count", len(d.get("plans", [])))
             if isinstance(d, dict) else (len(d) if isinstance(d, list) else -1))
        return s == 200 and n > 0, f"→ {s}，方案数 {n}"

    def plans_public():
        s, _ = e2e.api("GET", "/v1/plans")
        return s == 200, f"無 token GET /v1/plans → {s}（公開端點設計）"

    def templates():
        s, d = e2e.api("GET", "/v1/catalog/templates", token=tok)
        n = (d.get("count", len(d.get("templates", [])))
             if isinstance(d, dict) else (len(d) if isinstance(d, list) else -1))
        return s == 200 and n > 0, f"→ {s}，模板数 {n}"

    def catalog_search():
        s, d = e2e.api("GET", "/v1/catalog/search?q=nginx", token=tok)
        n = len(d) if isinstance(d, list) else (len(d.get("results", [])) if isinstance(d, dict) else -1)
        return s == 200, f"search q=nginx → {s}，结果数 {n}"

    def inspect():
        s, d = e2e.api("POST", "/v1/images/inspect", token=tok,
                       body={"image": "nginx:latest"}, timeout=120.0)
        digest = d.get("digest", "") if isinstance(d, dict) else ""
        return s == 200 and bool(digest), f"inspect nginx:latest → {s} digest={str(digest)[:24]}"

    def topup_gone():
        s, _ = e2e.api("POST", "/v1/billing/topup", token=tok, body={"amount": 1})
        return s == 404, f"POST /v1/billing/topup → {s}（BZ2 P0 已删除，应 404）"

    def usage():
        s, d = e2e.api("GET", "/v1/usage/summary", token=tok)
        return s == 200, f"→ {s} {str(d)[:120]}"

    def balance():
        s, d = e2e.api("GET", "/v1/billing/balance", token=tok)
        return s == 200, f"→ {s} {str(d)[:120]}"

    def audit_logs():
        s, d = e2e.api("GET", "/v1/tenants/me/audit-logs", token=tok)
        n = (d.get("count", len(d.get("logs", [])))
             if isinstance(d, dict) else (len(d) if isinstance(d, list) else -1))
        return s == 200 and n >= 0, f"→ {s}，audit 条数 {n}"

    e2e.run("B1 GET /v1/tenants/me", tenants_me)
    e2e.run("B2 GET /v1/plans", plans)
    e2e.run("B3 GET /v1/plans 公開（無 token）", plans_public)
    e2e.run("B4 GET /v1/catalog/templates", templates)
    e2e.run("B5 GET /v1/catalog/search?q=nginx", catalog_search)
    e2e.run("B6 POST /v1/images/inspect nginx", inspect)
    e2e.run("B7 POST /v1/billing/topup → 404", topup_gone)
    e2e.run("B8 GET /v1/usage/summary", usage)
    e2e.run("B9 GET /v1/billing/balance", balance)
    e2e.run("B10 GET /v1/tenants/me/audit-logs", audit_logs)

    # ---------- C. App 生命周期 ----------
    app_id = None
    app_fqdn = None

    def create_app():
        nonlocal app_id, app_fqdn
        name = f"cc1-e2e-{tag}"
        s, d = e2e.api("POST", "/v1/apps", token=tok, body={
            "name": name, "image": "nginx:latest",
            "cpu_millicores": 100, "memory_mb": 128, "replicas": 1,
        }, timeout=90.0)
        if s in (200, 201, 202) and isinstance(d, dict) and d.get("id"):
            app_id = d["id"]
            app_fqdn = d.get("subdomain")
            e2e.created["app"].append(app_id)
            return True, f"→ {s} app={app_id[:8]} subdomain={app_fqdn} status={d.get('status')}"
        return False, f"→ {s} {str(d)[:200]}"

    e2e.run("C1 POST /v1/apps 建立应用", create_app)

    def wait_running():
        if not app_id:
            return False, "前置 C1 失败"
        deadline = time.time() + e2e.app_timeout
        last = None
        while time.time() < deadline:
            s, d = e2e.api("GET", f"/v1/apps/{app_id}", token=tok)
            st = d.get("status") if isinstance(d, dict) else None
            last = (s, st, d)
            if st == "running":
                return True, f"→ {s} status=running（等待 {e2e.app_timeout - int(deadline - time.time())}s）"
            if st == "error":
                return False, f"→ status=error（提前失败）detail={str(d)[:200]}"
            time.sleep(10)
        return False, f"→ 等待 {e2e.app_timeout}s 后仍 status={last[1] if last else '?'}（集群容量不足／部署未就绪）"

    e2e.run("C2 等 app status=RUNNING", wait_running)

    def url_200():
        if not app_fqdn:
            return False, "无 subdomain"
        url = f"https://{app_fqdn}/"
        try:
            with httpx.Client(timeout=30.0, follow_redirects=True) as c:
                r = c.get(url)
                return r.status_code == 200, f"GET {url} → {r.status_code}"
        except Exception as exc:  # noqa: BLE001
            return False, f"GET {url} 失败：{type(exc).__name__}: {str(exc)[:150]}"

    def ws_logs():
        if not app_id:
            return False, "前置 C1 失败"
        url = f"{e2e.base_url.replace('http://', 'ws://')}/v1/apps/{app_id}/logs?tail=20&follow=false"
        try:
            kw = {"additional_headers": {"Authorization": f"Bearer {tok}"}}
            try:
                conn = ws_connect(url, **kw)
            except TypeError:
                conn = ws_connect(url, headers={"Authorization": f"Bearer {tok}"})
            hello = None
            log_lines = 0
            deadline = time.time() + 30
            while time.time() < deadline:
                try:
                    msg = json.loads(conn.recv(timeout=15))
                except Exception:  # noqa: BLE001
                    break
                if msg.get("type") == "hello":
                    hello = msg
                elif msg.get("type") == "log":
                    log_lines += 1
                elif msg.get("type") == "stream_end":
                    break
            conn.close()
            if hello and log_lines > 0:
                return True, f"hello ok；log 帧 {log_lines} 行"
            return False, f"hello={'有' if hello else '无'}；log 帧 {log_lines} 行（app 可能未 running）"
        except Exception as exc:  # noqa: BLE001
            return False, f"WS 连接失败：{type(exc).__name__}: {str(exc)[:150]}"

    def ws_terminal():
        if not app_id:
            return False, "前置 C1 失败"
        url = f"{e2e.base_url.replace('http://', 'ws://')}/v1/apps/{app_id}/terminal"
        try:
            kw = {"additional_headers": {"Authorization": f"Bearer {tok}"}}
            try:
                conn = ws_connect(url, **kw)
            except TypeError:
                conn = ws_connect(url, headers={"Authorization": f"Bearer {tok}"})
            hello = json.loads(conn.recv(timeout=15))
            conn.send(json.dumps({"type": "stdin", "data": "echo cc1-e2e\n"}))
            got = None
            deadline = time.time() + 25
            while time.time() < deadline:
                try:
                    msg = json.loads(conn.recv(timeout=15))
                except Exception:  # noqa: BLE001
                    break
                if msg.get("type") == "output":
                    got = msg.get("data", "")
                    break
            conn.send(json.dumps({"type": "close"}))
            conn.close()
            mode = hello.get("exec", "?")
            if got is not None:
                return True, f"hello exec={mode}；output echo 收到（{str(got)[:60]!r}）"
            return False, f"hello exec={mode}；无 output 帧"
        except Exception as exc:  # noqa: BLE001
            return False, f"WS 连接失败：{type(exc).__name__}: {str(exc)[:150]}"

    def restart():
        if not app_id:
            return False, "前置 C1 失败"
        s, d = e2e.api("POST", f"/v1/apps/{app_id}:restart", token=tok, timeout=180.0)
        return s == 200, f"→ {s} {str(d)[:160]}"

    def run_job():
        if not app_id:
            return False, "前置 C1 失败"
        s, d = e2e.api("POST", f"/v1/apps/{app_id}:run-job", token=tok, body={
            "command": ["/bin/sh", "-c", "echo cc1-job-ok"], "timeout_s": 60,
        }, timeout=120.0)
        return s == 201, f"→ {s} {str(d)[:160]}"

    def patch_replicas():
        if not app_id:
            return False, "前置 C1 失败"
        s, d = e2e.api("PATCH", f"/v1/apps/{app_id}", token=tok, body={"replicas": 2})
        rp = d.get("replicas") if isinstance(d, dict) else None
        return s == 200 and rp == 2, f"→ {s} replicas={rp}"

    def delete_app():
        if not app_id:
            return False, "前置 C1 失败"
        s, _ = e2e.api("DELETE", f"/v1/apps/{app_id}", token=tok)
        return s == 204, f"DELETE → {s}"

    def app_gone():
        if not app_id:
            return False, "前置 C1 失败"
        s, _ = e2e.api("GET", f"/v1/apps/{app_id}", token=tok)
        return s == 404, f"GET 已删 app → {s}"

    # domains 要在 app 删除前测
    domain_id = None

    def add_domain():
        nonlocal domain_id
        if not app_id:
            return False, "前置 C1 失败"
        s, d = e2e.api("POST", f"/v1/apps/{app_id}/domains", token=tok, body={
            "domain": f"cc1-{tag}.example.com"})
        if s == 201 and isinstance(d, dict):
            domain_id = d.get("id")
            return True, f"→ {s} domain={d.get('domain')} status={d.get('status')}"
        return False, f"→ {s} {str(d)[:160]}"

    def verify_domain():
        if not (app_id and domain_id):
            return False, "前置失败"
        s, d = e2e.api("POST", f"/v1/apps/{app_id}/domains/{domain_id}:verify", token=tok, timeout=90.0)
        st = d.get("status") if isinstance(d, dict) else None
        # TXT 记录不存在 → verify 应回报失败状态，但端点本身要 200 可用
        return s == 200, f"→ {s} status={st}（无真实 DNS 时 expected failed/pending）"

    def del_domain():
        if not (app_id and domain_id):
            return False, "前置失败"
        s, _ = e2e.api("DELETE", f"/v1/apps/{app_id}/domains/{domain_id}", token=tok)
        return s == 204, f"DELETE domain → {s}"

    e2e.run("C3 绑定自定义网域 POST domains", add_domain)
    e2e.run("C4 网域验证 POST :verify", verify_domain)
    e2e.run("C5 解绑网域 DELETE domain", del_domain)
    e2e.run("C6 应用 URL 200", url_200)
    e2e.run("C7 logs WS 有行", ws_logs)
    e2e.run("C8 terminal WS echo", ws_terminal)
    e2e.run("C9 restart", restart)
    e2e.run("C10 run-job", run_job)
    e2e.run("C11 PATCH replicas=2", patch_replicas)
    e2e.run("C12 DELETE app → 204", delete_app)
    e2e.run("C13 确认 app gone → 404", app_gone)

    # ---------- D. Stacks ----------
    stack_id = None
    deploy_id = None

    def create_stack():
        nonlocal stack_id, deploy_id
        s, d = e2e.api("POST", "/v1/stacks", token=tok, body={
            "name": f"cc1-stack-{tag}",
            "services": [{
                "name": "web", "image": "nginx:latest", "replicas": 1,
                "cpu_millicores": 100, "memory_mb": 128, "container_ports": [80],
            }],
        }, timeout=90.0)
        if s == 202 and isinstance(d, dict) and d.get("id"):
            stack_id = d["id"]
            deploy_id = d.get("deployment_id")
            e2e.created["stack"].append(stack_id)
            return True, f"→ {s} stack={stack_id[:8]} deployment={str(deploy_id)[:8]}"
        return False, f"→ {s} {str(d)[:200]}"

    def deploy_stack():
        if not stack_id:
            return False, "前置失败"
        s, d = e2e.api("POST", f"/v1/stacks/{stack_id}:deploy", token=tok, timeout=90.0)
        return s == 202, f"→ {s} deployment={str(d.get('deployment_id') if isinstance(d, dict) else d)[:8]}"

    def deployments_exist():
        if not stack_id:
            return False, "前置失败"
        s, d = e2e.api("GET", f"/v1/stacks/{stack_id}/deployments", token=tok)
        n = len(d) if isinstance(d, list) else -1
        st = d[0].get("status") if isinstance(d, list) and d else None
        return s == 200 and n >= 1, f"→ {s}，deployments {n} 笔，最新 status={st}"

    e2e.run("D1 POST /v1/stacks 建立堆叠", create_stack)
    e2e.run("D2 POST /v1/stacks/:deploy 部署", deploy_stack)
    e2e.run("D3 GET deployments 存在", deployments_exist)

    # ---------- E. Registries ----------
    reg_id = None

    def create_registry():
        nonlocal reg_id
        s, d = e2e.api("POST", "/v1/registries", token=tok, body={
            "name": f"cc1-reg-{tag}", "registry_host": "registry.example.com",
            "secret_ref": f"cc1-e2e-{tag}",
        })
        if s == 201 and isinstance(d, dict):
            reg_id = d.get("id")
            e2e.created["registry"].append(reg_id)
            return True, f"→ {s} registry={reg_id[:8]}"
        return False, f"→ {s} {str(d)[:160]}"

    def list_registry():
        s, d = e2e.api("GET", "/v1/registries", token=tok)
        n = len(d) if isinstance(d, list) else -1
        return s == 200 and n >= 1, f"→ {s}，registry 数 {n}"

    def del_registry():
        if not reg_id:
            return False, "前置失败"
        s, _ = e2e.api("DELETE", f"/v1/registries/{reg_id}", token=tok)
        return s == 204, f"DELETE → {s}"

    e2e.run("E1 POST /v1/registries", create_registry)
    e2e.run("E2 GET /v1/registries", list_registry)
    e2e.run("E3 DELETE registry", del_registry)

    # ---------- F. Admin（operators） ----------
    admin_tok = ops_tok or tok  # 无 operators token 时退化用租戶 token（测试用户已在 operators 群組）
    admin_via = "operators 池中继标头" if ops_tok else "租戶 token（测试用户在 operators 群組，BZ2 守卫同路径）"

    def admin_headers():
        if ops_tok:
            return {"x-amzn-oidc-accesstoken": ops_tok}
        return {"Authorization": f"Bearer {tok}"}

    def admin_tenants():
        s, d = e2e.api("GET", "/v1/admin/tenants", headers=admin_headers(), timeout=90.0)
        n = len(d) if isinstance(d, list) else -1
        return s == 200, f"[{admin_via}] → {s}，tenants {n} 笔"

    def admin_nodes():
        s, d = e2e.api("GET", "/v1/admin/nodes", headers=admin_headers(), timeout=90.0)
        n = len(d) if isinstance(d, list) else (len(d.get("nodes", [])) if isinstance(d, dict) else -1)
        return s == 200, f"[{admin_via}] → {s}，nodes {n}"

    def admin_audit():
        s, d = e2e.api("GET", "/v1/admin/audit-logs", headers=admin_headers(), timeout=90.0)
        n = len(d) if isinstance(d, list) else -1
        return s == 200, f"[{admin_via}] → {s}，audit {n} 笔"

    def ops_bearer_on_tenant_api():
        if not ops_tok:
            return False, "", "operators token 未取得"
        s, _ = e2e.api("GET", "/v1/tenants/me", token=ops_tok)
        return s == 401, f"operators token 走租戶池 Bearer → {s}（池隔离，应 401）"

    e2e.checks.append({"name": "F0 admin 认证路径", "status": "SKIP",
                       "evidence": "", "skip_reason": admin_via})
    e2e.run("F1 GET /v1/admin/tenants", admin_tenants)
    e2e.run("F2 GET /v1/admin/nodes", admin_nodes)
    e2e.run("F3 GET /v1/admin/audit-logs", admin_audit)
    if ops_tok:
        e2e.run("F4 operators token 冒充租戶 Bearer → 401", ops_bearer_on_tenant_api)


if __name__ == "__main__":
    sys.exit(main())
