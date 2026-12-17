"""工作包 BG1：BuildKit executor 離線測試（無集群；runner／resolver 注入 seam）。

覆蓋：digest 解析成功、pod 找不到、build 失敗、無 digest、逾時、輸入驗證
（ref／url／context／image_name）、namespace resolver、apply_build_backend
的 env 門控與接線（dispatch → succeeded＋digest）。
"""

from __future__ import annotations

import subprocess

import pytest

from app.models import BuildJob, BuildStatus
from app.services import builds
from app.services import buildkit_executor as bke

DIGEST = "sha256:" + "cd" * 32
META = '{"containerimage.digest":"' + DIGEST + '","containerimage.config":"{}"}'


def _cp(stdout: str = "", stderr: str = "", rc: int = 0):
    return subprocess.CompletedProcess(args=["kubectl"], returncode=rc, stdout=stdout, stderr=stderr)


class FakeRunner:
    """依子命令內容回包：get pods → pod 名；exec → 預設 metadata 輸出。"""

    def __init__(self, pod_stdout="buildkitd-0", exec_stdout=META, exec_rc=0, exec_stderr=""):
        self.pod_stdout = pod_stdout
        self.exec_stdout = exec_stdout
        self.exec_rc = exec_rc
        self.exec_stderr = exec_stderr
        self.cmds: list[list[str]] = []

    def __call__(self, cmd):
        self.cmds.append(list(cmd))
        if "get" in cmd and "pods" in cmd:
            return _cp(stdout=self.pod_stdout)
        return _cp(stdout=self.exec_stdout, stderr=self.exec_stderr, rc=self.exec_rc)


def _job(**over) -> BuildJob:
    kw = dict(
        id="ab" * 16,
        tenant_id="t1",
        repo_url="https://github.com/acme/app",
        repo_ref="main",
        context=".",
        dockerfile=None,
        image_name="app",
    )
    kw.update(over)
    return BuildJob(**kw)


def _executor(runner, ns="t-alice", **kw) -> bke.BuildkitExecutor:
    return bke.BuildkitExecutor(
        runner=runner, namespace_resolver=lambda j: ns, **kw
    )


# ---------------------------------------------------------------------------
# executor 成功路徑＋腳本內容
# ---------------------------------------------------------------------------


def test_executor_returns_digest_and_builds_right_script(db_session, tenant):
    job = builds.register_build(
        db_session, tenant_id=tenant.id, repo_url="https://github.com/acme/app"
    )
    fr = FakeRunner()
    ex = _executor(fr, ns=tenant.namespace)
    assert ex(job) == DIGEST
    # 兩支指令：get pods（找 pod）＋ exec（跑腳本）
    assert len(fr.cmds) == 2
    assert fr.cmds[0][:4] == ["kubectl", "-n", "build-system", "get"]
    assert fr.cmds[1][:5] == ["kubectl", "-n", "build-system", "exec", "buildkitd-0"]
    script = fr.cmds[1][-1]
    repo = f"{bke.DEFAULT_REGISTRY}/tenants/{tenant.namespace}/app"
    assert "git clone" in script
    assert "https://github.com/acme/app" in script
    assert "buildctl" in script
    assert "--metadata-file" in script
    assert f"name={repo}:{job.id}" in script  # push 目標＋tag=job id
    assert "push=true" in script


def test_executor_context_subdir_and_dockerfile_opt():
    job = _job(context="sub/dir", dockerfile="custom.Dockerfile")
    fr = FakeRunner()
    ex = _executor(fr, ns="t-x")
    assert ex(job) == DIGEST
    script = fr.cmds[1][-1]
    assert "$W/src/sub/dir" in script
    assert "--opt filename=custom.Dockerfile" in script


# ---------------------------------------------------------------------------
# 失敗路徑（不偽造 digest）
# ---------------------------------------------------------------------------


def test_executor_pod_not_found():
    fr = FakeRunner(pod_stdout="")
    ex = _executor(fr)
    with pytest.raises(RuntimeError, match="找不到 Running 的 buildkitd pod"):
        ex(_job())


