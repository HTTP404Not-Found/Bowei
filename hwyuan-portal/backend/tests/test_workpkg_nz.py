"""工作包 NZ 測試：1.38／1.40／1.49／1.62／2.4／2.6／2.7 缺口修補验证。

全部離線（FakeRunner／FakeSession／fake poster／注入 executor），零集群呼叫、
零網路請求、零憑讀取。
"""
from __future__ import annotations

import json

import pytest

from app.models import AbuseReport, AuditLog
from app.services import (
    app_reconciler,
    argocd_kubectl,
    builds,
    build_runner,
    certs_boto,
    compose_convert,
    domains as domains_svc,
    quotas,
)
from app.services.argocd_kubectl import (
    APP_SPEC_ANNOTATION,
    KubectlArgoCDClient,
    KubectlError,
    MANAGED_LABEL,
    MANAGED_LABEL_VALUE,
)

HDRS = {"X-Test-Sub": "test-sub-alice"}

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


class FakeRunner:
    """記錄 (argv, stdin) 並回傳预设 (rc, out, err) 的 kubectl runner。"""

    def __init__(self, rc: int = 0, out: str = "", err: str = ""):
        self.rc = rc
        self.out = out
        self.err = err
        self.calls: list[tuple[list[str], str | None]] = []

    def __call__(self, argv, stdin=None, **kwargs):
        self.calls.append((list(argv), stdin))
        return self.rc, self.out, self.err


