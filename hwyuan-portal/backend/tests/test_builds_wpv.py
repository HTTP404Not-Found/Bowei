"""Git build job tests (task 2.7)."""
from __future__ import annotations

from app.models import BuildJob, BuildStatus
from app.services import builds as build_svc

HDRS = {"X-Test-Sub": "test-sub-alice"}

import pytest


@pytest.fixture(autouse=True)
def _reset_runner():
    yield
    build_svc.set_build_runner(None)


def test_register_public_github_url(client, tenant):
    resp = client.post(
        "/v1/builds",
        json={"repo_url": "https://github.com/acme/site", "image_name": "site"},
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "queued"  # no runner configured offline
    assert body["repo_ref"] == "main"
    assert "build runner" in (body["error_message"] or "")


def test_register_rejects_non_github_urls(client, tenant):
    for bad in [
        "http://github.com/acme/site",
        "https://gitlab.com/acme/site",
        "https://github.com/acme",
        "git@github.com:acme/site.git",
        "file:///etc/passwd",
        "",
    ]:
        resp = client.post("/v1/builds", json={"repo_url": bad}, headers=HDRS)
        assert resp.status_code == 400, (bad, resp.text)


def test_runner_moves_job_to_succeeded_with_digest(client, tenant, db_session):
    def runner(job: BuildJob):
        job.status = BuildStatus.PUSHING
        job.image_digest = "sha256:" + "a" * 64
        job.status = BuildStatus.SUCCEEDED
        from datetime import datetime, timezone

        job.finished_at = datetime.now(timezone.utc)

    build_svc.set_build_runner(runner)
    resp = client.post(
        "/v1/builds",
        json={"repo_url": "https://github.com/acme/site.git"},
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "succeeded"
    assert body["image_digest"] == "sha256:" + "a" * 64
    assert body["started_at"] is not None
    assert body["finished_at"] is not None


def test_runner_failure_marks_failed(client, tenant):
    def runner(job: BuildJob):
        raise RuntimeError("BuildKit unavailable")

    build_svc.set_build_runner(runner)
    resp = client.post(
        "/v1/builds",
        json={"repo_url": "https://github.com/acme/site"},
        headers=HDRS,
    )
    body = resp.json()
    assert body["status"] == "failed"
    assert "BuildKit unavailable" in body["error_message"]


def test_cancel_queued_job(client, tenant):
    resp = client.post(
        "/v1/builds",
        json={"repo_url": "https://github.com/acme/site"},
        headers=HDRS,
    )
    job_id = resp.json()["id"]
    resp = client.post(f"/v1/builds/{job_id}:cancel", headers=HDRS)
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "cancelled"
    # Cancelling again -> 409
    resp = client.post(f"/v1/builds/{job_id}:cancel", headers=HDRS)
    assert resp.status_code == 409


def test_build_jobs_isolated_between_tenants(client, tenant, db_session):
    from app.services.tenants import create_tenant

    resp = client.post(
        "/v1/builds",
        json={"repo_url": "https://github.com/acme/site"},
        headers=HDRS,
    )
    job_id = resp.json()["id"]
    create_tenant(db_session, "bob", cognito_sub="test-sub-bob")
    r = client.get(f"/v1/builds/{job_id}", headers={"X-Test-Sub": "test-sub-bob"})
    assert r.status_code == 404
    assert client.get("/v1/builds", headers={"X-Test-Sub": "test-sub-bob"}).json() == []


def test_list_builds_newest_first(client, tenant, db_session):
    """QD3：GET /v1/builds 由最新到最舊（created_at desc，相同時 id desc）。"""
    from datetime import datetime, timedelta, timezone

    resp = client.post(
        "/v1/builds",
        json={"repo_url": "https://github.com/acme/old", "image_name": "old"},
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    old_id = resp.json()["id"]
    resp = client.post(
        "/v1/builds",
        json={"repo_url": "https://github.com/acme/new", "image_name": "new"},
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    new_id = resp.json()["id"]

    # 明確钉住 created_at，不依賴插入時間的時鐘精度
    now = datetime.now(timezone.utc)
    db_session.query(BuildJob).filter(BuildJob.id == old_id).update(
        {"created_at": now - timedelta(hours=1)}
    )
    db_session.query(BuildJob).filter(BuildJob.id == new_id).update(
        {"created_at": now}
    )
    db_session.commit()

    body = client.get("/v1/builds", headers=HDRS).json()
    assert [b["id"] for b in body] == [new_id, old_id]
