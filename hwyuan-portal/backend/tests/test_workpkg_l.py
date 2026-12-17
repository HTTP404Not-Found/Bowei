"""任務 1.36b registry 憑證端點＋1.33 真实 Cognito 接線＋1.40 kubectl logs 測試。

- registry credentials：PUT/GET/DELETE、明文只進 Secrets Manager、
  回應不含明文、刪除後 resolve_credential 拋 CredentialUnavailable。
- auth：注入 CognitoJwtVerifier（本地 RSA key＋本地 JWKS fixture，不打網路）
  走真实 JWT 路徑建立租戶；錯 iss／過期 token 回 401。
- k8s_exec：build_kubectl_logs_command 組裝、KubectlLogStreamer 用 fake
  runner 解析 timestamps、factory 依 K8S_LOG_BACKEND 切換。
"""
from __future__ import annotations

import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth import set_cognito_verifier
from app.cognito_jwt import CognitoJwtVerifier, JwksProvider
from app.main import app as fastapi_app
from app.models import App, AuditLog
from app.routers.registry_credentials import (
    CredentialUnavailable,
    resolve_credential,
)
from app.services import secrets_manager
from app.services import k8s_exec
from app.services.secrets_manager import InMemorySecretsManager
from app.config import settings

HDRS = {"X-Test-Sub": "test-sub-alice"}
SECRET_PASSWORD = "s3cr3t-do-not-log"


@pytest.fixture(autouse=True)
def _raise_rate_limit(monkeypatch):
    """限流 middleware 的計數跨測試累積（程序內 sliding window）；
    Settings 为 frozen dataclass，改以 dataclasses.replace 替換
    app.middleware 模块里的 settings 参照，monkeypatch 結束自動還原。"""
    import dataclasses

    from app import middleware as mw

    big = dataclasses.replace(
        settings,
        rate_limit_per_ip_per_minute=100000,
        rate_limit_per_tenant_per_minute=100000,
    )
    monkeypatch.setattr(mw, "settings", big)

ISSUER = "https://cognito-idp.us-west-2.amazonaws.com/us-west-2_TESTPOOL"
KID = "testkid-l"
_PRIVATE = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _jwk() -> dict:
    import base64

    nums = _PRIVATE.public_key().public_numbers()

    def b64(n: int) -> str:
        length = (n.bit_length() + 7) // 8
        return base64.urlsafe_b64encode(n.to_bytes(length, "big")).decode()

    return {"kty": "RSA", "use": "sig", "kid": KID, "alg": "RS256",
            "n": b64(nums.n), "e": b64(nums.e)}


def _make_token(sub: str = "cognito-sub-real", *, issuer: str = ISSUER,
                exp_delta: int = 3600) -> str:
    now = int(time.time())
    return jwt.encode(
        {"sub": sub, "iss": issuer, "iat": now, "exp": now + exp_delta,
         "cognito:groups": []},
        _PRIVATE, algorithm="RS256", headers={"kid": KID},
    )


@pytest.fixture()
def local_verifier():
    verifier = CognitoJwtVerifier(
        issuer=ISSUER,
        client_id="testclientid000000000000000",
        jwks_provider=JwksProvider("http://unused", fetch=lambda: {"keys": [_jwk()]}),
    )
    set_cognito_verifier(verifier)
    yield verifier
    set_cognito_verifier(None)


@pytest.fixture()
def sm_client():
    client = InMemorySecretsManager()
    secrets_manager.set_client(client)
    yield client
    secrets_manager.set_client(None)


