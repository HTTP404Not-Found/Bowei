"""WORKPKG-BO1 測試：helm 參數完整映射＋chart_path fail-loud＋error conditions＋
image ECR 鏡像服務＋app 部署狀態同步排程器。

全部離線（FakeRunner／monkeypatch／in-memory SQLite＋InMemoryArgoCDClient），
零集群呼叫、零網路請求、零憑據讀取。
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from app.jobs import app_deploy_sync
from app.models import App, AppStatus, AuditLog
from app.services import app_reconciler, image_mirror, image_registry
from app.services.argocd_kubectl import (
    APP_SPEC_ANNOTATION,
    KubectlArgoCDClient,
    KubectlError,
    MANAGED_LABEL,
    MANAGED_LABEL_VALUE,
    _split_image_ref,
)
from app.services.app_reconciler import AppSpec, InMemoryArgoCDClient

ECR = "175827184138.dkr.ecr.us-west-2.amazonaws.com"
ECR_REF = f"{ECR}/docker-hub/nginx@sha256:{'a' * 64}"


class FakeRunner:
    """依序回傳预设 (rc, out, err) 的 runner；記錄所有呼叫。"""

    def __init__(self, responses=None):
        self.responses = list(responses or [])
        self.calls: list[tuple[list[str], str | None]] = []

    def __call__(self, argv, stdin=None, **kwargs):
        self.calls.append((list(argv), stdin))
        if self.responses:
            return self.responses.pop(0)
        return 0, "", ""


def _make_app(db, tenant, name="web", image=ECR_REF, status=AppStatus.CREATING,
              subdomain="web-alice.apps.hwyuan.uk", deleted_at=None):
    app = App(
        tenant_id=tenant.id, name=name, image=image, status=status,
        replicas=1, cpu_millicores=500, memory_mb=512,
        subdomain=subdomain, run_options={}, deleted_at=deleted_at,
    )
    db.add(app)
    db.commit()
    return app


# ---------------------------------------------------------------------------
# 1) _split_image_ref／helm 參數映射
# ---------------------------------------------------------------------------


def test_split_image_ref():
    assert _split_image_ref("nginx:1.27") == ("nginx", "", "1.27")
    assert _split_image_ref("nginx") == ("nginx", "", "")
    dig = f"sha256:{'e' * 64}"
    assert _split_image_ref(f"{ECR}/docker-hub/nginx@{dig}") == (
        f"{ECR}/docker-hub/nginx", dig, ""
    )
    # host:port 不是 tag
    assert _split_image_ref("localhost:5000/app") == ("localhost:5000/app", "", "")


def _params_of(manifest: dict) -> dict[str, str]:
    return {
        p["name"]: p["value"]
        for p in manifest["spec"]["source"]["helm"]["parameters"]
    }


def test_helm_parameters_full_mapping():
    client = KubectlArgoCDClient(
        runner=FakeRunner(), repo_url="https://charts.example/r",
        chart_path="charts/generic-app",
    )
    spec = AppSpec(
        name="alice--web", image="nginx:1.27", replicas=1,
        values={
            "os": "linux", "mode": "service", "run_options": {"ports": []},
            "cpu_millicores": 500, "memory_mb": 512, "namespace": "t-alice",
            "app_id": "abc123", "subdomain": "web-alice.apps.hwyuan.uk",
        },
    )
    m = client.build_manifest(spec)
    assert m["spec"]["source"]["path"] == "charts/generic-app"
    params = _params_of(m)
    # image 拆分：tag 引用 → repository＋tag，無 digest
    assert params["image.repository"] == "nginx"
    assert params["image.tag"] == "1.27"
    assert "image.digest" not in params
    assert params["mode"] == "service"
    assert params["os"] == "linux"
    # BO1 根因①：hostname 一定要進參數（否則 IngressRoute 不渲染 → URL 404）
    assert params["hostname"] == "web-alice.apps.hwyuan.uk"
    assert params["replicas"] == "1"
    # BO1 根因②：0.5 vCPU／512MiB 要落地（chart 預設 250m／256Mi）
    assert params["resources.requests.cpu"] == "500m"
    assert params["resources.limits.cpu"] == "1000m"
    assert params["resources.requests.memory"] == "512Mi"
    assert params["resources.limits.memory"] == "1024Mi"
    # BO1 根因③：ports 空 → service 模式預設 80（否則 Service 不渲染）
    assert params["ports[0].containerPort"] == "80"
    assert params["ports[0].expose"] == "http"
    # BD1 曾手動補的三件套：entrypoint／TLS／imagePullSecrets
    assert params["ingressRoute.entryPoints[0]"] == "websecure"
    # WORKPKG-BY1：預設值為集群實態（不再是脱敏佔位符「***」）
    assert params["ingressRoute.tls.secretName"] == "apps-hwyuan-uk-tls"
    assert params["imagePullSecrets[0].name"] == "ecr-pull"


def test_helm_parameters_ecr_digest_ref():
    client = KubectlArgoCDClient(
        runner=FakeRunner(), repo_url="https://charts.example/r",
        chart_path="charts/generic-app",
    )
    dig = f"sha256:{'b' * 64}"
    spec = AppSpec(name="alice--web", image=f"{ECR}/docker-hub/nginx@{dig}")
    params = _params_of(client.build_manifest(spec))
    assert params["image.repository"] == f"{ECR}/docker-hub/nginx"
    assert params["image.digest"] == dig
    assert "image.tag" not in params  # digest 引用不得再附 tag


def test_helm_parameters_explicit_ports_and_env_overrides(monkeypatch):
    monkeypatch.setenv("ARGOCD_ENTRY_POINT", "web")
    monkeypatch.setenv("ARGOCD_TLS_SECRET", "")  # 显式空值＝停用
    client = KubectlArgoCDClient(
        runner=FakeRunner(), repo_url="https://charts.example/r",
        chart_path="charts/generic-app",
    )
    spec = AppSpec(
        name="alice--n8n", image="n8nio/n8n:latest",
        values={
            "mode": "service",
            "run_options": {"ports": [{"name": "n8n", "containerPort": 5678}]},
            "subdomain": "n8n-alice.apps.hwyuan.uk",
        },
    )
    params = _params_of(client.build_manifest(spec))
    assert params["ports[0].containerPort"] == "5678"
    assert params["ports[0].name"] == "n8n"
    assert params["ingressRoute.entryPoints[0]"] == "web"
    assert "ingressRoute.tls.secretName" not in params  # 空值＝停用
    assert params["image.tag"] == "latest"


def test_build_manifest_requires_chart_path():
    # BO1 根因④：chart_path 缺席 → ArgoCD InvalidSpecError（n8n 卡死即此）
    client = KubectlArgoCDClient(runner=FakeRunner(), repo_url="https://charts.example/r")
    with pytest.raises(KubectlError, match="chart_path"):
        client.build_manifest(AppSpec(name="alice--web", image="nginx"))


def test_build_manifest_has_resource_finalizer():
    # BO1 根因③：删 App 必须级联 prune Deployment/Service/IngressRoute/HPA。
    # ArgoCD resource finalizer 是通用机制（不 tied 任何映像）：删 Application
    # 时由 ArgoCD 删除其渲染出的全部资源，避免孤儿＋同名重建冲突。
    client = KubectlArgoCDClient(
        runner=FakeRunner(), repo_url="https://charts.example/r", chart_path="charts/app"
    )
    m = client.build_manifest(AppSpec(name="alice--web", image="nginx"))
    assert "resources-finalizer.argocd.argoproj.io" in m["metadata"]["finalizers"]


# ---------------------------------------------------------------------------
# 2) list_applications error conditions 萃取
# ---------------------------------------------------------------------------


def test_list_applications_extracts_error_condition():
    items = {
        "items": [
            {
                "metadata": {
                    "name": "alice--n8n",
                    "labels": {MANAGED_LABEL: MANAGED_LABEL_VALUE},
                    "annotations": {
                        APP_SPEC_ANNOTATION: json.dumps(
                            {"image": "docker.io/library/n8n:latest", "replicas": 1, "values": {}}
                        )
                    },
                },
                "status": {
                    "sync": {"status": "OutOfSync"},
                    "health": {"status": "Unknown"},
                    "conditions": [
                        {
                            "type": "InvalidSpecError",
                            "message": "spec.source.repoURL and either "
                                       "spec.source.path or spec.source.chart are required",
                        }
                    ],
                },
            },
        ]
    }
    client = KubectlArgoCDClient(
        runner=FakeRunner(responses=[(0, json.dumps(items), "")]),
        repo_url="https://charts.example/r",
    )
    apps = client.list_applications()
    assert len(apps) == 1
    assert "InvalidSpecError" in apps[0].error
    assert apps[0].health_status == "Unknown"


def test_list_applications_no_error_when_healthy():
    items = {
        "items": [
            {
                "metadata": {
                    "name": "alice--web",
                    "labels": {MANAGED_LABEL: MANAGED_LABEL_VALUE},
                    "annotations": {APP_SPEC_ANNOTATION: json.dumps({"image": "nginx", "replicas": 1, "values": {}})},
                },
                "status": {"sync": {"status": "Synced"}, "health": {"status": "Healthy"}},
            },
        ]
    }
    client = KubectlArgoCDClient(
        runner=FakeRunner(responses=[(0, json.dumps(items), "")]),
        repo_url="https://charts.example/r",
    )
    assert client.list_applications()[0].error == ""


# ---------------------------------------------------------------------------
# 3) image_mirror：驗證／鏡像／ports 回填
# ---------------------------------------------------------------------------


def test_is_ecr_digest_ref():
    assert image_mirror.is_ecr_digest_ref(ECR_REF) is True
    assert image_mirror.is_ecr_digest_ref("docker.io/library/nginx:latest") is False
    assert image_mirror.is_ecr_digest_ref(f"{ECR}/docker-hub/nginx:latest") is False


def test_ensure_ecr_image_noop_for_compliant_ref(db_session, tenant):
    app = _make_app(db_session, tenant, image=ECR_REF)
    assert image_mirror.ensure_ecr_image(db_session, app, runner=FakeRunner()) is False
    assert app.image == ECR_REF


def test_ensure_ecr_image_unresolvable_marks_error(db_session, tenant, monkeypatch):
    def _boom(ref, **kwargs):
        raise RuntimeError("404 PAGE NOT FOUND")

    monkeypatch.setattr(image_registry, "inspect_image", _boom)
    app = _make_app(db_session, tenant, name="n8n", image="docker.io/library/n8n:latest")
    with pytest.raises(image_mirror.ImageUnavailableError, match="無法解析"):
        image_mirror.ensure_ecr_image(db_session, app, runner=FakeRunner())


def test_ensure_ecr_image_mirror_disabled_fails_loud(db_session, tenant, monkeypatch):
    monkeypatch.delenv("APP_IMAGE_MIRROR_ENABLED", raising=False)
    monkeypatch.setattr(
        image_registry,
        "inspect_image",
        lambda ref, **kw: {"digest": f"sha256:{'c' * 64}", "exposed_ports": {}},
    )
    app = _make_app(db_session, tenant, image="docker.io/library/nginx:latest")
    with pytest.raises(image_mirror.ImageUnavailableError, match="自動鏡像"):
        image_mirror.ensure_ecr_image(db_session, app, runner=FakeRunner())


def test_ensure_ecr_image_mirrors_and_backfills_ports(db_session, tenant, monkeypatch):
    monkeypatch.setenv("APP_IMAGE_MIRROR_ENABLED", "true")
    monkeypatch.setattr(
        image_registry,
        "inspect_image",
        lambda ref, **kw: {
            "digest": f"sha256:{'c' * 64}",
            "exposed_ports": {"5678/tcp": {}},
        },
    )
    monkeypatch.setattr(image_mirror, "_ensure_ecr_repository", lambda uri: None)
    runner = FakeRunner(
        responses=[
            (0, "buildkitd-test-pod\n", ""),  # pod 查找
            (0, json.dumps({"containerimage.digest": f"sha256:{'d' * 64}"}), ""),  # buildctl meta
        ]
    )
    app = _make_app(db_session, tenant, name="n8n", image="docker.io/library/n8n:latest")
    changed = image_mirror.ensure_ecr_image(db_session, app, runner=runner)
    assert changed is True
    assert app.image == f"{ECR}/docker-hub/library-n8n@sha256:{'d' * 64}"
    assert app.run_options["ports"] == [5678]  # EXPOSE 回填
    # 来源釘選 digest（鏡像內容＝已驗證內容）
    exec_argv = runner.calls[-1][0]
    assert "exec" in exec_argv and "buildkitd-test-pod" in exec_argv
    actions = {
        a.action
        for a in db_session.query(AuditLog).filter(AuditLog.target == app.id).all()
    }
    assert {"app.image_mirrored", "app.ports_derived"} <= actions


# ---------------------------------------------------------------------------
# 4) app_deploy_sync job：apply＋狀態回寫
# ---------------------------------------------------------------------------


def test_run_once_applies_and_marks_running(db_session, tenant):
    app_reconciler.set_argocd_client(None)
    app_reconciler.set_argocd_client(InMemoryArgoCDClient())
    try:
        app = _make_app(db_session, tenant)
        summary = app_deploy_sync.run_once(db_session)
        assert summary["checked"] == 1
        assert summary["applied"] == 1  # Application 不存在 → create
        assert summary["mirrored"] == 0  # 已是 ECR digest → no-op
        assert summary["running"] == 1  # apply 後同輪回寫（re-list）
        db_session.refresh(app)
        assert app.status == AppStatus.RUNNING
    finally:
        app_reconciler.set_argocd_client(None)


def test_run_once_marks_error_on_unresolvable_image(db_session, tenant, monkeypatch):
    app_reconciler.set_argocd_client(None)
    app_reconciler.set_argocd_client(InMemoryArgoCDClient())
    try:
        def _boom(ref, **kwargs):
            raise RuntimeError("404 PAGE NOT FOUND")

        monkeypatch.setattr(image_registry, "inspect_image", _boom)
        app = _make_app(db_session, tenant, name="n8n", image="docker.io/library/n8n:latest")
        summary = app_deploy_sync.run_once(db_session)
        assert summary["errored"] == 1
        assert summary["applied"] == 0  # image 坏 → 不進 apply
        db_session.refresh(app)
        assert app.status == AppStatus.ERROR
        actions = [
            a.action
            for a in db_session.query(AuditLog).filter(AuditLog.target == app.id).all()
        ]
        assert "app.image_unavailable" in actions
    finally:
        app_reconciler.set_argocd_client(None)


def test_run_once_marks_error_from_bad_condition(db_session, tenant):
    """Application 帶 error condition（如 InvalidSpecError）且無漂移 → ERROR。

    status 預置 RUNNING（非 stuck）避免觸發 apply 自愈路徑，專測回寫邏輯。
    """
    app_reconciler.set_argocd_client(None)
    mem = InMemoryArgoCDClient()
    app_reconciler.set_argocd_client(mem)
    try:
        app = _make_app(db_session, tenant, status=AppStatus.RUNNING)
        spec = app_reconciler.spec_for(db_session, app)
        # ActualApplication 為 frozen dataclass：直接組好（values 對齊＝無漂移）
        mem.applications[spec.name] = app_reconciler.ActualApplication(
            name=spec.name, image=spec.image, replicas=int(spec.replicas),
            values=dict(spec.values), sync_status="OutOfSync",
            health_status="Unknown",
            error="InvalidSpecError: spec.source.path required",
        )
        summary = app_deploy_sync.run_once(db_session)
        assert summary["errored"] == 1
        assert summary["applied"] == 0  # 無漂移＋非 stuck → 不重打
        db_session.refresh(app)
        assert app.status == AppStatus.ERROR
        actions = [
            a.action
            for a in db_session.query(AuditLog).filter(AuditLog.target == app.id).all()
        ]
        assert "app.status_error" in actions
    finally:
        app_reconciler.set_argocd_client(None)


def test_run_once_skips_deleted_and_deleting(db_session, tenant):
    app_reconciler.set_argocd_client(None)
    app_reconciler.set_argocd_client(InMemoryArgoCDClient())
    try:
        _make_app(db_session, tenant, name="old", deleted_at=datetime.now(timezone.utc))
        _make_app(db_session, tenant, name="gone", status=AppStatus.DELETING)
        summary = app_deploy_sync.run_once(db_session)
        assert summary["checked"] == 1  # deleted 不入 query；DELETING 计入但跳過
        assert summary["applied"] == 0
        assert summary["running"] == 0
    finally:
        app_reconciler.set_argocd_client(None)
