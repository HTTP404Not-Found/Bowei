"""PR6 自測：DNS resolver 注入、ACM validation 狀態機、路由同步、孤兒清理。

零網路：resolver／provisioner／路由執行器全部使用注入假物件
（conftest 零網路原則）；測試不打真 DNS、不呼叫真 kubectl。
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app import config as config_mod
from app.jobs import domain_sync as sync_job
from app.models import App, CustomDomain, DomainStatus, Tenant
from app.services import dns_resolver, domain_routing
from app.services import domains as dom_svc

HDRS = {"X-Test-Sub": "test-sub-alice"}


@pytest.fixture(autouse=True)
def _reset_hooks():
    """每個測試還原注入 hook 預設狀態（與 test_domains_wpv 一致）。"""
    yield
    dom_svc.set_dns_resolver(None)
    dom_svc.set_certificate_provisioner(None)
    sync_job.set_route_applier(None)
    sync_job.set_route_deleter(None)


@pytest.fixture()
def app_row(client, tenant, db_session):
    resp = client.post("/v1/apps", json={"name": "site", "image": "nginx:latest"}, headers=HDRS)
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.fixture()
def fake_settings(monkeypatch):
    class FakeSettings:
        custom_domain_cname_target = "nlb.example.com"

    monkeypatch.setattr(config_mod, "settings", FakeSettings())


def _add_domain(client, app_id, domain):
    resp = client.post(f"/v1/apps/{app_id}/domains", json={"domain": domain}, headers=HDRS)
    assert resp.status_code == 201, resp.text
    return resp.json()


# ---------------------------------------------------------------- P0-1 resolver


def test_dns_resolver_backend_none_does_not_inject(monkeypatch):
    monkeypatch.delenv("DNS_RESOLVER_BACKEND", raising=False)
    monkeypatch.delenv("DNS_RESOLVER_SERVERS", raising=False)
    assert dns_resolver.apply_dns_resolver_backend() == "none"
    assert dom_svc._dns_resolver is None


def test_resolver_fn_formats_records_and_fqdn():
    class _TXT:
        def __iter__(self):
            yield type("RR", (), {"strings": [b"tok", b"en"]})()

    class _CNAME:
        def __iter__(self):
            yield type("RR", (), {"target": "ingress.example.com."})()

    class FakeResolver:
        def __init__(self):
            self.calls = []

        def resolve(self, name, rtype):
            self.calls.append((name, rtype))
            return _TXT() if rtype == "TXT" else _CNAME()

    fake = FakeResolver()
    fn = dns_resolver.make_resolver_fn(fake)
    assert fn("shop.example.com", "TXT") == ["token"]
    assert fn("shop.example.com", "CNAME") == ["ingress.example.com."]
    # FQDN（結尾加點）避免 ndots:5 search domain 展開
    assert fake.calls[0] == ("shop.example.com.", "TXT")


def test_dns_resolver_system_builds_resolver(monkeypatch):
    monkeypatch.setenv("DNS_RESOLVER_BACKEND", "system")
    monkeypatch.setenv("DNS_RESOLVER_SERVERS", "1.1.1.1,8.8.8.8")
    backend = dns_resolver.apply_dns_resolver_backend()
    assert backend == "system"
    assert dom_svc._dns_resolver is not None
    assert dns_resolver._servers() == ["1.1.1.1", "8.8.8.8"]


# ------------------------------------------------- P1-3 ACM validation 狀態機


def test_verify_pending_cert_stays_verified_with_validation_cname(
    client, app_row, db_session, fake_settings
):
    dom = _add_domain(client, app_row["id"], "shop.example.com")
    token = db_session.get(CustomDomain, dom["id"]).verification_token

    dom_svc.set_dns_resolver(
        lambda record, rtype: [f'"{token}"'] if rtype == "TXT" else ["nlb.example.com."]
    )
    state = {"status": "PENDING_VALIDATION"}

    def provisioner(domain):
        if state["status"] == "PENDING_VALIDATION":
            return {
                "certificate_arn": "arn:aws:acm:us-west-2:1:certificate/test",
                "status": "PENDING_VALIDATION",
                "validation_records": [
                    {
                        "name": "_abc.shop.example.com",
                        "value": "xyz.acm-validations.aws",
                        "type": "CNAME",
                    }
                ],
            }
        return {
            "certificate_arn": "arn:aws:acm:us-west-2:1:certificate/test",
            "status": "ISSUED",
            "validation_records": [],
        }

    dom_svc.set_certificate_provisioner(provisioner)
    url = f"/v1/apps/{app_row['id']}/domains/{dom['id']}:verify"

    resp = client.post(url, headers=HDRS)
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "verified"  # P1-3：validation 成功前不 active

    row = db_session.get(CustomDomain, dom["id"])
    assert row.cert_status == "PENDING_VALIDATION"
    assert row.cert_validation_name == "_abc.shop.example.com"
    assert row.cert_validation_value == "xyz.acm-validations.aws"
    assert "acm-validations.aws" in (row.last_error or "")

    listed = client.get(f"/v1/apps/{app_row['id']}/domains", headers=HDRS).json()
    assert listed[0]["cert_validation_name"] == "_abc.shop.example.com"
    assert listed[0]["cname_target"] == "nlb.example.com"  # P1-2：CNAME 目標曝光

    state["status"] = "ISSUED"
    resp = client.post(url, headers=HDRS)
    assert resp.json()["status"] == "active"
    row = db_session.get(CustomDomain, dom["id"])
    assert row.cert_status == "ISSUED"
    assert row.certificate_ref == "arn:aws:acm:us-west-2:1:certificate/test"


def test_verify_legacy_str_provisioner_marks_issued(
    client, app_row, db_session, fake_settings
):
    dom = _add_domain(client, app_row["id"], "legacy.example.com")
    token = db_session.get(CustomDomain, dom["id"]).verification_token
    dom_svc.set_dns_resolver(
        lambda record, rtype: [f'"{token}"'] if rtype == "TXT" else ["nlb.example.com."]
    )
    dom_svc.set_certificate_provisioner(lambda domain: "arn:aws:acm:legacy")
    resp = client.post(f"/v1/apps/{app_row['id']}/domains/{dom['id']}:verify", headers=HDRS)
    assert resp.json()["status"] == "active"
    row = db_session.get(CustomDomain, dom["id"])
    assert row.certificate_ref == "arn:aws:acm:legacy"
    assert row.cert_status == "ISSUED"


# --------------------------------------------------------- P1-5 孤兒網域清理


def test_orphan_domain_reclaimed_on_readd(client, app_row, db_session):
    dom = _add_domain(client, app_row["id"], "orphan.example.com")
    app = db_session.get(App, app_row["id"])
    app.deleted_at = datetime.now(timezone.utc)
    db_session.commit()

    app2 = client.post("/v1/apps", json={"name": "site2", "image": "nginx:latest"}, headers=HDRS)
    assert app2.status_code == 201, app2.text
    resp = client.post(
        f"/v1/apps/{app2.json()['id']}/domains",
        json={"domain": "ORPHAN.example.com"},
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text  # 孤兒自動回收，不再被「已被綁定」擋住

    rows = db_session.query(CustomDomain).filter(CustomDomain.domain == "orphan.example.com").all()
    assert len(rows) == 1
    assert rows[0].app_id == app2.json()["id"]
    assert rows[0].id != dom["id"]  # 舊綁定已移除、新綁定已建立


def test_delete_orphan_domain_via_api(client, app_row, db_session):
    dom = _add_domain(client, app_row["id"], "gone.example.com")
    app = db_session.get(App, app_row["id"])
    app.deleted_at = datetime.now(timezone.utc)
    db_session.commit()
    r = client.delete(f"/v1/apps/{app_row['id']}/domains/{dom['id']}", headers=HDRS)
    assert r.status_code == 204  # P1-5：孤兒綁定可移除（原本 404「應用不存在」）
    assert db_session.query(CustomDomain).filter(CustomDomain.id == dom["id"]).one_or_none() is None


def test_quota_count_excludes_orphan_rows(client, app_row, db_session, monkeypatch):
    from app.services import quotas

    counts: list[int] = []
    monkeypatch.setattr(quotas, "check_domain_count", lambda tenant, count: counts.append(count))

    _add_domain(client, app_row["id"], "a.example.com")
    app = db_session.get(App, app_row["id"])
    app.deleted_at = datetime.now(timezone.utc)
    db_session.commit()
    app2 = client.post("/v1/apps", json={"name": "site2", "image": "nginx:latest"}, headers=HDRS)
    _add_domain(client, app2.json()["id"], "b.example.com")

    # 孤兒列（屬已刪除 app）不計入：兩次新增看到的 count 都是 1
    # （若計入孤兒，第二次會看到 2）
    assert counts == [1, 1]


# ------------------------------------------------------- P1-4 路由同步＋孤兒清理


def test_build_manifests_shape():
    m = domain_routing.build_manifests("www.example.com", "t-x", "alice--site")
    cert = [x for x in m if x["kind"] == "Certificate"][0]
    assert cert["apiVersion"] == "cert-manager.io/v1"
    assert cert["spec"]["dnsNames"] == ["www.example.com"]
    assert cert["spec"]["issuerRef"] == {"name": "letsencrypt-prod", "kind": "ClusterIssuer"}
    ir = [x for x in m if x["kind"] == "IngressRoute"][0]
    assert ir["apiVersion"] == "traefik.io/v1alpha1"
    assert ir["spec"]["entryPoints"] == ["websecure"]
    assert ir["spec"]["routes"][0]["match"] == "Host(`www.example.com`)"
    assert ir["spec"]["routes"][0]["services"] == [{"name": "alice--site", "port": "http"}]
    name = ir["metadata"]["name"]
    assert name == "cd-www-example-com"
    assert ir["spec"]["tls"]["secretName"] == name + "-tls"

    dm = domain_routing.build_delete_manifests("www.example.com", "t-x")
    assert {x["kind"] for x in dm} == {"Certificate", "IngressRoute"}
    assert all(x["metadata"]["name"] == name for x in dm)


def test_route_sync_and_orphan_purge(client, app_row, db_session):
    applied: list[list] = []
    deleted: list[tuple] = []
    sync_job.set_route_applier(lambda manifests: applied.append(manifests))
    sync_job.set_route_deleter(lambda domain, namespace: deleted.append((domain, namespace)))

    tenant = db_session.query(Tenant).filter(Tenant.username == "alice").one()
    d1 = _add_domain(client, app_row["id"], "live.example.com")
    row = db_session.get(CustomDomain, d1["id"])
    row.status = DomainStatus.ACTIVE
    db_session.commit()

    summary = sync_job.run_once(db_session)
    assert summary["routed"] == 1
    m = applied[0]
    ir = [x for x in m if x["kind"] == "IngressRoute"][0]
    assert ir["metadata"]["namespace"] == tenant.namespace
    assert ir["spec"]["routes"][0]["services"][0]["name"] == f"{tenant.username}--site"

    _add_domain(client, app_row["id"], "gone2.example.com")
    app = db_session.get(App, app_row["id"])
    app.deleted_at = datetime.now(timezone.utc)
    db_session.commit()

    summary2 = sync_job.run_once(db_session)
    assert summary2["orphan_purged"] == 2
    assert ("live.example.com", tenant.namespace) in deleted
    assert ("gone2.example.com", tenant.namespace) in deleted
    assert db_session.query(CustomDomain).count() == 0


def test_ensure_domain_route_skips_non_active(client, app_row, db_session):
    applied: list[list] = []
    sync_job.set_route_applier(lambda manifests: applied.append(manifests))
    dom = _add_domain(client, app_row["id"], "pending.example.com")
    row = db_session.get(CustomDomain, dom["id"])  # PENDING，未 active
    assert sync_job.ensure_domain_route(db_session, row) is False
    assert applied == []


def test_ensure_schema_adds_missing_columns():
    from sqlalchemy import create_engine, inspect, text

    from app.db import ensure_schema

    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(
            text("CREATE TABLE custom_domains (id VARCHAR(32) PRIMARY KEY, domain VARCHAR(253))")
        )
    ensure_schema(engine)
    cols = {c["name"] for c in inspect(engine).get_columns("custom_domains")}
    assert {"cert_status", "cert_validation_name", "cert_validation_value"} <= cols
    ensure_schema(engine)  # 冪等（第二次不报错）