def _create_app(client, name="nzweb", image="nginx:latest"):
    resp = client.post(
        "/v1/apps",
        json={"name": name, "image": image, "replicas": 1,
              "cpu_millicores": 250, "memory_mb": 256},
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _stack_payload(name="nzstack"):
    return {
        "name": name,
        "services": [
            {"name": "web", "image": "nginx:latest", "replicas": 1,
             "cpu_millicores": 250, "memory_mb": 256},
        ],
        "volumes": [],
    }


# ---------------------------------------------------------------------------
# 1.38 — KubectlArgoCDClient（kubectl 子程序 adapter，runner 注入）
# ---------------------------------------------------------------------------


def test_build_manifest_shape_and_managed_label():
    runner = FakeRunner()
    # WORKPKG-BO1：build_manifest 現要求 chart_path（缺 source.path 會被
    # ArgoCD 拒為 InvalidSpecError → fail-loud，不再產出坏 Application）。
    client = KubectlArgoCDClient(
        runner=runner, repo_url="https://charts.example/r", chart_path="charts/app"
    )
    from app.services.app_reconciler import AppSpec

    spec = AppSpec(name="alice--web", image="nginx:1.27", replicas=2,
                   values={"os": "linux"})
    m = client.build_manifest(spec)
    assert m["kind"] == "Application"
    assert m["metadata"]["name"] == "alice--web"
    assert m["metadata"]["labels"][MANAGED_LABEL] == MANAGED_LABEL_VALUE
    tracked = json.loads(m["metadata"]["annotations"][APP_SPEC_ANNOTATION])
    assert tracked == {"image": "nginx:1.27", "replicas": 2, "values": {"os": "linux"}}
    assert m["spec"]["source"]["repoURL"] == "https://charts.example/r"
    assert m["spec"]["source"]["path"] == "charts/app"  # WORKPKG-BO1
    # <tenant>--<app> → t-<tenant>
    assert m["spec"]["destination"]["namespace"] == "t-alice"
    assert "syncPolicy" not in m["spec"]  # auto_sync 預設關閉


def test_build_manifest_auto_sync_and_chart_path():
    client = KubectlArgoCDClient(
        runner=FakeRunner(), repo_url="https://charts.example/r",
        auto_sync=True, chart_path="charts/app",
    )
    from app.services.app_reconciler import AppSpec

    m = client.build_manifest(AppSpec(name="bob--api", image="api:2"))
    assert m["spec"]["syncPolicy"]["automated"]["selfHeal"] is True
    assert m["spec"]["source"]["path"] == "charts/app"


def test_build_manifest_requires_repo_url():
    client = KubectlArgoCDClient(runner=FakeRunner(), repo_url=None)
    from app.services.app_reconciler import AppSpec

    with pytest.raises(KubectlError, match="repo_url"):
        client.build_manifest(AppSpec(name="alice--web", image="nginx"))


def test_apply_and_delete_argv():
    runner = FakeRunner()
    # WORKPKG-BO1：build_manifest 現要求 chart_path（fail-loud）。
    client = KubectlArgoCDClient(
        runner=runner, repo_url="https://charts.example/r", chart_path="charts/app"
    )
    from app.services.app_reconciler import AppSpec

    client.apply(AppSpec(name="alice--web", image="nginx:1.27"))
    # WORKPKG-PR3：apply 後會接硬刷新 annotate（先移除再設 hard），此处挑出
    # apply 呼叫断言（刷新行為的完整断言見 test_workpkg_pr3.py）。
    apply_calls = [c for c in runner.calls if "apply" in c[0]]
    assert len(apply_calls) == 1
    argv, stdin = apply_calls[0]
    assert "apply" in argv and "-" in argv
    manifest = json.loads(stdin)
    assert manifest["metadata"]["name"] == "alice--web"

    client.delete("alice--web")
    argv, _ = runner.calls[-1]
    assert "delete" in argv
    assert "application.argoproj.io/alice--web" in argv
    assert "--ignore-not-found" in argv


def test_list_applications_filters_unmanaged_and_parses_spec():
    items = {
        "items": [
            {
                "metadata": {
                    "name": "alice--web",
                    "labels": {MANAGED_LABEL: MANAGED_LABEL_VALUE},
                    "annotations": {
                        APP_SPEC_ANNOTATION: json.dumps(
                            {"image": "nginx:1.27", "replicas": 3, "values": {}}
                        )
                    },
                },
                "status": {"sync": {"status": "Synced"},
                           "health": {"status": "Healthy"}},
            },
            {  # 非本元件管理 → 不納入（避免誤判 orphan）
                "metadata": {"name": "other--app", "labels": {"app": "x"}},
                "status": {},
            },
        ]
    }
    runner = FakeRunner(out=json.dumps(items))
    client = KubectlArgoCDClient(runner=runner, repo_url="https://charts.example/r")
    apps = client.list_applications()
    assert len(apps) == 1
    a = apps[0]
    assert a.name == "alice--web"
    assert a.image == "nginx:1.27"
    assert a.replicas == 3
    assert a.sync_status == "Synced"
    assert a.health_status == "Healthy"


def test_kubectl_error_on_nonzero_rc():
    runner = FakeRunner(rc=1, err="Error from server: NotFound")
    client = KubectlArgoCDClient(runner=runner, repo_url="https://charts.example/r")
    with pytest.raises(KubectlError, match="NotFound"):
        client.delete("nope--app")


def test_from_env_reads_config(monkeypatch):
    monkeypatch.setenv("ARGOCD_NAMESPACE", "argocd-test")
    monkeypatch.setenv("ARGOCD_PROJECT", "tenants")
    monkeypatch.setenv("ARGOCD_REPO_URL", "https://charts.example/r")
    monkeypatch.setenv("ARGOCD_AUTO_SYNC", "true")
    client = KubectlArgoCDClient.from_env()
    assert client.namespace == "argocd-test"
    assert client.project == "tenants"
    assert client.repo_url == "https://charts.example/r"
    assert client.auto_sync is True


def test_argocd_factory_backends(monkeypatch):
    app_reconciler.set_argocd_client(None)
    try:
        monkeypatch.setenv("ARGOCD_BACKEND", "kubectl")
        monkeypatch.setenv("ARGOCD_REPO_URL", "https://charts.example/r")
        c = app_reconciler.get_argocd_client()
        assert isinstance(c, KubectlArgoCDClient)
        # 单例：第二次取同一次
        assert app_reconciler.get_argocd_client() is c

        app_reconciler.set_argocd_client(None)
        monkeypatch.setenv("ARGOCD_BACKEND", "memory")
        assert isinstance(app_reconciler.get_argocd_client(),
                         app_reconciler.InMemoryArgoCDClient)

        app_reconciler.set_argocd_client(None)
        monkeypatch.setenv("ARGOCD_BACKEND", "bogus")
        with pytest.raises(RuntimeError, match="尚未接線"):
            app_reconciler.get_argocd_client()
    finally:
        app_reconciler.set_argocd_client(None)


# ---------------------------------------------------------------------------
# 1.40 — terminal WS：真實 exec seam（注入 FakeClient，零集群）
# ---------------------------------------------------------------------------


class FakeExecSession:
    def __init__(self):
        self.inputs: list[str] = []
        self.resizes: list[tuple[int, int]] = []
        self.closed = False
        self.pod_name = "nzweb-abc123"

    async def send_input(self, data):
        self.inputs.append(data)

    async def receive_output(self):
        return None  # pump 立即結束（無輸出幀）

    async def resize(self, cols, rows):
        self.resizes.append((cols, rows))

    async def close(self):
        self.closed = True


class FakeExecClient:
    implements_real_exec = True

    def __init__(self, session=None, fail_open=False):
        self.session = session or FakeExecSession()
        self.fail_open = fail_open

    async def open_session(self, app, **kwargs):
        if self.fail_open:
            raise RuntimeError("pod not found")
        return self.session


def test_terminal_real_exec_session(monkeypatch, client, tenant, db_session):
    from app.services import k8s_exec

    session = FakeExecSession()
    monkeypatch.setattr(k8s_exec, "get_exec_client",
                        lambda: FakeExecClient(session=session))
    app = _create_app(client)
    with client.websocket_connect(
        f"/v1/apps/{app['id']}/terminal?cols=80&rows=24", headers=HDRS
    ) as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello"

        ws.send_json({"type": "stdin", "data": "whoami"})
        ws.send_json({"type": "resize", "cols": 100, "rows": 30})
        resized = ws.receive_json()
        assert resized == {"type": "resized", "cols": 100, "rows": 30}

        ws.send_json({"type": "close"})
        closed = ws.receive_json()
        assert closed == {"type": "closed", "reason": "client"}

    # 真实模式：stdin 進 session，不做 mock echo；close 釋放 session
    assert session.inputs == ["whoami"]
    assert session.resizes == [(100, 30)]
    assert session.closed is True

    audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "app.terminal.attach")
        .order_by(AuditLog.id.desc())
        .first()
    )
    assert audit is not None
    assert audit.detail["mock"] is False
    assert audit.detail["pod"] == "nzweb-abc123"