def test_executor_build_failure_reports_stderr_tail():
    fr = FakeRunner(exec_rc=1, exec_stderr="buildctl: Error: dockerfile not found")
    ex = _executor(fr)
    with pytest.raises(RuntimeError, match="建置失敗") as ei:
        ex(_job())
    assert "dockerfile not found" in str(ei.value)


def test_executor_missing_digest_fails():
    fr = FakeRunner(exec_stdout="some progress output, no metadata")
    ex = _executor(fr)
    with pytest.raises(RuntimeError, match="無法從 buildctl metadata"):
        ex(_job())


def test_executor_timeout_fails():
    def boom(cmd):
        raise subprocess.TimeoutExpired(cmd, 1)

    ex = _executor(boom)
    with pytest.raises(RuntimeError, match="逾時"):
        ex(_job())


# ---------------------------------------------------------------------------
# 輸入驗證（registration 已擋一層，executor 再擋一層）
# ---------------------------------------------------------------------------


def test_executor_rejects_non_github_url():
    ex = _executor(FakeRunner())
    with pytest.raises(RuntimeError, match="repo URL 不合法"):
        ex(_job(repo_url="https://gitlab.com/acme/app"))


@pytest.mark.parametrize(
    "over,match",
    [
        ({"repo_ref": "…"}, "repo_ref"),
        ({"repo_ref": "v1;rm"}, "repo_ref"),
        ({"context": "../etc"}, "context"),
        ({"context": "/abs"}, "context"),
        ({"dockerfile": "a..b"}, "dockerfile"),
        ({"image_name": "App!!"}, "image_name"),
        ({"id": "not-uuid"}, "job id"),
    ],
)
def test_executor_rejects_bad_inputs(over, match):
    ex = _executor(FakeRunner())
    with pytest.raises(RuntimeError, match=match):
        ex(_job(**over))


# ---------------------------------------------------------------------------
# namespace resolver（預設走 DB）
# ---------------------------------------------------------------------------


def test_namespace_resolver_from_db(db_session, tenant, monkeypatch):
    import app.db

    job = builds.register_build(
        db_session, tenant_id=tenant.id, repo_url="https://github.com/acme/app"
    )
    monkeypatch.setattr(app.db, "SessionLocal", lambda: db_session)
    assert bke._db_namespace_resolver(job) == tenant.namespace


def test_namespace_resolver_missing_tenant(db_session, monkeypatch):
    import app.db

    monkeypatch.setattr(app.db, "SessionLocal", lambda: db_session)
    with pytest.raises(RuntimeError, match="tenant 不存在"):
        bke._db_namespace_resolver(_job(tenant_id="nope"))


# ---------------------------------------------------------------------------
# apply_build_backend：env 門控＋接線
# ---------------------------------------------------------------------------


def test_apply_build_backend_default_none(monkeypatch):
    monkeypatch.delenv("BUILD_RUNNER_BACKEND", raising=False)
    builds.set_build_runner(None)
    assert bke.apply_build_backend() == "none"
    assert builds._build_runner is None
    assert bke.build_backend_from_env() == "none"


def test_apply_build_backend_buildkit_constructs_from_env(monkeypatch):
    monkeypatch.setenv("BUILD_RUNNER_BACKEND", "buildkit")
    monkeypatch.setenv("BUILD_ECR_REGISTRY", "registry.example")
    monkeypatch.setenv("BUILDKIT_NAMESPACE", "build-system")
    builds.set_build_runner(None)
    try:
        assert bke.apply_build_backend() == "buildkit"
        assert builds._build_runner is not None
    finally:
        builds.set_build_runner(None)


def test_apply_build_backend_wires_dispatch_to_succeeded(monkeypatch, db_session, tenant):
    monkeypatch.setenv("BUILD_RUNNER_BACKEND", "buildkit")

    class FakeEx:
        def __call__(self, job):
            return DIGEST

    builds.set_build_runner(None)
    try:
        assert bke.apply_build_backend(executor=FakeEx()) == "buildkit"
        job = builds.register_build(
            db_session, tenant_id=tenant.id, repo_url="https://github.com/acme/app"
        )
        out = builds.dispatch_build(db_session, job)
        assert out.status == BuildStatus.SUCCEEDED
        assert out.image_digest == DIGEST
        assert out.finished_at is not None
    finally:
        builds.set_build_runner(None)