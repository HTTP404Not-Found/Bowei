"""1.38 KubectlArgoCDClient 測試（工作包 IU）：零真實集群呼叫。

用可注入 runner（FakeRunner／StatefulFakeCluster）锁住：
- argv／stdin 命令构造（get／apply／delete、--ignore-not-found、--dry-run=server）
- list 只回傳带 managed-by label 的 Application（platform app 不纳入 diff）
- annotation ``hwyuan.uk/app-spec`` round-trip（image／replicas／values）
- manifest 内容（apiVersion argoproj.io/v1alpha1、project、destination t-* 推导）
- 错误路径（非零 rc、坏 JSON、repo_url 未设置 → KubectlError fail-loud）
- 与 Reconciler／InMemoryAppStore 的端到端收敛（create→drift→update→delete）
"""

from __future__ import annotations

import json

import pytest

from app_reconciler.k8s_client import (
    APP_SPEC_ANNOTATION,
    MANAGED_LABEL,
    MANAGED_LABEL_VALUE,
    KubectlArgoCDClient,
    KubectlError,
)
from app_reconciler.mocks import InMemoryAppStore
from app_reconciler.models import ActualApplication, AppSpec
from app_reconciler.reconciler import Reconciler


class FakeRunner:
    """记录 (argv, stdin)，回传预设 (rc, out, err)。"""

    def __init__(self, rc=0, out="", err=""):
        self.rc = rc
        self.out = out
        self.err = err
        self.calls: list[tuple[list[str], str | None]] = []

    def __call__(self, argv, stdin=None):
        self.calls.append((list(argv), stdin))
        return self.rc, self.out, self.err


class StatefulFakeCluster:
    """有状态的假集群：apply 存入、get 列出、delete 移除（模拟 kubectl）。"""

    def __init__(self):
        self.apps: dict[str, dict] = {}
        self.calls: list[tuple[list[str], str | None]] = []

    def __call__(self, argv, stdin=None):
        self.calls.append((list(argv), stdin))
        if argv[1] == "get":
            return 0, json.dumps({"items": list(self.apps.values())}), ""
        if argv[1] == "apply":
            manifest = json.loads(stdin)
            name = manifest["metadata"]["name"]
            manifest.setdefault(
                "status",
                {"sync": {"status": "OutOfSync"}, "health": {"status": "Progressing"}},
            )
            self.apps[name] = manifest
            return 0, f"application.argoproj.io/{name} configured", ""
        if argv[1] == "delete":
            name = argv[2].split("/", 1)[1]
            self.apps.pop(name, None)
            return 0, "deleted", ""
        return 1, "", f"unknown argv: {argv}"


def managed_item(name="alice--web", image="nginx:1.27", replicas=1, values=None,
                 sync="Synced", health="Healthy", managed=True):
    labels = {MANAGED_LABEL: MANAGED_LABEL_VALUE} if managed else {"app": "platform"}
    return {
        "metadata": {
            "name": name,
            "labels": labels,
            "annotations": {
                APP_SPEC_ANNOTATION: json.dumps(
                    {"image": image, "replicas": replicas, "values": values or {}},
                    sort_keys=True,
                )
            },
        },
        "status": {"sync": {"status": sync}, "health": {"status": health}},
    }


def make_client(runner, **kw) -> KubectlArgoCDClient:
    kw.setdefault("repo_url", "https://charts.example.invalid/generic-app")
    return KubectlArgoCDClient(runner=runner, **kw)


# --- list ---

def test_list_empty():
    client = make_client(FakeRunner(out=json.dumps({"items": []})))
    assert client.list_applications() == []


def test_list_parses_tracked_fields_and_status():
    out = json.dumps({"items": [managed_item()]})
    client = make_client(FakeRunner(out=out))
    apps = client.list_applications()
    assert len(apps) == 1
    a = apps[0]
    assert (a.name, a.image, a.replicas) == ("alice--web", "nginx:1.27", 1)
    assert a.sync_status == "Synced"
    assert a.health_status == "Healthy"


