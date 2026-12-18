"""Subdomain allocation (task 1.39 DoD) + app subdomain integration."""
from datetime import datetime, timedelta, timezone

import pytest

from app.models import App, AppMode, AppOS, Subdomain, SubdomainStatus, Tenant
from app.services import subdomains as svc


def _make_app(db, tenant: Tenant, name="web") -> App:
    app = App(
        tenant_id=tenant.id,
        name=name,
        image="nginx:latest",
        os=AppOS.LINUX,
        mode=AppMode.SERVICE,
        run_options={},
    )
    db.add(app)
    db.flush()
    return app


# ---------- label validation ----------
@pytest.mark.parametrize(
    "app_name,username,ok",
    [
        ("web", "alice", True),
        ("my-app", "alice", True),
        ("www", "alice", False),        # reserved
        ("api", "bob", False),          # reserved
        ("console", "bob", False),      # reserved
        ("-web", "alice", False),       # leading dash
        ("web-", "alice", False),       # trailing dash
        ("my--app", "alice", False),    # double dash
        ("WEB", "alice", False),        # uppercase
        ("web", "alice-x", False),      # username with dash
        ("web", "ab", False),           # username too short
    ],
)
def test_build_subdomain_label(app_name, username, ok):
    assert svc.build_subdomain_label(app_name, username).ok is ok


def test_label_length_limit():
    # 63-char cap on the whole label
    app_name = "a" * 42
    username = "b" * 20  # 42 + 1 + 20 = 63 -> ok
    assert svc.build_subdomain_label(app_name, username).ok
    app_name = "a" * 43  # 43 + 1 + 20 = 64 -> too long
    assert not svc.build_subdomain_label(app_name, "b" * 20).ok


# ---------- uniqueness + auto suffix ----------
def test_unique_allocation(db_session, tenant):
    app1 = _make_app(db_session, tenant, "web")
    app2 = _make_app(db_session, tenant, "web")
    s1 = svc.allocate_subdomain(db_session, tenant, app1)
    s2 = svc.allocate_subdomain(db_session, tenant, app2)
    assert s1.label == "web-alice"
    assert s2.label == "web-alice-2"  # conflict -> automatic suffix
    assert s1.fqdn == "web-alice.apps.hwyuan.uk"
    assert s2.fqdn == "web-alice-2.apps.hwyuan.uk"


def test_unique_index_enforced(db_session, tenant):
    """DB unique index refuses a duplicate label even if service logic missed it."""
    from sqlalchemy.exc import IntegrityError

    app1 = _make_app(db_session, tenant, "web")
    svc.allocate_subdomain(db_session, tenant, app1)
    app2 = _make_app(db_session, tenant, "web")
    dup = Subdomain(
        label="web-alice",
        fqdn="web-alice.apps.hwyuan.uk",
        tenant_id=tenant.id,
        app_id=app2.id,
        status=SubdomainStatus.ACTIVE,
    )
    db_session.add(dup)
    with pytest.raises(IntegrityError):
        db_session.flush()


# ---------- recovery period ----------
def _with_window(monkeypatch, days: int):
    """WORKPKG-QS1：default release_days=0（即刻釋放）；回收期視窗行為
    的測試以 dataclasses.replace 把 settings 設為指定天數（conftest 同款模式）。"""
    import dataclasses

    from app.config import settings as app_settings

    monkeypatch.setattr(
        svc, "settings", dataclasses.replace(app_settings, subdomain_release_days=days)
    )


def test_release_enters_recovery(db_session, tenant):
    app = _make_app(db_session, tenant, "web")
    sub = svc.allocate_subdomain(db_session, tenant, app)
    svc.release_subdomain(db_session, sub)
    assert sub.status == SubdomainStatus.IN_RECOVERY
    assert sub.released_at is not None
    # WORKPKG-QS1：default SUBDOMAIN_RELEASE_DAYS=0 → 刪 app 後即刻釋放
    # （recoverable_at == released_at）；欄位保留供審計。
    assert sub.recoverable_at - sub.released_at == timedelta(0)


