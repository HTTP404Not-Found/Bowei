"""WORKPKG-BZ7：stacks 真部署（非同步 202＋背景 worker＋狀態機）。

覆蓋：
- ``POST /v1/stacks`` → 202＋``deployment_id``＋``Stack(status=pending)``＋
  ``StackDeployment(status=pending)``（conftest 把 enqueue no-op 化；此處
  monkeypatch 記錄呼叫）。
- ``compose`` 輸入 → ``convert_compose_advanced`` 轉換（container_ports／
  persistent volumes）；受阻欄位（build:）→ 400；空輸入 → 400。
- ``deploy_stack`` worker：映像 ECR 鏡像（``ensure_ecr_image_for``）→ AppSpec
  （命名 ``<tenant>--<stack>-<svc>``，values 同商店）→ apply → health 輪詢 →
  ``running``／``succeeded``；任一失敗 → ``error``／``failed``＋audit。
- ``:deploy`` 重部署 202；``GET /{id}/deployments`` 任務歷史；DELETE 取消
  非終態任務＋best-effort 移除叢集端 Application。
- ``run_deployment`` 端對端（注入測試 Session）。
"""
from __future__ import annotations

from app.models import AuditLog, Stack, StackDeployment
from app.services import image_mirror, stack_deploy
from app.services.app_reconciler import (
    ActualApplication,
    InMemoryArgoCDClient,
    set_argocd_client,
)

HDRS = {"X-Test-Sub": "test-sub-alice"}

ECR_DIGEST = f"{image_mirror.ecr_host()}/docker-hub/library-nginx@sha256:{'a' * 64}"
ECR_DIGEST2 = f"{image_mirror.ecr_host()}/docker-hub/library-redis@sha256:{'b' * 64}"


def _services_payload():
    return {
        "name": "blog",
        "services": [
            {"name": "web", "image": ECR_DIGEST, "replicas": 2,
             "cpu_millicores": 500, "memory_mb": 256, "container_ports": [80]},
            {"name": "db", "image": ECR_DIGEST2, "container_ports": [5432]},
        ],
        "volumes": [],
    }


def _make_stack(db_session, tenant, *, name="blog", definition=None):
    stack = Stack(
        tenant_id=tenant.id,
        name=name,
        definition=definition
        if definition is not None
        else {"services": _services_payload()["services"], "volumes": []},
        status="pending",
    )
    db_session.add(stack)
    db_session.commit()
    db_session.refresh(stack)
    deployment = StackDeployment(
        tenant_id=tenant.id, stack_id=stack.id, status="pending"
    )
    db_session.add(deployment)
    db_session.commit()
    db_session.refresh(deployment)
    return stack, deployment