def test_list_filters_unmanaged_apps():
    """platform／其他管轄的 Application 不纳入 diff（避免被当 orphan 删除）。"""
    out = json.dumps({"items": [managed_item(), managed_item(name="platform-argocd", managed=False)]})
    client = make_client(FakeRunner(out=out))
    names = [a.name for a in client.list_applications()]
    assert names == ["alice--web"]


def test_list_bad_annotation_degrades_to_empty_spec():
    item = managed_item()
    item["metadata"]["annotations"][APP_SPEC_ANNOTATION] = "{broken"
    client = make_client(FakeRunner(out=json.dumps({"items": [item]})))
    a = client.list_applications()[0]
    assert a.image == "" and a.replicas == 1 and a.values == {}


def test_list_nonzero_rc_raises():
    client = make_client(FakeRunner(rc=1, err="error: no resources"))
    with pytest.raises(KubectlError, match="list applications"):
        client.list_applications()


def test_list_bad_json_raises():
    client = make_client(FakeRunner(out="not json"))
    with pytest.raises(KubectlError, match="JSON"):
        client.list_applications()


def test_list_argv_and_context():
    runner = FakeRunner(out='{"items": []}')
    client = make_client(runner, context="lab", namespace="argocd")
    client.list_applications()
    argv = runner.calls[0][0]
    assert argv[:2] == ["kubectl", "get"]
    assert "applications.argoproj.io" in argv
    assert argv[argv.index("-n") + 1] == "argocd"
    assert argv[-2:] == ["--context", "lab"]


# --- create／update（apply）---

def test_apply_manifest_content():
    runner = FakeRunner()
    client = make_client(runner, project="tenants")
    spec = AppSpec(name="alice--web", image="nginx:1.28", replicas=3,
                   values={"run_options": {"limits": {"cpu": "500m"}}})
    client.create_application(spec)
    argv, stdin = runner.calls[0]
    assert argv[:3] == ["kubectl", "apply", "-f"]
    m = json.loads(stdin)
    assert m["apiVersion"] == "argoproj.io/v1alpha1"
    assert m["kind"] == "Application"
    assert m["metadata"]["name"] == "alice--web"
    assert m["metadata"]["namespace"] == "argocd"
    assert m["metadata"]["labels"][MANAGED_LABEL] == MANAGED_LABEL_VALUE
    tracked = json.loads(m["metadata"]["annotations"][APP_SPEC_ANNOTATION])
    assert tracked == {"image": "nginx:1.28", "replicas": 3,
                       "values": {"run_options": {"limits": {"cpu": "500m"}}}}
    assert m["spec"]["project"] == "tenants"
    assert m["spec"]["source"]["repoURL"] == "https://charts.example.invalid/generic-app"
    # <tenant>--<app> → t-<tenant>（portal 租戶 ns 慣例）
    assert m["spec"]["destination"] == {
        "server": "https://kubernetes.default.svc", "namespace": "t-alice",
    }
    assert "syncPolicy" not in m["spec"]  # 默认 manual sync（演练安全）


def test_apply_without_separator_falls_back_to_default_namespace():
    runner = FakeRunner()
    client = make_client(runner, default_namespace="platform")
    client.create_application(AppSpec(name="web", image="nginx:1.27"))
    m = json.loads(runner.calls[0][1])
    assert m["spec"]["destination"]["namespace"] == "platform"


def test_apply_auto_sync_adds_policy():
    runner = FakeRunner()
    client = make_client(runner, auto_sync=True)
    client.update_application(AppSpec(name="alice--web", image="nginx:1.27"))
    m = json.loads(runner.calls[0][1])
    assert m["spec"]["syncPolicy"]["automated"] == {"prune": True, "selfHeal": True}


def test_apply_dry_run_appends_server_side_flag():
    runner = FakeRunner()
    client = make_client(runner, dry_run=True)
    client.create_application(AppSpec(name="alice--web", image="nginx:1.27"))
    assert runner.calls[0][0] == ["kubectl", "apply", "-f", "-", "--dry-run=server"]