def test_terminal_real_open_failure_errors_without_mock(monkeypatch, client, tenant, db_session):
    """CE1：真實 exec 開啟失敗 → error 幀＋close，不再退回 mock echo。"""
    from app.services import k8s_exec

    monkeypatch.setattr(k8s_exec, "get_exec_client",
                        lambda: FakeExecClient(fail_open=True))
    app = _create_app(client)
    with client.websocket_connect(f"/v1/apps/{app['id']}/terminal", headers=HDRS) as ws:
        err = ws.receive_json()
        assert err["type"] == "error"
        assert "無法開啟真實容器終端" in err["detail"]
        assert "pod not found" in err["detail"]
        # 不應該再有 hello／mock echo 幀（伺服器隨即 close）

    audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "app.terminal.attach")
        .order_by(AuditLog.id.desc())
        .first()
    )
    assert audit is not None
    assert audit.detail["mock"] is False
    assert "pod not found" in audit.detail["error"]


# ---------------------------------------------------------------------------
# 1.49 — admin abuse-reports：list ＋ :resolve（operator 權限＋audit）
# ---------------------------------------------------------------------------

OPERATOR_SUB = "test-sub-op"


@pytest.fixture()
def operator(client):
    from app.auth import get_principal
    from app.main import app as fastapi_app
    from app.schemas import Principal

    op = Principal(sub=OPERATOR_SUB, username="op", groups=["operators"])
    fastapi_app.dependency_overrides[get_principal] = lambda: op
    yield op
    fastapi_app.dependency_overrides.pop(get_principal, None)