def test_release_with_configured_window(db_session, tenant, monkeypatch):
    _with_window(monkeypatch, 30)
    app = _make_app(db_session, tenant, "web")
    sub = svc.allocate_subdomain(db_session, tenant, app)
    svc.release_subdomain(db_session, sub)
    assert sub.status == SubdomainStatus.IN_RECOVERY
    delta = sub.recoverable_at - sub.released_at
    assert delta == timedelta(days=30)


def test_release_immediate_reuse_by_default(db_session, tenant):
    """WORKPKG-QS1：default（0 天）→ release 後網址即刻可用／可重用。"""
    app = _make_app(db_session, tenant, "web")
    sub = svc.allocate_subdomain(db_session, tenant, app)
    svc.release_subdomain(db_session, sub)
    assert svc.is_reusable(sub)
    assert svc._label_available(db_session, "web-alice")
    vr = svc.check_subdomain(db_session, "web-alice")
    assert vr.ok, vr.reason
    # 同名新 app 重用原 label（唔加 suffix）。
    app2 = _make_app(db_session, tenant, "web")
    s2 = svc.allocate_subdomain(db_session, tenant, app2)
    assert s2.label == "web-alice"
    assert s2.id == sub.id  # 原地重用舊 row（unique index 唔會逼出 suffix）
    assert s2.status == SubdomainStatus.ACTIVE


def test_label_not_reusable_during_recovery(db_session, tenant, monkeypatch):
    _with_window(monkeypatch, 30)
    app = _make_app(db_session, tenant, "web")
    sub = svc.allocate_subdomain(db_session, tenant, app)
    svc.release_subdomain(db_session, sub)
    # Immediately after release: not reusable, not available.
    assert not svc.is_reusable(sub)
    assert not svc._label_available(db_session, "web-alice")
    # Other tenants get a suffixed label instead.
    other_app = _make_app(db_session, tenant, "web")
    s2 = svc.allocate_subdomain(db_session, tenant, other_app)
    assert s2.label == "web-alice-2"


def test_label_reusable_after_recovery_window(db_session, tenant, monkeypatch):
    _with_window(monkeypatch, 30)
    app = _make_app(db_session, tenant, "web")
    sub = svc.allocate_subdomain(db_session, tenant, app)
    svc.release_subdomain(db_session, sub)
    # Fast-forward past the recovery window.
    future = datetime.now(timezone.utc) + timedelta(days=31)
    assert svc.is_reusable(sub, now=future)
    assert svc._label_available(db_session, "web-alice", now=future)


def test_label_available_handles_naive_db_roundtrip(db_session, tenant, monkeypatch):
    """Regression（生产 2026-12-16 POST /v1/apps 500）：SQLite round-trip 給 naive datetime。

    DELETE app 後同名 POST 重用 label；``recoverable_at``（naive，自 DB 載入）
    與 ``now``（aware）直接比較會拋 TypeError → 500。修復後不得例外。
    """
    _with_window(monkeypatch, 30)
    app = _make_app(db_session, tenant, "web")
    sub = svc.allocate_subdomain(db_session, tenant, app)
    svc.release_subdomain(db_session, sub)
    db_session.commit()
    db_session.expire_all()  # 強制自 DB 重載 → SQLite 回傳 naive datetime
    # 不得拋 TypeError；label 仍在回收期內 → 不可用。
    assert svc._label_available(db_session, "web-alice") is False
    # 同名新 app 應自動取 suffix label，而非崩潰。
    app2 = _make_app(db_session, tenant, "web")
    s2 = svc.allocate_subdomain(db_session, tenant, app2)
    assert s2.label == "web-alice-2"


def test_check_endpoint(client, db_session, tenant):
    app = _make_app(db_session, tenant, "web")
    svc.allocate_subdomain(db_session, tenant, app)
    db_session.commit()

    r = client.get("/v1/subdomains/check/web-alice")
    assert r.status_code == 200
    assert r.json()["available"] is False

    r = client.get("/v1/subdomains/check/free-alice")
    assert r.status_code == 200
    assert r.json()["available"] is True

    r = client.get("/v1/subdomains/check/www-alice")
    assert r.json()["available"] is False
    assert "保留字" in r.json()["reason"]
