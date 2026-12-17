"""工作包 CI1：foodmon build 失敗（找不到 Dockerfile）→ 友善錯誤訊息。

背景：HTTP404Not-Found/foodmon repo 根目錄沒有 Dockerfile（純前端 Vite 專案），
使用者未填 dockerfile 欄位（context='.'、dockerfile=None），buildkitd 只回
「open Dockerfile: no such file or directory」裸訊息。

改善：
1. build_script 在 buildctl 前加前測：Dockerfile 不存在 → 輸出
   ERROR_DOCKERFILE_MISSING＋repo 顶层文件樹＋表單引导，exit 3。
2. __call__ 偵測 ERROR_DOCKERFILE_MISSING / failed to read dockerfile →
   轉成「找不到 Dockerfile。請在表單 dockerfile 欄位指定路徑…」友善訊息。
"""

from __future__ import annotations

import subprocess

import pytest

from app.models import BuildJob
from app.services import buildkit_executor as bke

META_OK = '{"containerimage.digest":"' + "sha256:" + "cd" * 32 + '"}'


def _cp(stdout: str = "", stderr: str = "", rc: int = 0):
    return subprocess.CompletedProcess(args=["kubectl"], returncode=rc, stdout=stdout, stderr=stderr)


class FakeRunner:
    def __init__(self, exec_stdout=META_OK, exec_rc=0, exec_stderr=""):
        self.exec_stdout = exec_stdout
        self.exec_rc = exec_rc
        self.exec_stderr = exec_stderr
        self.cmds: list[list[str]] = []

    def __call__(self, cmd):
        self.cmds.append(list(cmd))
        if "get" in cmd and "pods" in cmd:
            return _cp(stdout="buildkitd-0")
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


def _executor(runner, ns="t-x") -> bke.BuildkitExecutor:
    return bke.BuildkitExecutor(runner=runner, namespace_resolver=lambda j: ns)


# ---------------------------------------------------------------------------
# build_script 前測
# ---------------------------------------------------------------------------


def test_script_has_dockerfile_precheck():
    fr = FakeRunner()
    ex = _executor(fr)
    ex(_job())
    script = fr.cmds[1][-1]
    assert "ERROR_DOCKERFILE_MISSING" in script
    # 前測在 buildctl 之前、cd context 之後
    assert script.index("ERROR_DOCKERFILE_MISSING") < script.index("buildctl")
    assert "[ ! -f" in script
    # 友善引导文字
    assert "dockerfile 欄位" in script


def test_script_precheck_uses_custom_dockerfile_path():
    fr = FakeRunner()
    ex = _executor(fr)
    ex(_job(context="sub/dir", dockerfile="docker/Dockerfile"))
    script = fr.cmds[1][-1]
    assert "docker/Dockerfile" in script
    assert "--opt filename=docker/Dockerfile" in script


# ---------------------------------------------------------------------------
# __call__ 錯誤映射
# ---------------------------------------------------------------------------


def test_buildkit_raw_dockerfile_error_becomes_friendly():
    """模拟 foodmon 实际遇到的 buildkit 裸错误。"""
    fr = FakeRunner(
        exec_rc=1,
        exec_stderr=(
            "#1 [internal] load build definition from Dockerfile\n"
            "#1 transferring dockerfile: 2B done\n"
            "#1 DONE 0.0s\n"
            "error: failed to solve: failed to read dockerfile: "
            "open Dockerfile: no such file or directory\n"
            "command terminated with exit code 1"
        ),
    )
    ex = _executor(fr)
    with pytest.raises(RuntimeError) as ei:
        ex(_job(repo_url="https://github.com/HTTP404Not-Found/foodmon"))
    msg = str(ei.value)
    assert "找不到 Dockerfile" in msg
    assert "dockerfile 欄位" in msg
    # buildkit 的 #N 进度行被滤掉，保留真正的错误行
    assert "failed to read dockerfile" in msg
    assert "#1 [internal]" not in msg


def test_precheck_marker_error_includes_file_tree():
    fr = FakeRunner(
        exec_rc=3,
        exec_stderr=(
            "ERROR_DOCKERFILE_MISSING: 在 context「.」找不到 Dockerfile（Dockerfile）。\n"
            "請在建置表單的 dockerfile 欄位指定正確路徑（相對於 context，例如 docker/Dockerfile），\n"
            "或確認 repo 內含 Dockerfile。\n"
            "--- repo 顶层文件（$W/src）---\n"
            "README.md\npackage.json\nsrc\n--- context 目录内容 ---\n"
            "README.md\n"
        ),
    )
    ex = _executor(fr)
    with pytest.raises(RuntimeError) as ei:
        ex(_job())
    msg = str(ei.value)
    assert "找不到 Dockerfile" in msg
    # repo 顶层文件树出现在错误里，方便使用者判断该填什么路径
    assert "package.json" in msg


def test_generic_build_failure_still_reports_tail():
    """非 Dockerfile 问题的失败维持原格式（回归保护）。"""
    fr = FakeRunner(exec_rc=1, exec_stderr="buildctl: Error: push denied")
    ex = _executor(fr)
    with pytest.raises(RuntimeError, match="建置失敗") as ei:
        ex(_job())
    assert "push denied" in str(ei.value)


def test_success_path_unchanged():
    fr = FakeRunner()
    ex = _executor(fr)
    digest = "sha256:" + "cd" * 32
    assert ex(_job()) == digest