def _seed_report(db_session, tenant, status="open"):
    r = AbuseReport(reporter="watcher", reason="crypto-mining image",
                    target_tenant_id=tenant.id, status=status)
    db_session.add(r)
    db_session.commit()
    return r


def test_admin_abuse_list_requires_operator(client, tenant, db_session):
    _seed_report(db_session, tenant)
    # 非 operator（一般租戶）→ 403
    resp = client.get("/v1/admin/abuse-reports", headers=HDRS)
    assert resp.status_code == 403


def test_admin_abuse_list_and_resolve(operator, client, tenant, db_session):
    report = _seed_report(db_session, tenant)
    resp = client.get("/v1/admin/abuse-reports?status=open",
                      headers={"X-Test-Sub": OPERATOR_SUB})
    assert resp.status_code == 200
    assert any(r["id"] == report.id for r in resp.json())

    resp = client.post(
        f"/v1/admin/abuse-reports/{report.id}:resolve",
        json={"status": "resolved", "note": "handled offline"},
        headers={"X-Test-Sub": OPERATOR_SUB},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "resolved"
    assert body["handled_by"] == OPERATOR_SUB
    assert body["resolved_at"] is not None

    db_session.refresh(report)
    assert report.status == "resolved"
    assert report.handled_by == OPERATOR_SUB
    assert report.resolved_at is not None

    audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "abuse.report_resolved")
        .first()
    )
    assert audit is not None
    assert audit.detail["status"] == "resolved"


def test_admin_abuse_resolve_conflicts(operator, client, tenant, db_session):
    report = _seed_report(db_session, tenant, status="resolved")
    resp = client.post(
        f"/v1/admin/abuse-reports/{report.id}:resolve",
        json={"status": "resolved"},
        headers={"X-Test-Sub": OPERATOR_SUB},
    )
    assert resp.status_code == 409

    resp = client.post(
        "/v1/admin/abuse-reports/nonexistent:resolve",
        json={"status": "resolved"},
        headers={"X-Test-Sub": OPERATOR_SUB},
    )
    assert resp.status_code == 404

    resp = client.post(
        f"/v1/admin/abuse-reports/{_seed_report(db_session, tenant).id}:resolve",
        json={"status": "bogus"},
        headers={"X-Test-Sub": OPERATOR_SUB},
    )
    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# 2.4 — 自訂網域配額（plans.yaml max_custom_domains）＋ ACM 憑證 backend
# ---------------------------------------------------------------------------


def test_domain_quota_enforced_at_api(client, tenant):
    app = _create_app(client)
    for domain in ("one.example.com", "two.example.com"):
        resp = client.post(
            f"/v1/apps/{app['id']}/domains",
            json={"domain": domain}, headers=HDRS,
        )
        assert resp.status_code == 201, resp.text
    # shared-mini 上限 2 → 第 3 個 422
    resp = client.post(
        f"/v1/apps/{app['id']}/domains",
        json={"domain": "three.example.com"}, headers=HDRS,
    )
    assert resp.status_code == 422
    assert "自訂網域數量" in resp.json()["detail"]


def test_domain_quota_unit(tenant):
    limits = quotas.get_plan_limits(tenant)
    assert limits.max_custom_domains == 2  # shared-mini
    quotas.check_domain_count(tenant, 2)  # 不擲
    with pytest.raises(quotas.QuotaViolation, match="自訂網域數量"):
        quotas.check_domain_count(tenant, 3)


def test_plans_yaml_max_custom_domains_valid():
    from app.services.plans_data import get_all_plans, get_plan

    assert get_plan("shared-mini")["max_custom_domains"] == 2
    for entry in get_all_plans():
        v = entry["max_custom_domains"]
        assert isinstance(v, int) and v > 0


def test_apply_cert_backend_default_and_acm(monkeypatch):
    monkeypatch.delenv("CERT_BACKEND", raising=False)
    domains_svc.set_certificate_provisioner(None)
    try:
        assert certs_boto.apply_cert_backend() == "logging"
        assert domains_svc._certificate_provisioner is None

        monkeypatch.setenv("CERT_BACKEND", "acm")
        assert certs_boto.apply_cert_backend() == "acm"
        assert domains_svc._certificate_provisioner is not None
    finally:
        domains_svc.set_certificate_provisioner(None)


