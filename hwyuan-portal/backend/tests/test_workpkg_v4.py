"""工作包 V4：真集群操作測試（:restart pod 重建、:run-job 真 Job、terminal exec 標記）。

離線策略（與既有工作包一致）：
- ``KubectlAppOps`` 用 fake runner（argv 比對＋預置回應），不打真集群；
- router 端點用 monkeypatch ``k8s_app_ops.get_app_ops`` 注入 fake ops；
- terminal WS 用 monkeypatch ``k8s_exec.get_exec_client`` 注入 fake exec
  client／session（``implements_real_exec`` 旗標驱动）。
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.models import App, AuditLog, JobRun
from app.services import k8s_app_ops
from app.services.k8s_app_ops import (
    AppOpsError,
    KubectlAppOps,
    MockAppOps,
    RestartTimeoutError,
    build_apply_job_command,
    build_delete_pod_command,
    build_get_deployments_command,
    build_get_job_command,
    build_get_pods_command,
    build_job_manifest,
    build_rollout_restart_command,
    build_rollout_status_command,
    filter_app_pods,
    find_deployment,
    job_phase,
    job_summary,
    pod_refs,
    wait_for_job,
)

HDRS = {"X-Test-Sub": "test-sub-alice"}


def _create_app(client, name="v4app", image="nginx:latest"):
    resp = client.post(
        "/v1/apps",
        json={
            "name": name,
            "image": image,
            "replicas": 1,
            "cpu_millicores": 250,
            "memory_mb": 256,
        },
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _app(app_id="app-1", name="rz-pvc-check"):
    return App(id=app_id, tenant_id="t-1", name=name, image="nginx:latest")


def _deployment(name="rz-pvc-check", app_id="app-1"):
    return {
        "metadata": {
            "name": name,
            "labels": {"hwyuan.uk/app-id": app_id},
        },
        "spec": {"selector": {"matchLabels": {"hwyuan.uk/app-id": app_id}}},
    }


def _pod(name="pod-1", uid="uid-1", phase="Running", owned=True, app_id="app-1"):
    metadata = {"name": name, "uid": uid, "labels": {"hwyuan.uk/app-id": app_id}}
    if owned:
        metadata["ownerReferences"] = [{"kind": "ReplicaSet", "name": "rs-1"}]
    return {"metadata": metadata, "status": {"phase": phase}}


def _pods_payload(*pods):
    return {"items": list(pods)}


def _job_complete():
    return {
        "status": {
            "succeeded": 1,
            "conditions": [{"type": "Complete", "status": "True", "message": "Job completed"}],
        }
    }


def _job_failed():
    return {
        "status": {
            "failed": 1,
            "conditions": [{"type": "Failed", "status": "True", "message": "Pod deleted"}],
        }
    }


def _job_running():
    return {"status": {"active": 1}}


class FakeKubectl:
    """fake runner：argv 子字串比對＋依序回應；記錄全部呼叫與 stdin。"""

    def __init__(self):
        self.calls: list[tuple[str, str | None]] = []
        self._plan: list[list] = []

    def expect(self, match: str, *responses: dict):
        self._plan.append([match, list(responses)])

    def __call__(self, argv, timeout_s=150, input_text=None):
        joined = " ".join(argv)
        self.calls.append((joined, input_text))
        for entry in self._plan:
            if entry[0] in joined and entry[1]:
                resp = entry[1].pop(0)
                if "rc" not in resp:
                    # 未包 rc 的回應視為成功＋JSON stdout（get pods/deployments/job 用）
                    resp = {"rc": 0, "stdout": json.dumps(resp), "stderr": ""}
                return resp
        return {"rc": 1, "stdout": "", "stderr": f"FakeKubectl: no fake response for: {joined}"}

    def argv_list(self, match: str) -> list[str] | None:
        for joined, _ in self.calls:
            if match in joined:
                return joined
        return None


# ---------------------------------------------------------------------------
# 指令組裝（純函數、逐字斷言）
# ---------------------------------------------------------------------------


def test_build_commands_exact_argv():
    assert build_get_deployments_command("t-test") == [
        "kubectl", "get", "deployments", "-n", "t-test", "-o", "json"
    ]
    assert build_get_pods_command("t-test") == [
        "kubectl", "get", "pods", "-n", "t-test", "-o", "json"
    ]
    assert build_rollout_restart_command("rz-pvc-check", "t-test") == [
        "kubectl", "rollout", "restart", "deployment/rz-pvc-check", "-n", "t-test"
    ]
    assert build_rollout_status_command("rz-pvc-check", "t-test", 90) == [
        "kubectl", "rollout", "status", "deployment/rz-pvc-check",
        "-n", "t-test", "--timeout=90s",
    ]
    assert build_delete_pod_command("pod-1", "t-test") == [
        "kubectl", "delete", "pod", "pod-1", "-n", "t-test", "--wait=false"
    ]
    assert build_apply_job_command("t-test") == ["kubectl", "apply", "-f", "-", "-n", "t-test"]
    assert build_get_job_command("jobrun-x", "t-test") == [
        "kubectl", "get", "job", "jobrun-x", "-n", "t-test", "-o", "json"
    ]


def test_build_job_manifest_structure():
    manifest = build_job_manifest(
        "jobrun-1", "t-test", "nginx:latest", command=["/bin/sh", "-c", "echo ok"], app_id="app-1"
    )
    assert manifest["apiVersion"] == "batch/v1"
    assert manifest["kind"] == "Job"
    assert manifest["metadata"]["name"] == "jobrun-1"
    assert manifest["metadata"]["namespace"] == "t-test"
    # Job metadata 带 app-id label（便於列舉）；pod template 不帶（避免被
    # terminal/attach 的 select_pod 誤選）
    assert manifest["metadata"]["labels"]["hwyuan.uk/app-id"] == "app-1"
    assert "hwyuan.uk/app-id" not in manifest["spec"]["template"]["metadata"]["labels"]
    assert manifest["spec"]["backoffLimit"] == 0
    assert manifest["spec"]["ttlSecondsAfterFinished"] == 3600
    container = manifest["spec"]["template"]["spec"]["containers"][0]
    assert container["image"] == "nginx:latest"
    assert container["command"] == ["/bin/sh", "-c", "echo ok"]
    assert manifest["spec"]["template"]["spec"]["restartPolicy"] == "Never"
    # 無 command 時不寫 command 欄位（用映像預設 entrypoint）
    bare = build_job_manifest("j2", "t-test", "nginx:latest")
    assert "command" not in bare["spec"]["template"]["spec"]["containers"][0]


def test_build_job_manifest_pull_secret(monkeypatch):
    """K8S_JOB_PULL_SECRET 设了才加 imagePullSecrets（工作包 V4 補丁）。"""
    monkeypatch.delenv("K8S_JOB_PULL_SECRET", raising=False)
    bare = build_job_manifest("j3", "t-test", "nginx:latest")
    assert "imagePullSecrets" not in bare["spec"]["template"]["spec"]

    monkeypatch.setenv("K8S_JOB_PULL_SECRET", "ecr-pull")
    manifest = build_job_manifest("j4", "t-test", "nginx:latest")
    assert manifest["spec"]["template"]["spec"]["imagePullSecrets"] == [{"name": "ecr-pull"}]

    # 空白字串＝視為未設
    monkeypatch.setenv("K8S_JOB_PULL_SECRET", "  ")
    assert build_job_manifest("j5", "t-test", "nginx:latest")["spec"]["template"]["spec"].get(
        "imagePullSecrets"
    ) is None


# ---------------------------------------------------------------------------
# JSON 解析（純函數）
# ---------------------------------------------------------------------------


def test_job_phase_parsing():
    assert job_phase(_job_complete()) == "succeeded"
    assert job_phase(_job_failed()) == "failed"
    assert job_phase(_job_running()) == "running"
    assert job_phase({"status": {}}) == "pending"
    assert job_phase({}) == "pending"


def test_job_phase_real_fast_complete_shape():
    """實測 k8s 1.37 快速完成 job 的回報形状：無 Complete condition、
    計數在 uncountedTerminatedPods → 仍须判 succeeded（V4 e2e 回帰）。"""
    real_shape = {
        "status": {
            "conditions": [
                {
                    "lastProbeTime": "2026-12-16T23:00:29Z",
                    "lastTransitionTime": "2026-12-16T23:00:29Z",
                    "message": "Reached expected number of succeeded pods",
                    "reason": "CompletionsReached",
                    "status": "True",
                    "type": "SuccessCriteriaMet",
                }
            ],
            "ready": 0,
            "startTime": "2026-12-16T23:00:25Z",
            "terminating": 0,
            "uncountedTerminatedPods": {"succeeded": ["3677c4ff-70f7-40be-9556-8898e40538fd"]},
        }
    }
    assert job_phase(real_shape) == "succeeded"
    summary = job_summary(real_shape)
    assert summary["phase"] == "succeeded"
    assert summary["succeeded"] == 1
    assert "Reached expected" in summary["message"]
    # 無 conditions 时用計數降级判断
    assert job_phase({"status": {"succeeded": 1}}) == "succeeded"
    assert job_phase({"status": {"failed": 1}}) == "failed"


def test_job_summary_extracts_message():
    summary = job_summary(_job_complete())
    assert summary["phase"] == "succeeded"
    assert summary["succeeded"] == 1
    assert summary["message"] == "Job completed"


def test_filter_app_pods_label_then_name():
    app = _app()
    pods = [_pod(name="a", app_id="app-1"), _pod(name="b", app_id="other"), _pod(name="rz-pvc-check", app_id="zzz")]
    # label 優先
    assert [p["metadata"]["name"] for p in filter_app_pods(pods, app)] == ["a"]
    # 無 label 命中时 fallback 名称
    pods_no_label = [{"metadata": {"name": "rz-pvc-check", "uid": "u", "labels": {}}, "status": {"phase": "Running"}}]
    assert len(filter_app_pods(pods_no_label, app)) == 1


def test_find_deployment_label_then_name():
    app = _app()
    assert find_deployment({"items": [_deployment()]}, app) is not None
    # label 不符但名称符
    dep = _deployment(name="rz-pvc-check", app_id="other")
    assert find_deployment({"items": [dep]}, app) is not None
    assert find_deployment({"items": []}, app) is None
    assert find_deployment({"items": [_deployment(name="x", app_id="y")]}, app) is None


def test_filter_app_pods_instance_label_fallback():
    """BR1：ArgoCD／Helm 部署 pod（無 app-id label、名稱不符）→ instance label fallback。"""
    from app.models import Tenant

    app = _app(app_id="app-1", name="nextcloud")
    app.tenant = Tenant(id="t-demo", username="demo", namespace="t-demo")
    pods = [
        {
            "metadata": {
                "name": "demo--nextcloud-abc",
                "uid": "u1",
                "labels": {"app.kubernetes.io/instance": "demo--nextcloud"},
            },
            "status": {"phase": "Running"},
        }
    ]
    assert [p["metadata"]["name"] for p in filter_app_pods(pods, app)] == [
        "demo--nextcloud-abc"
    ]
    # instance 不符 → 空清單（不誤選他应用的 pod）
    ghost = _app(app_id="app-2", name="ghost")
    ghost.tenant = Tenant(id="t-demo", username="demo", namespace="t-demo")
    assert filter_app_pods(pods, ghost) == []


def test_find_deployment_instance_label_fallback():
    """BR1：ArgoCD／Helm Deployment（無 app-id label、名稱不符）→ instance label fallback。"""
    from app.models import Tenant

    app = _app(app_id="app-1", name="nextcloud")
    app.tenant = Tenant(id="t-demo", username="demo", namespace="t-demo")
    dep = {
        "metadata": {
            "name": "demo--nextcloud",
            "labels": {"app.kubernetes.io/instance": "demo--nextcloud"},
        }
    }
    assert find_deployment({"items": [dep]}, app) is dep
    ghost = _app(app_id="app-2", name="ghost")
    ghost.tenant = Tenant(id="t-demo", username="demo", namespace="t-demo")
    assert find_deployment({"items": [dep]}, ghost) is None


def test_pod_refs_owner_and_uid():
    refs = pod_refs([_pod(uid="u1"), _pod(name="p2", uid="u2", owned=False)])
    assert refs[0].uid == "u1" and refs[0].owned is True
    assert refs[1].owned is False
    assert refs[0].as_dict() == {"name": "pod-1", "uid": "u1", "phase": "Running", "owned": True}


# ---------------------------------------------------------------------------
# KubectlAppOps.restart（fake runner）
# ---------------------------------------------------------------------------


def test_restart_rollout_path_verifies_new_uid():
    fake = FakeKubectl()
    fake.expect("get deployments", {"items": [_deployment()]})
    fake.expect(
        "get pods",
        _pods_payload(_pod(uid="old-uid")),   # before
        _pods_payload(_pod(name="pod-2", uid="new-uid")),  # after（rollout 重建）
    )
    fake.expect("rollout restart", {"rc": 0, "stdout": "", "stderr": ""})
    fake.expect("rollout status", {"rc": 0, "stdout": "deployment rolled out", "stderr": ""})
    ops = KubectlAppOps(runner=fake)

    result = ops.restart(_app(), "t-test", timeout_s=90)

    assert result["method"] == "rollout-restart"
    assert result["deployment"] == "rz-pvc-check"
    assert result["pods_before"][0]["uid"] == "old-uid"
    assert result["pods_after"][0]["uid"] == "new-uid"
    # 指令順序与內容
    joined_calls = [c for c, _ in fake.calls]
    assert any("rollout restart deployment/rz-pvc-check -n t-test" in c for c in joined_calls)
    assert any("rollout status deployment/rz-pvc-check -n t-test --timeout=90s" in c for c in joined_calls)


def test_restart_pods_after_excludes_terminating_old_pods():
    """rollout status 回時舊 pod 還在終止寬限期 → pods_after 只留新 pod（UID 換新乾淨証拠）。"""
    fake = FakeKubectl()
    fake.expect("get deployments", {"items": [_deployment()]})
    fake.expect(
        "get pods",
        _pods_payload(_pod(uid="old-uid")),
        # after：新 pod 已 Running＋舊 pod 仍在寬限期列 Running
        _pods_payload(_pod(name="pod-2", uid="new-uid"), _pod(uid="old-uid")),
    )
    fake.expect("rollout restart", {"rc": 0, "stdout": "", "stderr": ""})
    fake.expect("rollout status", {"rc": 0, "stdout": "", "stderr": ""})
    ops = KubectlAppOps(runner=fake)

    result = ops.restart(_app(), "t-test", timeout_s=90)

    assert [p["uid"] for p in result["pods_after"]] == ["new-uid"]
    assert result["pods_before"][0]["uid"] == "old-uid"


def test_restart_uid_unchanged_raises():
    fake = FakeKubectl()
    fake.expect("get deployments", {"items": [_deployment()]})
    fake.expect("get pods", _pods_payload(_pod(uid="same-uid")), _pods_payload(_pod(uid="same-uid")))
    fake.expect("rollout restart", {"rc": 0, "stdout": "", "stderr": ""})
    fake.expect("rollout status", {"rc": 0, "stdout": "", "stderr": ""})
    ops = KubectlAppOps(runner=fake)

    with pytest.raises(AppOpsError, match="UID"):
        ops.restart(_app(), "t-test")


def test_restart_no_running_pod_after_raises():
    fake = FakeKubectl()
    fake.expect("get deployments", {"items": [_deployment()]})
    fake.expect(
        "get pods",
        _pods_payload(_pod(uid="old-uid")),
        _pods_payload(_pod(name="pod-2", uid="new-uid", phase="Pending")),
    )
    fake.expect("rollout restart", {"rc": 0, "stdout": "", "stderr": ""})
    fake.expect("rollout status", {"rc": 0, "stdout": "", "stderr": ""})
    ops = KubectlAppOps(runner=fake)

    with pytest.raises(AppOpsError, match="Running"):
        ops.restart(_app(), "t-test")


def test_restart_falls_back_to_delete_owned_pod():
    fake = FakeKubectl()
    fake.expect("get deployments", {"items": []})  # 無 Deployment
    fake.expect(
        "get pods",
        _pods_payload(_pod(uid="old-uid")),                      # 删除前
        _pods_payload(_pod(name="pod-2", uid="new-uid")),        # 重建后
    )
    fake.expect("delete pod", {"rc": 0, "stdout": "pod deleted", "stderr": ""})
    ops = KubectlAppOps(runner=fake, sleep=lambda _s: None)

    result = ops.restart(_app(), "t-test", timeout_s=30)

    assert result["method"] == "delete-pod"
    assert result["deployment"] is None
    assert result["pods_after"][0]["uid"] == "new-uid"
    assert any("delete pod pod-1 -n t-test" in c for c, _ in fake.calls)


def test_restart_bare_pod_rejected():
    fake = FakeKubectl()
    fake.expect("get deployments", {"items": []})
    fake.expect("get pods", _pods_payload(_pod(uid="u1", owned=False)))
    ops = KubectlAppOps(runner=fake)

    with pytest.raises(AppOpsError, match="controller"):
        ops.restart(_app(), "t-test")


def test_restart_no_pods_at_all_raises():
    fake = FakeKubectl()
    fake.expect("get deployments", {"items": []})
    fake.expect("get pods", {"items": []})
    ops = KubectlAppOps(runner=fake)

    with pytest.raises(AppOpsError, match="找不到"):
        ops.restart(_app(), "t-test")


def test_restart_kubectl_error_raises():
    fake = FakeKubectl()
    fake.expect("get deployments", {"rc": 1, "stdout": "", "stderr": "Error from server (Forbidden)"})
    ops = KubectlAppOps(runner=fake)

    with pytest.raises(AppOpsError, match="Forbidden"):
        ops.restart(_app(), "t-test")


def test_restart_rollout_status_timeout_reports_pending():
    """QF1：rollout status 逾時 → RestartTimeoutError（非 raw kubectl error），worker 報重啟中／pending。"""
    fake = FakeKubectl()
    fake.expect("get deployments", {"items": [_deployment()]})
    fake.expect("get pods", _pods_payload(_pod(uid="old-uid")))
    fake.expect("rollout restart", {"rc": 0, "stdout": "", "stderr": ""})
    fake.expect(
        "rollout status",
        {"rc": 1, "stdout": "", "stderr": "error: timed out waiting for the condition"},
    )
    ops = KubectlAppOps(runner=fake)

    with pytest.raises(RestartTimeoutError, match="等待節點資源"):
        ops.restart(_app(), "t-test", timeout_s=90)
    # 仍為 AppOpsError  subclass：通用捕捉（router 502／worker fallback）不受影響
    assert issubclass(RestartTimeoutError, AppOpsError)


# ---------------------------------------------------------------------------
# KubectlAppOps.create_job／get_job／wait_for_job
# ---------------------------------------------------------------------------


def test_create_job_applies_manifest_via_stdin():
    fake = FakeKubectl()
    fake.expect("apply -f -", {"rc": 0, "stdout": "job.batch/jobrun-1 created", "stderr": ""})
    ops = KubectlAppOps(runner=fake)

    result = ops.create_job(_app(), "t-test", "jobrun-1", "nginx:latest", command=["/bin/sh", "-c", "echo ok"])

    assert result["created"] == "jobrun-1"
    # stdin 带完整 manifest JSON
    apply_call = next((inp for joined, inp in fake.calls if "apply -f -" in joined), None)
    assert apply_call is not None
    manifest = json.loads(apply_call)
    assert manifest["kind"] == "Job"
    assert manifest["metadata"]["name"] == "jobrun-1"
    assert manifest["spec"]["template"]["spec"]["containers"][0]["command"] == ["/bin/sh", "-c", "echo ok"]


def test_create_job_failure_raises():
    fake = FakeKubectl()
    fake.expect("apply -f -", {"rc": 1, "stdout": "", "stderr": "Error from server (Forbidden): jobs is forbidden"})
    ops = KubectlAppOps(runner=fake)

    with pytest.raises(AppOpsError, match="Forbidden"):
        ops.create_job(_app(), "t-test", "jobrun-1", "nginx:latest")


def test_get_job_not_found_returns_none():
    fake = FakeKubectl()
    fake.expect("get job", {"rc": 1, "stdout": "", "stderr": 'Error from server (NotFound): jobs.batch "jobrun-x" not found'})
    ops = KubectlAppOps(runner=fake)
    assert ops.get_job("t-test", "jobrun-x") is None


def test_get_job_other_error_raises():
    fake = FakeKubectl()
    fake.expect("get job", {"rc": 1, "stdout": "", "stderr": "Error from server (Forbidden)"})
    ops = KubectlAppOps(runner=fake)
    with pytest.raises(AppOpsError, match="Forbidden"):
        ops.get_job("t-test", "jobrun-x")


def test_wait_for_job_succeeds_after_polling():
    class SeqOps:
        def __init__(self):
            self.responses = [_job_running(), _job_running(), _job_complete()]

        def get_job(self, namespace, job_name):
            return self.responses.pop(0) if self.responses else _job_complete()

    sleeps: list[float] = []
    result = wait_for_job(SeqOps(), "t-test", "jobrun-1", timeout_s=60, sleep=sleeps.append)
    assert result["phase"] == "succeeded"
    assert sleeps == [3.0, 3.0]  # 輪詢間隔注入生效


def test_wait_for_job_timeout():
    class RunningOps:
        def get_job(self, namespace, job_name):
            return _job_running()

    result = wait_for_job(RunningOps(), "t-test", "jobrun-1", timeout_s=0, sleep=lambda _s: None)
    assert result["phase"] == "running"
    assert result["timeout"] is True
    assert result["last"]["phase"] == "running"


def test_mock_app_ops_marks_not_real():
    ops = MockAppOps()
    assert ops.implements_real_ops is False
    assert ops.restart(_app(), "t-test")["mock"] is True
    assert ops.get_job("t-test", "j") is None


# ---------------------------------------------------------------------------
# router：:restart（fake ops 注入）
# ---------------------------------------------------------------------------


class FakeRealOps:
    """router 注入用：implements_real_ops=True 的 fake。"""

    implements_real_ops = True

    def __init__(self, restart_result=None, restart_error=None, create_error=None, job_payload=None):
        self._restart_result = restart_result or {
            "method": "rollout-restart",
            "deployment": "rz-pvc-check",
            "pods_before": [{"name": "p1", "uid": "old", "phase": "Running", "owned": True}],
            "pods_after": [{"name": "p2", "uid": "new", "phase": "Running", "owned": True}],
        }
        self._restart_error = restart_error
        self._create_error = create_error
        self._job_payload = job_payload
        self.created_jobs: list[dict] = []

    def trigger_restart(self, app, namespace, timeout_s=90, sleep=None):
        if self._restart_error:
            raise self._restart_error
        self.last_restart = (app.id, namespace, timeout_s)
        trig = dict(self._restart_result)
        trig["pods_after"] = []
        trig["pending"] = True
        return trig

    def await_restart(self, app, namespace, trigger, timeout_s=90, sleep=None):
        return self._restart_result

    def create_job(self, app, namespace, job_name, image, command=None):
        if self._create_error:
            raise self._create_error
        self.created_jobs.append({"job": job_name, "namespace": namespace, "image": image, "command": command})
        return {"created": job_name}

    def get_job(self, namespace, job_name):
        return self._job_payload


def test_restart_mock_backend_keeps_skeleton(client, monkeypatch, tenant):
    monkeypatch.setattr(k8s_app_ops, "get_app_ops", lambda: MockAppOps())
    app_id = _create_app(client)
    resp = client.post(f"/v1/apps/{app_id}:restart", headers=HDRS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["cluster"] is None
    assert body["restart_count"] == 1


def test_restart_real_backend_returns_202_pending_and_worker_verifies(client, monkeypatch, tenant, db_session):
    """CH1：真集群重啟回 202 快速返回（不同步等 rollout）；背景 worker（monkeypatch
    同步執行＋注入测试 DB）验证 UID 并写 app.restart_verified＋app.restarted。"""
    import app.routers.apps as apps_router
    from app.models import AuditLog
    from app.services.events import bus

    fake = FakeRealOps()
    monkeypatch.setattr(k8s_app_ops, "get_app_ops", lambda: fake)
    spawned = []
    monkeypatch.setattr(apps_router, "_spawn_background", lambda fn, *args: spawned.append((fn, args)))
    app_id = _create_app(client)
    resp = client.post(f"/v1/apps/{app_id}:restart", headers=HDRS)
    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["pending"] is True
    assert body["cluster"]["pending"] is True
    assert body["cluster"]["pods_after"] == []
    assert body["restart_count"] == 1
    # namespace 来自租户（resolve_namespace）
    assert fake.last_restart[0] == app_id
    assert fake.last_restart[1].startswith("t-")
    assert len(spawned) == 1
    # 同步执行背景 worker：验证证据＋事件＋audit
    fn, args = spawned[0]
    fn(*args, session_factory=lambda: db_session)
    audits = [a.action for a in db_session.query(AuditLog).filter(AuditLog.target == app_id).all()]
    assert "app.restart" in audits
    assert "app.restart_verified" in audits
    types = [e.type for e in bus.history]
    assert "app.restart_started" in types
    assert "app.restarted" in types



def test_restart_real_backend_error_502_no_db_change(client, monkeypatch, tenant):
    fake = FakeRealOps(restart_error=AppOpsError("找不到 workload"))
    monkeypatch.setattr(k8s_app_ops, "get_app_ops", lambda: fake)
    app_id = _create_app(client)
    resp = client.post(f"/v1/apps/{app_id}:restart", headers=HDRS)
    assert resp.status_code == 502
    assert "找不到 workload" in resp.json()["detail"]
    # DB 未被計數：run_options 裡沒有 restart_count／last_restarted_at
    app_resp = client.get(f"/v1/apps/{app_id}", headers=HDRS)
    assert app_resp.status_code == 200
    run_options = app_resp.json().get("run_options") or {}
    assert "restart_count" not in run_options
    assert "last_restarted_at" not in run_options


def test_run_job_mock_backend_stays_queued(client, monkeypatch, tenant):
    monkeypatch.setattr(k8s_app_ops, "get_app_ops", lambda: MockAppOps())
    app_id = _create_app(client)
    resp = client.post(f"/v1/apps/{app_id}:run-job", headers=HDRS, json={})
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "queued"
    assert "k8s" not in body["detail"]


def test_run_job_real_backend_succeeded(client, monkeypatch, tenant):
    fake = FakeRealOps(job_payload=_job_complete())
    monkeypatch.setattr(k8s_app_ops, "get_app_ops", lambda: fake)
    app_id = _create_app(client)
    resp = client.post(
        f"/v1/apps/{app_id}:run-job",
        headers=HDRS,
        json={"command": ["/bin/sh", "-c", "echo hwyuan-v4-ok"], "timeout_s": 30},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "succeeded"
    assert body["detail"]["k8s"]["job"].startswith("jobrun-")
    assert body["detail"]["k8s"]["command"] == ["/bin/sh", "-c", "echo hwyuan-v4-ok"]
    assert body["detail"]["result"]["phase"] == "succeeded"
    assert body["started_at"] is not None
    assert body["finished_at"] is not None
    # 真建了 Job（image＝app.image）
    assert fake.created_jobs[0]["image"] == "nginx:latest"


def test_run_job_real_backend_failed(client, monkeypatch, tenant):
    fake = FakeRealOps(job_payload=_job_failed())
    monkeypatch.setattr(k8s_app_ops, "get_app_ops", lambda: fake)
    app_id = _create_app(client)
    resp = client.post(f"/v1/apps/{app_id}:run-job", headers=HDRS, json={})
    assert resp.status_code == 201, resp.text
    assert resp.json()["status"] == "failed"
    assert resp.json()["detail"]["result"]["phase"] == "failed"


def test_run_job_real_backend_create_error_502_and_failed_record(client, monkeypatch, tenant):
    fake = FakeRealOps(create_error=AppOpsError("jobs is forbidden"))
    monkeypatch.setattr(k8s_app_ops, "get_app_ops", lambda: fake)
    app_id = _create_app(client)
    resp = client.post(f"/v1/apps/{app_id}:run-job", headers=HDRS, json={})
    assert resp.status_code == 502
    assert "jobs is forbidden" in resp.json()["detail"]


# ---------------------------------------------------------------------------
# terminal WS：hello 幀 exec 標記（fake exec client 注入）
# ---------------------------------------------------------------------------


class FakeExecSession:
    pod_name = "pod-real-1"

    def __init__(self, outputs=()):
        self.inputs: list[str] = []
        self.resizes: list[tuple[int, int]] = []
        self.closed = False
        self._outputs = list(outputs)

    async def send_input(self, data):
        self.inputs.append(data)

    async def receive_output(self):
        return self._outputs.pop(0) if self._outputs else None

    async def resize(self, cols, rows):
        self.resizes.append((cols, rows))

    async def close(self):
        self.closed = True


class FakeExecClient:
    implements_real_exec = True

    def __init__(self, session=None, error=None):
        self._session = session
        self._error = error
        self.open_calls: list[dict] = []

    async def open_session(self, app, command=None, container=None, tty=False):
        self.open_calls.append({"command": command, "container": container, "tty": tty})
        if self._error:
            raise self._error
        return self._session


def test_terminal_hello_marks_real_exec(client, monkeypatch, tenant):
    from app.services import k8s_exec

    session = FakeExecSession(outputs=["pod stdout line\n"])
    fake_client = FakeExecClient(session=session)
    monkeypatch.setattr(k8s_exec, "get_exec_client", lambda: fake_client)
    app_id = _create_app(client)
    with client.websocket_connect(f"/v1/apps/{app_id}/terminal?cols=100&rows=30", headers=HDRS) as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello"
        assert hello["exec"] == "kubernetes"
        assert hello["pod"] == "pod-real-1"
        assert hello["pty"] == {"cols": 100, "rows": 30}
        assert "error" not in hello
        # stdin／resize 幀送進 session；泵輸出與 resized 確認的到達順序
        # 可能交錯（泵為背景任務），收集到兩者都出現為止
        ws.send_json({"type": "stdin", "data": "echo hwyuan-v4\n"})
        ws.send_json({"type": "resize", "cols": 120, "rows": 40})
        seen_types: set[str] = set()
        output_data = None
        for _ in range(4):
            msg = ws.receive_json()
            seen_types.add(msg["type"])
            if msg["type"] == "output":
                output_data = msg["data"]
            if {"output", "resized"} <= seen_types:
                break
        assert output_data == "pod stdout line\n"  # 背景泵把 session 輸出送到 WS
        assert "resized" in seen_types
        ws.send_json({"type": "close"})
        closed = ws.receive_json()
        assert closed["type"] == "closed"
    # session 收到 stdin／resize／close
    assert session.inputs == ["echo hwyuan-v4\n"]
    assert session.resizes == [(120, 40)]
    assert session.closed is True
    # open_session 用 /bin/sh＋tty
    assert fake_client.open_calls[0]["command"] == ["/bin/sh"]
    assert fake_client.open_calls[0]["tty"] is True


def test_terminal_hello_mock_backend(client, monkeypatch, tenant):
    from app.services import k8s_exec

    monkeypatch.setattr(k8s_exec, "get_exec_client", lambda: k8s_exec.NotImplementedExecClient())
    app_id = _create_app(client)
    with client.websocket_connect(f"/v1/apps/{app_id}/terminal", headers=HDRS) as ws:
        hello = ws.receive_json()
        assert hello["exec"] == "mock"
        assert "pod" not in hello
        ws.send_json({"type": "stdin", "data": "hello\n"})
        out = ws.receive_json()
        assert out["type"] == "output"
        assert "[mock] echo: hello" in out["data"]
        ws.send_json({"type": "close"})


def test_terminal_hello_real_backend_open_error_no_mock_fallback(client, monkeypatch, tenant):
    """CE1：real backend 開啟失敗 → error 幀＋close（不再 fallback mock echo）。"""
    from app.services import k8s_exec

    monkeypatch.setattr(
        k8s_exec,
        "get_exec_client",
        lambda: FakeExecClient(error=RuntimeError("no Running Pod for app")),
    )
    app_id = _create_app(client)
    with client.websocket_connect(f"/v1/apps/{app_id}/terminal", headers=HDRS) as ws:
        err = ws.receive_json()
        assert err["type"] == "error"
        assert "no Running Pod" in err["detail"]


def test_terminal_production_rejects_mock_backend(client, monkeypatch, tenant):
    """CE1：production 環境 mock backend → error 幀＋close，無模擬分支。

    production 會拒絕 X-Test-Sub（BZ2），故直接 mock ``_authorize`` 隔離
    身分層，只測 production 的 mock 閘門本身。
    """
    from types import SimpleNamespace

    from app.routers import streams
    from app.schemas import Principal
    from app.services import k8s_exec

    async def _fake_authorize(websocket, db, app_id):
        return (
            Principal(sub="test-sub-alice", username="alice", groups=[]),
            SimpleNamespace(id=app_id, tenant_id="t-1"),
        )

    monkeypatch.setattr(streams, "_authorize", _fake_authorize)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setattr(
        k8s_exec, "get_exec_client", lambda: k8s_exec.NotImplementedExecClient()
    )
    with client.websocket_connect("/v1/apps/app-1/terminal", headers=HDRS) as ws:
        err = ws.receive_json()
        assert err["type"] == "error"
        assert "production" in err["detail"]