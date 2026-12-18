"""WORKPKG-PL1 測試：create 時 image 未 mirror 不要先 sync（PK1 根因修復）。

闸門逻辑（``routers/apps.py`` ``_sync_to_argo_allowed``）：image 已是集群准入形
（``image_mirror.is_ecr_digest_ref``：ECR host＋``@sha256`` digest）才送 ArgoCD；
Docker Hub 參照會被 Kyverno VAP（tenant-images）拒 → OutOfSync/Missing 窗口，
故不 sync——等 ``app_deploy_sync`` job：Pass A ``ensure_ecr_image`` mirror 到 ECR
並寫回 ``app.image``，Pass B 偵測漂移（Application 不存在）再 sync。

delete 不加闸門（清理必須觸發；kubectl backend 用 --ignore-not-found 冪等）；
mock restart（L514）不加闸門（in-memory backend 無准入，供測試／dev）。

全部離線：in-memory SQLite＋TestClient＋InMemoryArgoCDClient＋FakeRunner，
零集群呼叫、零網路請求。
"""
from __future__ import annotations

import json

import pytest

from app.jobs import app_deploy_sync
from app.models import App, AppStatus, AuditLog
from app.services import app_reconciler, image_mirror, image_registry
from app.services.app_reconciler import InMemoryArgoCDClient

ECR = "175827184138.dkr.ecr.us-west-2.amazonaws.com"
HDRS = {"X-Test-Sub": "test-sub-alice"}

# nginx:latest → docker.io/library/nginx → mirror 目標 library-nginx
MIRRORED_REF = f"{ECR}/docker-hub/library-nginx@sha256:{'e' * 64}"


class FakeRunner:
    """依序回傳預設 (rc, out, err) 的 runner；記錄所有呼叫（同 BO1）。"""

    def __init__(self, responses=None):
        self.responses = list(responses or [])
        self.calls: list[tuple[list[str], str | None]] = []

    def __call__(self, argv, stdin=None, **kwargs):
        self.calls.append((list(argv), stdin))
        if self.responses:
            return self.responses.pop(0)
        return 0, "", ""


@pytest.fixture()
def argo_client():
    client = InMemoryArgoCDClient()
    app_reconciler.set_argocd_client(client)
    yield client
    app_reconciler.set_argocd_client(None)


def _create(client, name="web", image="nginx:latest"):
    resp = client.post(
        "/v1/apps",
        json={"name": name, "image": image, "replicas": 1,
              "cpu_millicores": 250, "memory_mb": 256},
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_create_unmirrored_image_does_not_sync(client, tenant, db_session, argo_client):
    """PL1 核心：create 時 Docker Hub 參照 → 不送 Argo（等 job mirror）。"""
    app = _create(client, image="nginx:latest")
    assert app["status"] == "creating"
    # 未送：無 Application、無 apply 呼叫
    assert argo_client.applications == {}
    assert ("apply", "alice--web") not in argo_client.calls
    # image 保持原樣，等 ensure_ecr_image 寫回
    row = db_session.query(App).filter(App.id == app["id"]).one()
    assert row.image == "nginx:latest"


def test_create_ecr_digest_image_syncs_immediately(client, tenant, argo_client):
    """已是 ECR＋digest（如 build 產物）→ create 直接 sync，不必等。"""
    ref = f"{ECR}/docker-hub/nginx@sha256:{'a' * 64}"
    _create(client, image=ref)
    assert ("apply", "alice--web") in argo_client.calls
    assert argo_client.applications["alice--web"].image == ref


def test_update_unmirrored_image_does_not_sync(client, tenant, argo_client):
    """PATCH 不改 image；未 mirror 時 update 同樣不送（同窗口）。"""
    app = _create(client, image="nginx:latest")
    resp = client.patch(f"/v1/apps/{app['id']}", json={"replicas": 3}, headers=HDRS)
    assert resp.status_code == 200, resp.text
    assert argo_client.applications == {}
    assert ("apply", "alice--web") not in argo_client.calls


def test_delete_still_syncs_when_unmirrored(client, tenant, argo_client):
    """delete 不加闸門：清理必須觸發（InMemory／kubectl 均冪等）。"""
    app = _create(client, image="nginx:latest")
    resp = client.delete(f"/v1/apps/{app['id']}", headers=HDRS)
    assert resp.status_code == 204
    assert ("delete", "alice--web") in argo_client.calls


def test_deploy_sync_job_mirrors_then_syncs(
    client, tenant, db_session, argo_client, monkeypatch
):
    """PL1 閉環：create 不 sync → job Pass A mirror → Pass B sync → RUNNING。"""
    app_json = _create(client, image="nginx:latest")
    assert argo_client.applications == {}  # create 未送

    monkeypatch.setenv("APP_IMAGE_MIRROR_ENABLED", "true")
    monkeypatch.setattr(
        image_registry,
        "inspect_image",
        lambda ref, **kw: {
            "digest": f"sha256:{'c' * 64}",
            "exposed_ports": {"80/tcp": {}},
        },
    )
    monkeypatch.setattr(image_mirror, "_ensure_ecr_repository", lambda uri: None)
    runner = FakeRunner(
        responses=[
            (0, "buildkitd-test-pod\n", ""),  # buildkitd pod 查找
            (0, json.dumps({"containerimage.digest": f"sha256:{'e' * 64}"}), ""),  # buildctl meta
        ]
    )

    summary = app_deploy_sync.run_once(db_session, runner=runner)
    assert summary["checked"] == 1
    assert summary["mirrored"] == 1  # Pass A：mirror 到 ECR
    assert summary["applied"] == 1   # Pass B：Application 不存在 → create sync
    assert summary["running"] == 1   # Pass C：Healthy 後回寫 RUNNING

    row = db_session.query(App).filter(App.id == app_json["id"]).one()
    db_session.refresh(row)
    assert row.image == MIRRORED_REF  # digest 參照已寫回
    assert row.status == AppStatus.RUNNING
    # ArgoCD 收到的是 mirror 後的 image（不是 Docker Hub 參照）
    assert argo_client.applications["alice--web"].image == MIRRORED_REF
    assert ("apply", "alice--web") in argo_client.calls
    actions = {
        a.action
        for a in db_session.query(AuditLog).filter(AuditLog.target == row.id).all()
    }
    assert "app.image_mirrored" in actions

    # 第二輪：無漂移 → 不再 apply（無 sync 風暴）
    summary2 = app_deploy_sync.run_once(db_session, runner=FakeRunner())
    assert summary2["applied"] == 0
    assert summary2["mirrored"] == 0