def test_apply_missing_repo_url_raises():
    client = KubectlArgoCDClient(runner=FakeRunner(), repo_url=None)
    with pytest.raises(KubectlError, match="repo_url"):
        client.create_application(AppSpec(name="alice--web", image="nginx:1.27"))


def test_apply_failure_raises():
    client = make_client(FakeRunner(rc=1, err="Error from server: invalid"))
    with pytest.raises(KubectlError, match="create application"):
        client.create_application(AppSpec(name="alice--web", image="nginx:1.27"))


def test_update_uses_same_apply_path():
    runner = FakeRunner()
    client = make_client(runner)
    client.update_application(AppSpec(name="alice--web", image="nginx:1.29"))
    assert runner.calls[0][0][:3] == ["kubectl", "apply", "-f"]
    m = json.loads(runner.calls[0][1])
    assert json.loads(m["metadata"]["annotations"][APP_SPEC_ANNOTATION])["image"] == "nginx:1.29"


# --- delete ---

def test_delete_argv():
    runner = FakeRunner()
    client = make_client(runner)
    client.delete_application("alice--web")
    argv = runner.calls[0][0]
    assert argv[:2] == ["kubectl", "delete"]
    assert "application.argoproj.io/alice--web" in argv
    assert "--ignore-not-found" in argv


def test_delete_failure_raises():
    client = make_client(FakeRunner(rc=1, err="boom"))
    with pytest.raises(KubectlError, match="delete application"):
        client.delete_application("alice--web")


# --- from_env ---

def test_from_env_reads_config_without_credentials(monkeypatch):
    monkeypatch.setenv("ARGOCD_REPO_URL", "https://charts.example.invalid/generic-app")
    monkeypatch.setenv("ARGOCD_PROJECT", "tenants")
    monkeypatch.setenv("ARGOCD_NAMESPACE", "argocd")
    monkeypatch.setenv("ARGOCD_AUTO_SYNC", "true")
    client = KubectlArgoCDClient.from_env(runner=FakeRunner())
    assert client.project == "tenants"
    assert client.repo_url == "https://charts.example.invalid/generic-app"
    assert client.auto_sync is True


# --- 端到端：Reconciler × StatefulFakeCluster ---

def test_reconciler_end_to_end_converges():
    cluster = StatefulFakeCluster()
    client = make_client(cluster)
    store = InMemoryAppStore([AppSpec(name="alice--web", image="nginx:1.27", replicas=1)])

    rec = Reconciler(store, client)
    report = rec.reconcile(apply=True)  # missing → CREATE
    assert [a.kind.value for a in report.actions] == ["create"]
    assert "alice--web" in cluster.apps
    assert rec.is_converged()  # annotation round-trip 后无 drift

    # 集群侧被手改（模拟 drift）→ UPDATE 修正
    item = cluster.apps["alice--web"]
    item["metadata"]["annotations"][APP_SPEC_ANNOTATION] = json.dumps(
        {"image": "nginx:1.26", "replicas": 1, "values": {}}, sort_keys=True
    )
    assert not rec.is_converged()
    report = rec.reconcile(apply=True)
    assert [a.kind.value for a in report.actions] == ["update"]
    assert rec.is_converged()

    # DB 移除 → orphan DELETE（只删 managed app）
    cluster.apps["platform-argocd"] = managed_item(name="platform-argocd", managed=False)
    store.remove("alice--web")
    report = rec.reconcile(apply=True)
    assert [a.kind.value for a in report.actions] == ["delete"]
    assert "alice--web" not in cluster.apps
    assert "platform-argocd" in cluster.apps  # 非 managed 不动


def test_calls_audit_records_every_operation():
    cluster = StatefulFakeCluster()
    client = make_client(cluster)
    client.list_applications()
    client.create_application(AppSpec(name="alice--web", image="nginx:1.27"))
    client.delete_application("alice--web")
    assert [c[0][1] for c in cluster.calls] == ["get", "apply", "delete"]