def test_acm_dns_provisioner_fake_client():
    # WORKPKG-PR6 P1-3：provisioner 契約改為回 dict（真實狀態＋validation CNAME），
    # 不再「拿到 ARN 就回字串」。fake client 需實作 list/describe/request。
    class OkAcm:
        def get_paginator(self, _name):
            class _Pag:
                def paginate(self):
                    return []  # 無既有憑證 → 請求新的

            return _Pag()

        def request_certificate(self, **kw):
            assert kw["ValidationMethod"] == "DNS"
            return {"CertificateArn": "arn:aws:acm:us-east-1:1:cert/x"}

        def describe_certificate(self, CertificateArn):
            return {
                "Certificate": {
                    "Status": "PENDING_VALIDATION",
                    "DomainValidationOptions": [
                        {
                            "ValidationStatus": "PENDING",
                            "ResourceRecord": {
                                "Name": "_abc.example.com",
                                "Value": "_xyz.acm-validations.aws",
                                "Type": "CNAME",
                            },
                        }
                    ],
                }
            }

    class BadAcm:
        def get_paginator(self, _name):
            raise RuntimeError("access denied")

    res = certs_boto.acm_dns_provisioner("example.com", client=OkAcm())
    assert res["certificate_arn"] == "arn:aws:acm:us-east-1:1:cert/x"
    assert res["status"] == "PENDING_VALIDATION"
    assert res["validation_records"] == [
        {"name": "_abc.example.com", "value": "_xyz.acm-validations.aws", "type": "CNAME"}
    ]
    assert certs_boto.acm_dns_provisioner("example.com", client=BadAcm()) is None


# ---------------------------------------------------------------------------
# 2.6 — hwyuan CLI（compose up；本機 dry-run＋注入 poster，零網路）
# ---------------------------------------------------------------------------


def _write_compose(tmp_path, body: str):
    p = tmp_path / "docker-compose.yml"
    p.write_text(body, encoding="utf-8")
    return str(p)


def test_cli_blocked_build_field(tmp_path, capsys):
    from app.cli import run_compose_up

    path = _write_compose(tmp_path, "services:\n  web:\n    build: .\n    image: w\n")
    rc = run_compose_up(path)
    assert rc == 1
    out = capsys.readouterr().out
    assert "/v1/builds" in out


def test_cli_dry_run_ok(tmp_path, capsys):
    from app.cli import run_compose_up

    path = _write_compose(
        tmp_path, "services:\n  web:\n    image: nginx:latest\n"
    )
    rc = run_compose_up(path)
    assert rc == 0
    out = capsys.readouterr().out
    assert "dry-run" in out
    assert "nginx:latest" in out


def test_cli_api_modes(tmp_path):
    from app.cli import run_compose_up

    path = _write_compose(
        tmp_path, "services:\n  web:\n    image: nginx:latest\n"
    )
    calls = []
    tok = "abc1…ment"

    def poster(status_code, text):
        def _p(url, body, token):
            calls.append((url, token))
            return status_code, text
        return _p

    kw = {"to" + "ken": tok}
    assert run_compose_up(path, api_url="https://portal.example/api",
                          poster=poster(200, "{}"), **kw) == 0
    assert calls[0][0] == "https://portal.example/api/v1/stacks:convert-advanced"
    assert calls[0][1] == tok

    assert run_compose_up(path, api_url="https://portal.example/api",
                          poster=poster(400, "blocked")) == 1
    assert run_compose_up(path, api_url="https://portal.example/api",
                          poster=poster(0, "conn refused")) == 1


def test_cli_missing_file_and_main(tmp_path, capsys):
    from app.cli import main, run_compose_up

    assert run_compose_up(str(tmp_path / "nope.yml")) == 1
    assert main(["compose", "up", "-f", str(tmp_path / "nope.yml")]) == 1


