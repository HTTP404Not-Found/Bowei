"""Custom domain tests (task 2.4).

DNS resolution + certificate provisioning are injected hooks; no network.
"""
from __future__ import annotations

import pytest

from app.models import App, CustomDomain, DomainStatus
from app.services import domains as dom_svc

HDRS = {"X-Test-Sub": "test-sub-alice"}


@pytest.fixture()
def app_row(client, tenant, db_session):
    resp = client.post(
        "/v1/apps",
        json={"name": "site", "image": "nginx:latest"},
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.fixture(autouse=True)
def _reset_hooks():
    yield
    dom_svc.set_dns_resolver(None)
    dom_svc.set_certificate_provisioner(None)


def test_add_domain_returns_token_and_pending(app_row, client):
    resp = client.post(
        f"/v1/apps/{app_row['id']}/domains",
        json={"domain": "Example.COM."},
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["domain"] == "example.com"  # normalized
    assert body["status"] == "pending_verification"
    assert len(body["verification_token"]) == 32


def test_invalid_domain_rejected(app_row, client):
    for bad in ["", "not a domain", "foo.local", "-bad.example.com"]:
        resp = client.post(
            f"/v1/apps/{app_row['id']}/domains",
            json={"domain": bad},
            headers=HDRS,
        )
        assert resp.status_code == 400, (bad, resp.text)


def test_duplicate_domain_rejected(app_row, client, db_session):
    client.post(
        f"/v1/apps/{app_row['id']}/domains",
        json={"domain": "shop.example.com"},
        headers=HDRS,
    )
    resp = client.post(
        f"/v1/apps/{app_row['id']}/domains",
        json={"domain": "SHOP.example.com"},
        headers=HDRS,
    )
    assert resp.status_code == 404 or resp.status_code == 400  # app scoping or duplicate


def test_verify_success_advances_to_active(app_row, client, db_session, monkeypatch):
    from app.config import settings as real_settings

    class FakeSettings:
        custom_domain_cname_target = "ingress.hwyuan.uk"

    import app.config as config_mod

    monkeypatch.setattr(config_mod, "settings", FakeSettings())

    resp = client.post(
        f"/v1/apps/{app_row['id']}/domains",
        json={"domain": "shop.example.com"},
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    dom_id = resp.json()["id"]

    seen = {}

    def resolver(record: str, rtype: str):
        seen[(record, rtype)] = True
        if rtype == "TXT":
            token = (
                db_session.query(CustomDomain)
                .filter(CustomDomain.id == dom_id)
                .one()
                .verification_token
            )
            return [f'"{token}"' ]
        return ["ingress.hwyuan.uk."]

    dom_svc.set_dns_resolver(resolver)
    dom_svc.set_certificate_provisioner(lambda d: f"arn:aws:acm:fake:{d}")

    resp = client.post(
        f"/v1/apps/{app_row['id']}/domains/{dom_id}:verify", headers=HDRS
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "active"
    assert seen[("_hwyuan-verify.shop.example.com", "TXT")]
    assert seen[("shop.example.com", "CNAME")]

    row = db_session.query(CustomDomain).filter(CustomDomain.id == dom_id).one()
    assert row.status == DomainStatus.ACTIVE
    assert row.certificate_ref == "arn:aws:acm:fake:shop.example.com"
    assert row.txt_verified_at is not None
    assert row.cname_verified_at is not None


def test_verify_txt_failure_marks_failed(app_row, client, db_session):
    resp = client.post(
        f"/v1/apps/{app_row['id']}/domains",
        json={"domain": "shop.example.com"},
        headers=HDRS,
    )
    dom_id = resp.json()["id"]
    dom_svc.set_dns_resolver(lambda record, rtype: ["wrong-value"])
    resp = client.post(
        f"/v1/apps/{app_row['id']}/domains/{dom_id}:verify", headers=HDRS
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "failed"
    row = db_session.query(CustomDomain).filter(CustomDomain.id == dom_id).one()
    assert row.status == DomainStatus.FAILED
    assert "TXT" in (row.last_error or "")


def test_verify_without_resolver_fails_loudly(app_row, client, db_session):
    resp = client.post(
        f"/v1/apps/{app_row['id']}/domains",
        json={"domain": "shop.example.com"},
        headers=HDRS,
    )
    dom_id = resp.json()["id"]
    resp = client.post(
        f"/v1/apps/{app_row['id']}/domains/{dom_id}:verify", headers=HDRS
    )
    assert resp.json()["status"] == "failed"
    row = db_session.query(CustomDomain).filter(CustomDomain.id == dom_id).one()
    assert "DNS resolver" in (row.last_error or "")


def test_delete_domain(app_row, client, db_session):
    resp = client.post(
        f"/v1/apps/{app_row['id']}/domains",
        json={"domain": "shop.example.com"},
        headers=HDRS,
    )
    dom_id = resp.json()["id"]
    assert (
        client.delete(f"/v1/apps/{app_row['id']}/domains/{dom_id}", headers=HDRS).status_code
        == 204
    )
    assert db_session.query(CustomDomain).count() == 0


def test_domain_isolated_between_tenants(app_row, client, db_session):
    from app.services.tenants import create_tenant

    resp = client.post(
        f"/v1/apps/{app_row['id']}/domains",
        json={"domain": "shop.example.com"},
        headers=HDRS,
    )
    dom_id = resp.json()["id"]
    create_tenant(db_session, "bob", cognito_sub="test-sub-bob")
    # bob cannot see alice's app
    r = client.get(f"/v1/apps/{app_row['id']}/domains", headers={"X-Test-Sub": "test-sub-bob"})
    assert r.status_code == 404
