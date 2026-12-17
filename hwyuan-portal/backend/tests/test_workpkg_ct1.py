"""工作包 CT1：buildctl push 前冪等預建 ECR repo（離線測試，seam 注入）。

根因（CT1 實測）：build 失敗 ``failed to push …/tenants/<tenant>/app:<tag>:
unknown: The repository with name … does not exist in the registry``——push 前
没人建過該 tenant 的 ECR repo。修法：``BuildkitExecutor`` 在找 pod／buildctl
前先用 ``ecr_ensurer`` seam 冪等預建 ``<registry>/tenants/<ns>/<image>``
（預設走 ``image_mirror._ensure_ecr_repository`` 的 boto3 create，BO1 實測
backend SA 已有 ECR 權限）。

覆蓋：ensurer 被呼叫＋路徑正確＋順序在 kubectl 之前、ensurer 失敗不阻斷、
預設 ensurer 走 image_mirror／boto3 create_repository、namespace 為空時
不呼叫 ensurer、dispatch 整合（succeeded＋digest）。
"""

from __future__ import annotations

import subprocess
import sys
import types

import pytest

from app.models import BuildJob, BuildStatus
from app.services import buildkit_executor as bke
from app.services import builds, image_mirror

DIGEST = "sha256:" + "ab" * 32
META = '{"containerimage.digest":"' + DIGEST + '","containerimage.config":"{}"}'


def _cp(stdout: str = "", stderr: str = "", rc: int = 0):
    return subprocess.CompletedProcess(args=["kubectl"], returncode=rc, stdout=stdout, stderr=stderr)


class FakeRunner:
    """get pods → pod 名；exec → metadata 輸出；指令記進共享 log。"""

    def __init__(self, log: list | None = None, exec_stdout: str = META):
        self.log = log if log is not None else []
        self.exec_stdout = exec_stdout

    def __call__(self, cmd):
        self.log.append("kubectl:" + " ".join(cmd[:4]))
        if "get" in cmd and "pods" in cmd:
            return _cp(stdout="buildkitd-0")
        return _cp(stdout=self.exec_stdout)


def _job(**over) -> BuildJob:
    kw = dict(
        id="cd" * 16,
        tenant_id="t1",
        repo_url="https://github.com/acme/app",
        repo_ref="main",
        context=".",
        dockerfile=None,
        image_name="app",
    )
    kw.update(over)
    return BuildJob(**kw)


def _recording_ensurer(log: list):
    def ensure(repo_uri: str) -> None:
        log.append(f"ensure:{repo_uri}")

    return ensure


# ---------------------------------------------------------------------------
# ensurer 呼叫：路徑正確＋順序在 kubectl 之前
# ---------------------------------------------------------------------------


def test_ensurer_called_with_tenant_repo_path_before_build():
    log: list = []
    ex = bke.BuildkitExecutor(
        runner=FakeRunner(log),
        namespace_resolver=lambda j: "t-c8818350d02170d02680",
        ecr_ensurer=_recording_ensurer(log),
    )
    assert ex(_job()) == DIGEST
    expected = f"{bke.DEFAULT_REGISTRY}/tenants/t-c8818350d02170d02680/app"
    assert log[0] == f"ensure:{expected}"  # 預建先於任何 kubectl 呼叫
    assert log[1].startswith("kubectl:")


def test_ensurer_uses_job_image_name_and_custom_registry():
    log: list = []
    ex = bke.BuildkitExecutor(
        registry="reg.example.test",  # 裸 host（與 BUILD_ECR_REGISTRY 契約一致）
        runner=FakeRunner(log),
        namespace_resolver=lambda j: "t-x",
        ecr_ensurer=_recording_ensurer(log),
    )
    ex(_job(image_name="api"))
    assert log[0] == "ensure:reg.example.test/tenants/t-x/api"


# ---------------------------------------------------------------------------
# 失敗不阻斷（best-effort；push 階段才会 fail-loud）
# ---------------------------------------------------------------------------


