"""工作包 RP（限定 email 註冊）：PreSignUp Lambda 域名白名單邏輯測試。

直接載入 lambda/presignup-domain-allowlist/lambda_function.py（离线、不打 AWS），
验证域名白名單判定。活線驗證（SignUp API 假域名被拒／白名单域名可注册）
记录于 docs/WORKPKG-RP.md。
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

LAMBDA_PATH = (
    Path(__file__).resolve().parents[2]
    / "lambda"
    / "presignup-domain-allowlist"
    / "lambda_function.py"
)


def _load_lambda(monkeypatch, allowed: str = "@asia.edu.tw,@live.asia.edu.tw"):
    monkeypatch.setenv("ALLOWED_EMAIL_DOMAINS", allowed)
    spec = importlib.util.spec_from_file_location("presignup_fn", LAMBDA_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _event(email: str) -> dict:
    return {"request": {"userAttributes": {"email": email}}}


def test_allowed_domains_pass(monkeypatch):
    mod = _load_lambda(monkeypatch)
    for email in ("a@asia.edu.tw", "b@live.asia.edu.tw", "C@ASIA.EDU.TW"):
        out = mod.lambda_handler(_event(email), None)
        assert out["request"]["userAttributes"]["email"] == email


def test_fake_domain_rejected(monkeypatch):
    mod = _load_lambda(monkeypatch)
    with pytest.raises(Exception, match="不在允许范围"):
        mod.lambda_handler(_event("someone@gmail.com"), None)


def test_lookalike_domain_rejected(monkeypatch):
    mod = _load_lambda(monkeypatch)
    with pytest.raises(Exception, match="不在允许范围"):
        mod.lambda_handler(_event("x@evil-asia.edu.tw"), None)
    with pytest.raises(Exception, match="不在允许范围"):
        mod.lambda_handler(_event("x@asia.edu.tw.evil.com"), None)


def test_missing_email_rejected(monkeypatch):
    mod = _load_lambda(monkeypatch)
    with pytest.raises(Exception):
        mod.lambda_handler({"request": {"userAttributes": {}}}, None)


def test_custom_allowlist_env(monkeypatch):
    mod = _load_lambda(monkeypatch, allowed="@example.org")
    assert mod.lambda_handler(_event("u@example.org"), None)
    with pytest.raises(Exception, match="不在允许范围"):
        mod.lambda_handler(_event("u@asia.edu.tw"), None)