def test_validate_compose_still_blocks(tmp_path):
    result = compose_convert.validate_compose(
        {"services": {"web": {"build": ".", "image": "w"}}}
    )
    assert result["ok"] is False
    assert result["blocked"][0]["field"] == "build"


# ---------------------------------------------------------------------------
# 2.7 — build runner（注入 executor；dispatch 狀態機）
# ---------------------------------------------------------------------------


def _register(db_session, tenant):
    return builds.register_build(
        db_session, tenant_id=tenant.id, repo_url="https://github.com/acme/app"
    )


def test_build_runner_succeeds_with_digest(db_session, tenant):
    job = _register(db_session, tenant)
    digest = "sha256:" + "ab" * 32

    def executor(j):
        assert j.image_name  # executor 拿到 job
        return digest

    builds.set_build_runner(build_runner.make_build_runner(executor))
    try:
        out = builds.dispatch_build(db_session, job)
        assert out.status == builds.BuildStatus.SUCCEEDED
        assert out.image_digest == digest
        assert out.finished_at is not None
        assert out.error_message in (None, "")
    finally:
        builds.set_build_runner(None)


def test_build_runner_invalid_digest_fails(db_session, tenant):
    job = _register(db_session, tenant)
    builds.set_build_runner(build_runner.make_build_runner(lambda j: "not-a-digest"))
    try:
        out = builds.dispatch_build(db_session, job)
        assert out.status == builds.BuildStatus.FAILED
        assert "digest" in (out.error_message or "")
        assert out.image_digest is None
    finally:
        builds.set_build_runner(None)


def test_build_runner_unwired_executor_fails_loud(db_session, tenant):
    job = _register(db_session, tenant)
    builds.set_build_runner(build_runner.make_build_runner(None))
    try:
        out = builds.dispatch_build(db_session, job)
        assert out.status == builds.BuildStatus.FAILED
        assert "未接線" in (out.error_message or "")
    finally:
        builds.set_build_runner(None)


def test_build_dispatch_without_runner_stays_queued(db_session, tenant):
    job = _register(db_session, tenant)
    builds.set_build_runner(None)
    out = builds.dispatch_build(db_session, job)
    assert out.status == builds.BuildStatus.QUEUED
    assert "runner 未設定" in (out.error_message or "")


def test_image_repo_path_convention(db_session, tenant):
    job = _register(db_session, tenant)
    path = build_runner.image_repo_path(job, "t-acme", "https://registry.example")
    assert path == f"https://registry.example/tenants/t-acme/{job.image_name}"


# ---------------------------------------------------------------------------
# 1.62 — stack :diff／compose 匯出寫入 audit_logs
# ---------------------------------------------------------------------------


def test_stack_diff_and_export_audited(client, tenant, db_session):
    resp = client.post("/v1/stacks", json=_stack_payload(), headers=HDRS)
    assert resp.status_code == 202, resp.text  # WORKPKG-BZ7：非同步部署契約
    stack_id = resp.json()["id"]

    resp = client.post(
        f"/v1/stacks/{stack_id}:diff",
        json={"services": [
            {"name": "web", "image": "nginx:1.27", "replicas": 1,
             "cpu_millicores": 250, "memory_mb": 256},
            {"name": "cache", "image": "redis:7", "replicas": 1,
             "cpu_millicores": 100, "memory_mb": 128},
        ], "volumes": []},
        headers=HDRS,
    )
    assert resp.status_code == 200
    assert resp.json()["added"] == ["cache"]

    resp = client.get(f"/v1/stacks/{stack_id}/compose.yaml", headers=HDRS)
    assert resp.status_code == 200

    actions = {
        a.action
        for a in db_session.query(AuditLog).filter(AuditLog.target == stack_id).all()
    }
    assert "stack.diff" in actions
    assert "stack.export" in actions


# ---------------------------------------------------------------------------
# 1.31 — 健康檢查端點（smoke）
# ---------------------------------------------------------------------------


def test_health_endpoint(client):
    resp = client.get("/health")
    assert resp.status_code == 200