# ---------- API：202 非同步契約 ----------
def test_create_returns_202_pending_with_deployment_id(client, tenant, db_session, monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(stack_deploy, "enqueue_deployment", lambda did: calls.append(did))
    resp = client.post("/v1/stacks", json=_services_payload(), headers=HDRS)
    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["status"] == "pending"
    assert body["deployment_id"]
    dep = (
        db_session.query(StackDeployment)
        .filter(StackDeployment.id == body["deployment_id"])
        .one()
    )
    assert dep.status == "pending"
    assert dep.stack_id == body["id"]
    assert calls == [body["deployment_id"]]
    logs = db_session.query(AuditLog).filter(AuditLog.action == "stack.create").all()
    assert len(logs) == 1
    assert logs[0].detail["source"] == "services"
    assert logs[0].detail["deployment_id"] == body["deployment_id"]


def test_create_with_compose_body(client, tenant, db_session):
    compose = {
        "services": {
            "web": {"image": "nginx:1.27", "ports": ["80:80"]},
            "db": {"image": "postgres:16"},
        },
        "volumes": {"pgdata": None},
    }
    resp = client.post(
        "/v1/stacks", json={"name": "compose-stack", "compose": compose}, headers=HDRS
    )
    assert resp.status_code == 202, resp.text
    stack = db_session.query(Stack).filter(Stack.id == resp.json()["id"]).one()
    services = {s["name"]: s for s in stack.definition["services"]}
    assert services["web"]["container_ports"] == [80]
    assert any(
        v["name"] == "pgdata" and v["persistent"] for v in stack.definition["volumes"]
    )


def test_create_requires_services_or_compose(client, tenant):
    resp = client.post("/v1/stacks", json={"name": "empty"}, headers=HDRS)
    assert resp.status_code == 400


def test_create_rejects_blocked_compose(client, tenant):
    resp = client.post(
        "/v1/stacks",
        json={"name": "x", "compose": {"services": {"web": {"build": "."}}}},
        headers=HDRS,
    )
    assert resp.status_code == 400
    assert "build" in resp.json()["detail"]


# ---------- worker：deploy_stack ----------
def test_deploy_stack_success(db_session, tenant):
    stack, dep = _make_stack(db_session, tenant)
    client = InMemoryArgoCDClient()
    stack_deploy.deploy_stack(db_session, stack, dep, client=client)
    assert stack.status == "running"
    assert dep.status == "succeeded"
    assert dep.error == ""
    assert dep.finished_at is not None
    assert sorted(client.applications) == [
        f"{tenant.username}--blog-db",
        f"{tenant.username}--blog-web",
    ]
    web = client.applications[f"{tenant.username}--blog-web"]
    assert web.image == ECR_DIGEST
    assert web.replicas == 2
    assert web.values["mode"] == "service"
    assert web.values["os"] == "linux"
    assert web.values["run_options"]["ports"] == [80]
    assert web.values["namespace"] == tenant.namespace
    logs = {l.action for l in db_session.query(AuditLog).all()}
    assert {"stack.deploy_started", "stack.deploy_succeeded"} <= logs
    # 每服務結果摘要寫進 deployment
    assert {r["name"] for r in dep.services} == {"web", "db"}


def test_deploy_stack_mirrors_external_image(db_session, tenant, monkeypatch):
    monkeypatch.setenv("APP_IMAGE_MIRROR_ENABLED", "1")
    ecr = image_mirror.ecr_host()
    monkeypatch.setattr(
        image_mirror.image_registry,
        "inspect_image",
        lambda image, timeout_s=20: {
            "digest": "sha256:" + "c" * 64,
            "exposed_ports": {"80/tcp": {}},
        },
    )
    monkeypatch.setattr(image_mirror, "_ensure_ecr_repository", lambda uri: None)
    monkeypatch.setattr(
        image_mirror,
        "_mirror_via_buildkit",
        lambda pinned, target, runner=None, timeout_s=600: f"sha256:{'d' * 64}",
    )
    definition = {
        "services": [{"name": "web", "image": "nginx:1.27", "container_ports": []}],
        "volumes": [],
    }
    stack, dep = _make_stack(db_session, tenant, definition=definition)
    stack_deploy.deploy_stack(db_session, stack, dep, client=InMemoryArgoCDClient())
    assert stack.status == "running"
    expected = f"{ecr}/docker-hub/library-nginx@sha256:{'d' * 64}"
    assert stack.definition["services"][0]["image"] == expected  # 鏡像引用寫回 definition
    logs = db_session.query(AuditLog).filter(AuditLog.action == "stack.image_mirrored").all()
    assert len(logs) == 1
    assert logs[0].detail["to"] == expected


def test_deploy_stack_apply_failure_marks_error(db_session, tenant):
    class FailingClient:
        def apply(self, spec):
            raise RuntimeError("boom")

        def list_applications(self):
            return []

        def delete(self, name):
            pass

    stack, dep = _make_stack(db_session, tenant)
    stack_deploy.deploy_stack(db_session, stack, dep, client=FailingClient())
    assert stack.status == "error"
    assert dep.status == "failed"
    assert "boom" in dep.error
    logs = db_session.query(AuditLog).filter(AuditLog.action == "stack.deploy_failed").all()
    assert len(logs) == 1


def test_deploy_stack_health_timeout(db_session, tenant):
    class ProgressingClient:
        def __init__(self):
            self.applications = {}

        def apply(self, spec):
            self.applications[spec.name] = ActualApplication(
                name=spec.name, image=spec.image, health_status="Progressing"
            )

        def list_applications(self):
            return list(self.applications.values())

        def delete(self, name):
            pass

    stack, dep = _make_stack(db_session, tenant)
    stack_deploy.deploy_stack(
        db_session, stack, dep, client=ProgressingClient(),
        ready_timeout_s=0.2, poll_interval_s=0.05,
    )
    assert stack.status == "error"
    assert dep.status == "failed"
    assert "逾時" in dep.error


def test_deploy_stack_degraded_fails_fast(db_session, tenant):
    class DegradedClient:
        def __init__(self):
            self.applications = {}

        def apply(self, spec):
            self.applications[spec.name] = ActualApplication(
                name=spec.name, image=spec.image, health_status="Degraded",
                error="InvalidSpecError: bad values",
            )

        def list_applications(self):
            return list(self.applications.values())

        def delete(self, name):
            pass

    stack, dep = _make_stack(db_session, tenant)
    stack_deploy.deploy_stack(db_session, stack, dep, client=DegradedClient())
    assert stack.status == "error"
    assert "InvalidSpecError" in dep.error


# ---------- API：:deploy／deployments／delete ----------
def test_deploy_endpoint_202_and_history(client, tenant, db_session, monkeypatch):
    resp = client.post("/v1/stacks", json=_services_payload(), headers=HDRS)
    stack_id = resp.json()["id"]
    calls: list[str] = []
    monkeypatch.setattr(stack_deploy, "enqueue_deployment", lambda did: calls.append(did))
    resp2 = client.post(f"/v1/stacks/{stack_id}:deploy", headers=HDRS)
    assert resp2.status_code == 202, resp2.text
    assert resp2.json()["status"] == "pending"
    assert calls and calls[-1] == resp2.json()["deployment_id"]
    history = client.get(f"/v1/stacks/{stack_id}/deployments", headers=HDRS)
    assert history.status_code == 200
    assert len(history.json()) == 2  # 建立一枚＋:deploy 一枚


def test_delete_cancels_deployments_and_removes_apps(client, tenant, db_session):
    resp = client.post("/v1/stacks", json=_services_payload(), headers=HDRS)
    stack_id = resp.json()["id"]
    recorder = InMemoryArgoCDClient()
    set_argocd_client(recorder)
    try:
        resp2 = client.delete(f"/v1/stacks/{stack_id}", headers=HDRS)
        assert resp2.status_code == 200, resp2.text
    finally:
        set_argocd_client(None)
    names = [n for op, n in recorder.calls if op == "delete"]
    assert f"{tenant.username}--blog-web" in names
    assert f"{tenant.username}--blog-db" in names
    deps = (
        db_session.query(StackDeployment)
        .filter(StackDeployment.stack_id == stack_id)
        .all()
    )
    assert deps and all(d.status == "failed" for d in deps)


# ---------- worker 端對端 ----------
def test_run_deployment_end_to_end(client, tenant, db_session, monkeypatch):
    monkeypatch.setattr(stack_deploy, "_session_factory", lambda: db_session)
    set_argocd_client(InMemoryArgoCDClient())
    try:
        resp = client.post("/v1/stacks", json=_services_payload(), headers=HDRS)
        assert resp.status_code == 202, resp.text
        stack_deploy.run_deployment(resp.json()["deployment_id"])
        got = client.get(f"/v1/stacks/{resp.json()['id']}", headers=HDRS)
        assert got.json()["status"] == "running"
    finally:
        set_argocd_client(None)


def test_deploy_stack_rejects_unresolved_env_ref(db_session, tenant):
    """env 殘留 ``${DB_PASSWORD}`` → 部署前 fail-loud，不 apply（否則 ArgoCD 展成空字串）。"""

    class NoApplyClient:
        def apply(self, spec):
            raise AssertionError("不應 apply")

        def list_applications(self):
            return []

        def delete(self, name):
            pass

    definition = {
        "services": [
            {
                "name": "db",
                "image": "mariadb:11",
                "env": {"MARIADB_ROOT_PASSWORD": "${DB_PASSWORD}"},
            }
        ],
        "volumes": [],
    }
    stack, dep = _make_stack(db_session, tenant, definition=definition)
    stack_deploy.deploy_stack(db_session, stack, dep, client=NoApplyClient())
    assert stack.status == "error"
    assert dep.status == "failed"
    assert "${DB_PASSWORD}" in dep.error