@pytest.fixture()
def registry_id(client, tenant, sm_client):
    resp = client.post(
        "/v1/registries",
        json={"name": "ghcr", "registry_host": "ghcr.io", "secret_ref": ""},
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


# ---------------------------------------------------------------------------
# 1.36b registry credentials
# ---------------------------------------------------------------------------


def test_put_credentials_stores_secret_and_returns_ref(client, tenant, registry_id, sm_client):
    resp = client.put(
        f"/v1/registries/{registry_id}/credentials",
        json={"username": "bot", "password": SECRET_PASSWORD},
        headers=HDRS,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["exists"] is True
    assert body["revoked"] is False
    assert body["secret_ref"]  # reference, not plaintext
    # 明文只存在 Secrets Manager（in-memory store），不在回應、不在 DB
    assert SECRET_PASSWORD not in resp.text
    stored = sm_client.get_secret(body["secret_ref"])
    assert stored == {"username": "bot", "password": SECRET_PASSWORD,
                      "registry_host": "ghcr.io"}


def test_get_credentials_never_returns_plaintext(client, registry_id, sm_client):
    client.put(
        f"/v1/registries/{registry_id}/credentials",
        json={"username": "bot", "password": SECRET_PASSWORD},
        headers=HDRS,
    )
    resp = client.get(f"/v1/registries/{registry_id}/credentials", headers=HDRS)
    assert resp.status_code == 200
    assert resp.json()["exists"] is True
    assert SECRET_PASSWORD not in resp.text


def test_delete_credentials_revokes_and_blocks_reuse(client, db_session, registry_id, sm_client):
    put = client.put(
        f"/v1/registries/{registry_id}/credentials",
        json={"username": "bot", "password": SECRET_PASSWORD},
        headers=HDRS,
    )
    ref = put.json()["secret_ref"]
    dele = client.delete(f"/v1/registries/{registry_id}/credentials", headers=HDRS)
    assert dele.status_code == 200
    assert dele.json()["revoked"] is True
    assert dele.json()["exists"] is False
    # SM 中 secret 已删除
    assert sm_client.get_secret(ref) is None
    # 「刪除後不能再用」：resolve 抛 CredentialUnavailable
    with pytest.raises(CredentialUnavailable):
        resolve_credential(db_session, registry_id, sm_client)
    # audit log 有記錄
    logs = db_session.query(AuditLog).filter(
        AuditLog.action == "registry.credentials.delete"
    ).all()
    assert len(logs) == 1


def test_delete_credentials_idempotent(client, registry_id, sm_client):
    for _ in range(2):
        resp = client.delete(f"/v1/registries/{registry_id}/credentials", headers=HDRS)
        assert resp.status_code == 200
        assert resp.json()["revoked"] is True


def test_credentials_require_own_tenant(client, tenant, registry_id, sm_client):
    other = {"X-Test-Sub": "test-sub-other"}
    resp = client.get(f"/v1/registries/{registry_id}/credentials", headers=other)
    assert resp.status_code == 404  # 其他租戶查不到（租戶尚未建立→404）


def test_resolve_credential_returns_plaintext_for_pull_path(client, db_session, registry_id, sm_client):
    client.put(
        f"/v1/registries/{registry_id}/credentials",
        json={"username": "bot", "password": SECRET_PASSWORD},
        headers=HDRS,
    )
    payload = resolve_credential(db_session, registry_id, sm_client)
    assert payload["password"] == SECRET_PASSWORD


def test_secret_name_convention():
    assert secrets_manager.secret_name_for("t1", "r1") == "hwyuan/tenants/t1/registries/r1"


# ---------------------------------------------------------------------------
# 1.33 真实 Cognito 接線（auth.py → CognitoJwtVerifier）
# ---------------------------------------------------------------------------


def test_real_cognito_jwt_creates_tenant(client, local_verifier):
    token = _make_token(sub="cognito-sub-real")
    resp = client.post(
        "/v1/tenants",
        json={"username": "realuser"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["username"] == "realuser"
    me = client.get("/v1/tenants/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200


def test_real_cognito_wrong_issuer_rejected(client, local_verifier):
    token = _make_token(issuer="https://cognito-idp.us-west-2.amazonaws.com/us-west-2_OTHER")
    resp = client.get(
        "/v1/tenants/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 401


def test_real_cognito_expired_token_rejected(client, local_verifier):
    token = _make_token(exp_delta=-60)
    resp = client.get(
        "/v1/tenants/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 401


def test_real_cognito_bad_signature_rejected(client, local_verifier):
    other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = int(time.time())
    token = jwt.encode(
        {"sub": "x", "iss": ISSUER, "iat": now, "exp": now + 60},
        other_key, algorithm="RS256", headers={"kid": KID},
    )
    resp = client.get("/v1/tenants/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401


def test_x_test_sub_still_works_without_verifier(client, tenant):
    # 未注入 verifier 且無 COGNITO_ISSUER env →  development fallback 不变
    resp = client.get("/v1/tenants/me", headers=HDRS)
    assert resp.status_code == 200


# ---------------------------------------------------------------------------
# 1.40 kubectl logs backend
# ---------------------------------------------------------------------------


def _fake_app() -> App:
    return App(id="app-x", tenant_id="tenant-y", name="demo", image="nginx")


def test_build_kubectl_logs_command_basic():
    cmd = k8s_exec.build_kubectl_logs_command(
        _fake_app(), k8s_exec.LogStreamRequest(tail=50, follow=False)
    )
    assert cmd[0] == "kubectl"
    assert cmd[1] == "logs"
    assert "-n" in cmd and "tenant-tenant-y" in cmd
    assert "hwyuan.uk/app-id=app-x" in cmd
    assert "--tail=50" in cmd
    assert "--timestamps" in cmd
    assert "-f" not in cmd


def test_build_kubectl_logs_command_follow_since_container():
    cmd = k8s_exec.build_kubectl_logs_command(
        _fake_app(),
        k8s_exec.LogStreamRequest(
            tail=10, follow=True, since="2026-01-01T00:00:00Z", container="web"
        ),
    )
    assert "-f" in cmd
    assert "--since-time=2026-01-01T00:00:00Z" in cmd
    assert cmd[cmd.index("-c") + 1] == "web"


def test_kubectl_log_streamer_parses_timestamps():
    import asyncio

    lines = [
        b"2026-01-01T00:00:00.000000Z hello world\n",
        b"2026-01-01T00:00:01.000000Z second line\n",
        b"\n",
        b"no-timestamp-line\n",
    ]

    async def fake_runner(argv):
        for ln in lines:
            yield ln

    async def collect():
        streamer = k8s_exec.KubectlLogStreamer(runner=fake_runner)
        return [
            f
            async for f in streamer.stream(
                _fake_app(), k8s_exec.LogStreamRequest()
            )
        ]

    frames = asyncio.run(collect())
    assert len(frames) == 3
    assert frames[0].timestamp == "2026-01-01T00:00:00.000000Z"
    assert frames[0].line == "hello world"
    assert frames[2].timestamp == ""
    assert frames[2].line == "no-timestamp-line"


def test_build_kubectl_logs_command_pod_name_targeting():
    """BR1：pod_name 給定時 → 以 pod 名稱直接定位（不用 label selector）。"""
    cmd = k8s_exec.build_kubectl_logs_command(
        _fake_app(),
        k8s_exec.LogStreamRequest(tail=20, follow=True),
        pod_name="demo--nextcloud-abc",
    )
    assert cmd[0] == "kubectl"
    assert cmd[1] == "logs"
    assert cmd[2] == "demo--nextcloud-abc"
    assert "-l" not in cmd
    assert "-n" in cmd and "tenant-tenant-y" in cmd
    assert "--tail=20" in cmd
    assert "--timestamps" in cmd
    assert "-f" in cmd


def test_instance_label_value():
    """BR1：instance label 值 = <tenant.username>--<app.name>；缺 tenant/name 時 None。"""
    from app.models import Tenant

    app = App(id="app-x", tenant_id="tenant-y", name="nextcloud", image="nginx")
    assert k8s_exec.instance_label_value(app) is None  # 無 tenant
    app.tenant = Tenant(id="t-demo", username="demo", namespace="t-demo")
    assert k8s_exec.instance_label_value(app) == "demo--nextcloud"


def test_kubectl_log_streamer_pod_resolver():
    """BR1：resolver 命中 → 以 pod 名稱定位；回傳 None／拋例外 → 退化 label selector。"""
    import asyncio

    seen_cmds: list[list[str]] = []

    async def fake_runner(argv):
        seen_cmds.append(list(argv))
        yield b"2026-01-01T00:00:00.000000Z ok\n"

    async def resolver_hit(app):
        return "demo--nextcloud-abc"

    async def resolver_none(app):
        return None

    async def resolver_boom(app):
        raise RuntimeError("k8s api down")

    async def collect(streamer):
        return [
            f
            async for f in streamer.stream(_fake_app(), k8s_exec.LogStreamRequest())
        ]

    frames = asyncio.run(
        collect(
            k8s_exec.KubectlLogStreamer(runner=fake_runner, pod_resolver=resolver_hit)
        )
    )
    assert len(frames) == 1
    assert seen_cmds[-1][2] == "demo--nextcloud-abc"
    assert "-l" not in seen_cmds[-1]

    asyncio.run(
        collect(
            k8s_exec.KubectlLogStreamer(runner=fake_runner, pod_resolver=resolver_none)
        )
    )
    assert "-l" in seen_cmds[-1]
    assert "hwyuan.uk/app-id=app-x" in seen_cmds[-1]

    asyncio.run(
        collect(
            k8s_exec.KubectlLogStreamer(runner=fake_runner, pod_resolver=resolver_boom)
        )
    )
    assert "-l" in seen_cmds[-1]


def test_get_log_streamer_factory_switch(monkeypatch):
    monkeypatch.delenv("K8S_LOG_BACKEND", raising=False)
    assert isinstance(k8s_exec.get_log_streamer(), k8s_exec.MockLogStreamer)
    monkeypatch.setenv("K8S_LOG_BACKEND", "kubectl")
    assert isinstance(k8s_exec.get_log_streamer(), k8s_exec.KubectlLogStreamer)