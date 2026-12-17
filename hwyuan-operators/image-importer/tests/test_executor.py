"""crane 執行介面測試（任務 1.36a）：全部以注入 runner 執行，不真跑程序。"""

from __future__ import annotations

import subprocess

import pytest

from image_importer import CraneExecutor, ExecutionResult, parse_command
from image_importer.planner import ImportPlan


class FakeRunner:
    """記錄呼叫並回預設（或指定）完成程序。"""

    def __init__(self, returncodes=None):
        self.calls: list[dict] = []
        self._returncodes = list(returncodes or [])

    def __call__(self, argv, env=None, capture_output=False, text=False,
                 timeout=None):
        self.calls.append({"argv": argv, "env": env, "timeout": timeout})
        rc = self._returncodes.pop(0) if self._returncodes else 0
        return subprocess.CompletedProcess(argv, rc, "out", "err")


CMD_A = "crane pull docker.io/library/nginx@sha256:" + "a" * 64 + " mirror-public/sha256:" + "a" * 64
CMD_B = "crane pull docker.io/library/redis@sha256:" + "b" * 64 + " mirror-public/sha256:" + "b" * 64


def test_parse_command_plain():
    env, argv = parse_command(CMD_A)
    assert env == {}
    assert argv[0] == "crane" and argv[1] == "pull"
    assert len(argv) == 4


def test_parse_command_ssl_cert_prefix():
    command = f"SSL_CERT_FILE=/path/ca.pem {CMD_A}"
    env, argv = parse_command(command)
    assert env == {"SSL_CERT_FILE": "/path/ca.pem"}
    assert argv[0] == "crane"


def test_run_success_with_injected_runner():
    runner = FakeRunner()
    executor = CraneExecutor(runner=runner)
    result = executor.run(CMD_A)
    assert isinstance(result, ExecutionResult)
    assert result.ok and result.returncode == 0
    assert runner.calls[0]["argv"][:2] == ["crane", "pull"]


def test_run_passes_env_and_timeout():
    runner = FakeRunner()
    executor = CraneExecutor(runner=runner, base_env={"LC_ALL": "C"}, timeout=42)
    executor.run(f"SSL_CERT_FILE=/tmp/ca.pem {CMD_A}")
    call = runner.calls[0]
    assert call["env"]["SSL_CERT_FILE"] == "/tmp/ca.pem"
    assert call["env"]["LC_ALL"] == "C"
    assert call["timeout"] == 42


def test_run_failure_returncode():
    runner = FakeRunner(returncodes=[1])
    result = CraneExecutor(runner=runner).run(CMD_A)
    assert not result.ok and result.returncode == 1
    assert result.stderr == "err"


def test_run_empty_command_raises():
    with pytest.raises(ValueError):
        CraneExecutor(runner=FakeRunner()).run("SSL_CERT_FILE=/x")


def test_run_plan_executes_all():
    plan = ImportPlan(commands=[CMD_A, CMD_B])
    runner = FakeRunner()
    results = CraneExecutor(runner=runner).run_plan(plan)
    assert len(results) == 2
    assert all(r.ok for r in results)
    assert len(runner.calls) == 2


def test_run_plan_fail_fast_stops_on_first_error():
    plan = ImportPlan(commands=[CMD_A, CMD_B])
    runner = FakeRunner(returncodes=[1, 0])
    results = CraneExecutor(runner=runner).run_plan(plan, fail_fast=True)
    assert len(results) == 1 and not results[0].ok
    assert len(runner.calls) == 1


def test_run_plan_continue_on_error():
    plan = ImportPlan(commands=[CMD_A, CMD_B])
    runner = FakeRunner(returncodes=[1, 0])
    results = CraneExecutor(runner=runner).run_plan(plan, fail_fast=False)
    assert len(results) == 2
    assert not results[0].ok and results[1].ok


def test_default_runner_is_subprocess_run():
    executor = CraneExecutor()
    assert executor._runner is subprocess.run