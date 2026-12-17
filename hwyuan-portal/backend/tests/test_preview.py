"""Resource change preview tests (task 1.53)."""
from __future__ import annotations

from app.models import App

HDRS = {"X-Test-Sub": "test-sub-alice"}


def _create_app(client, name="web", replicas=1, cpu=250, mem=256):
    resp = client.post(
        "/v1/apps",
        json={
            "name": name,
            "image": "nginx:latest",
            "replicas": replicas,
            "cpu_millicores": cpu,
            "memory_mb": mem,
        },
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_preview_no_change_zero_delta(client, tenant):
    app = _create_app(client)
    resp = client.patch(f"/v1/apps/{app['id']}:preview", json={}, headers=HDRS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["quota_ok"] is True
    assert body["cost"]["delta_cents"] == 0
    assert body["cost"]["current_cents"] == body["cost"]["proposed_cents"]
    assert body["hpa_enabled"] is False


def test_preview_scale_up_positive_delta(client, tenant):
    app = _create_app(client)
    resp = client.post(
        f"/v1/apps/{app['id']}:preview",
        json={"replicas": 2},
        headers=HDRS,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["quota_ok"] is True
    assert body["cost"]["delta_cents"] > 0
    # Rounding happens per candidate; check the delta equals proposed-current.
    assert body["cost"]["proposed_cents"] > body["cost"]["current_cents"]
    assert body["cost"]["delta_cents"] == (
        body["cost"]["proposed_cents"] - body["cost"]["current_cents"]
    )


def test_preview_does_not_modify_app(client, tenant):
    app = _create_app(client)
    client.patch(
        f"/v1/apps/{app['id']}:preview", json={"replicas": 3}, headers=HDRS
    )
    after = client.get(f"/v1/apps/{app['id']}", headers=HDRS).json()
    assert after["replicas"] == 1  # preview must not persist anything


def test_preview_over_quota_rejected(client, tenant):
    app = _create_app(client)
    # Tenant default quota_cpu is 2000 millicores.
    resp = client.patch(
        f"/v1/apps/{app['id']}:preview",
        json={"cpu_millicores": 16000},
        headers=HDRS,
    )
    assert resp.status_code == 403
    assert "配額" in resp.json()["detail"]


def test_preview_hpa_blocks_manual_replicas(client, tenant, db_session):
    app = _create_app(client)
    # Enable HPA directly on the record (RunOptions schema has no autoscaling
    # field yet; the reconciler-owned run_options JSON does).
    row = db_session.get(App, app["id"])
    row.run_options = {
        "ports": [], "env": {}, "volumes": [], "command": None,
        "autoscaling": {"enabled": True},
    }
    db_session.commit()

    resp = client.patch(
        f"/v1/apps/{app['id']}:preview", json={"replicas": 5}, headers=HDRS
    )
    assert resp.status_code == 400
    assert "HPA" in resp.json()["detail"]

    # CPU change without touching replicas is still allowed.
    resp2 = client.patch(
        f"/v1/apps/{app['id']}:preview", json={"cpu_millicores": 300}, headers=HDRS
    )
    assert resp2.status_code == 200, resp2.text
    assert resp2.json()["hpa_enabled"] is True


def test_preview_missing_app_404(client, tenant):
    resp = client.patch("/v1/apps/nope:preview", json={}, headers=HDRS)
    assert resp.status_code == 404