def test_ensurer_failure_does_not_block_build(caplog):
    def boom(repo_uri: str):
        raise RuntimeError("ecr api down")

    ex = bke.BuildkitExecutor(
        runner=FakeRunner(),
        namespace_resolver=lambda j: "t-x",
        ecr_ensurer=boom,
    )
    assert ex(_job()) == DIGEST  # 建置照常推進，不偽造也不中斷
    assert "ECR repo 預建失敗" in caplog.text


# ---------------------------------------------------------------------------
# 預設 ensurer：走 image_mirror（boto3 create_repository，冪等）
# ---------------------------------------------------------------------------


def test_default_ensurer_delegates_to_image_mirror(monkeypatch):
    seen: list = []
    monkeypatch.setattr(
        image_mirror, "_ensure_ecr_repository", lambda uri: seen.append(uri)
    )
    ex = bke.BuildkitExecutor(runner=FakeRunner(), namespace_resolver=lambda j: "t-x")
    ex(_job())
    assert seen == [f"{bke.DEFAULT_REGISTRY}/tenants/t-x/app"]


def test_default_ensurer_calls_boto3_create_repository(monkeypatch):
    created: list = []

    fake_boto3 = types.ModuleType("boto3")

    class _FakeECR:
        def create_repository(self, repositoryName):  # noqa: N803
            created.append(repositoryName)

    fake_boto3.client = lambda service, region_name=None: _FakeECR()
    monkeypatch.setitem(sys.modules, "boto3", fake_boto3)
    monkeypatch.setenv("AWS_REGION", "us-west-2")

    ex = bke.BuildkitExecutor(runner=FakeRunner(), namespace_resolver=lambda j: "t-x")
    ex(_job())
    # registry host 剝掉，只留 repo 路徑（ECR API 契約）
    assert created == ["tenants/t-x/app"]


def test_default_ensurer_swallows_repository_exists(monkeypatch):
    fake_boto3 = types.ModuleType("boto3")

    class _RepoExists(Exception):
        pass

    class _FakeECR:
        def create_repository(self, repositoryName):  # noqa: N803
            raise _RepoExists("Repository already exists")

    fake_boto3.client = lambda service, region_name=None: _FakeECR()
    monkeypatch.setitem(sys.modules, "boto3", fake_boto3)

    ex = bke.BuildkitExecutor(runner=FakeRunner(), namespace_resolver=lambda j: "t-x")
    assert ex(_job()) == DIGEST  # repo 已存在＝正常路徑，不報錯


# ---------------------------------------------------------------------------
# 邊界：namespace 為空 → 不呼叫 ensurer；dispatch 整合
# ---------------------------------------------------------------------------


def test_no_ensurer_call_when_namespace_empty():
    log: list = []
    ex = bke.BuildkitExecutor(
        runner=FakeRunner(log),
        namespace_resolver=lambda j: "",
        ecr_ensurer=_recording_ensurer(log),
    )
    with pytest.raises(RuntimeError, match="namespace 為空"):
        ex(_job())
    assert log == []


def test_dispatch_build_succeeds_with_ensurer(db_session, tenant):
    from app.services.build_runner import make_build_runner

    log: list = []
    job = builds.register_build(
        db_session, tenant_id=tenant.id, repo_url="https://github.com/acme/app"
    )
    ex = bke.BuildkitExecutor(
        runner=FakeRunner(log),
        namespace_resolver=lambda j: tenant.namespace,
        ecr_ensurer=_recording_ensurer(log),
    )
    builds.set_build_runner(make_build_runner(ex))
    try:
        out = builds.dispatch_build(db_session, job)
        assert out.status == BuildStatus.SUCCEEDED
        assert out.image_digest == DIGEST
        assert log[0] == f"ensure:{bke.DEFAULT_REGISTRY}/tenants/{tenant.namespace}/app"
    finally:
        builds.set_build_runner(None)
