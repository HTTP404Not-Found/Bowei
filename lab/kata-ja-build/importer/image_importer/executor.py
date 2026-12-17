"""crane 真實執行介面（任務 1.36a）。

把 ImportPlanner 產生的命令字串實際執行（subprocess），但 runner 可注入，
單元測試不觸及真實程序、不連 registry。

命令字串慣例（見 crane.py）：
- 可選前綴 ``SSL_CERT_FILE=<path>``（租戶自簽 CA）→ 解析為環境變數；
- 其餘以 shlex.quote 逐段保護 → 以 shlex.split 還原為 argv。
"""

from __future__ import annotations

import os
import shlex
import subprocess
from dataclasses import dataclass, field
from typing import Callable, Optional

from .planner import ImportPlan

__all__ = ["ExecutionResult", "CraneExecutor", "parse_command"]


@dataclass
class ExecutionResult:
    """單笔命令的執行結果。"""

    command: str
    returncode: int
    ok: bool
    stdout: str = ""
    stderr: str = ""


def parse_command(command: str) -> tuple[dict[str, str], list[str]]:
    """把命令字串拆成（環境變數前綴，argv）。

    ``SSL_CERT_FILE=/path/ca.pem crane pull ...`` →
    ``({"SSL_CERT_FILE": "/path/ca.pem"}, ["crane", "pull", ...])``。
    開頭連續的 ``VAR=value`` token 皆視為環境變數。
    """
    tokens = shlex.split(command)
    env: dict[str, str] = {}
    idx = 0
    while idx < len(tokens) and "=" in tokens[idx] and not tokens[idx].startswith("-"):
        key, _, value = tokens[idx].partition("=")
        env[key] = value
        idx += 1
    return env, tokens[idx:]


class CraneExecutor:
    """執行 crane 命令；``runner`` 注入式（默認 ``subprocess.run``）。

    runner 簽名：``runner(argv, env=..., capture_output=..., text=...,
    timeout=...) -> CompletedProcess-like``（需有 returncode/stdout/stderr）。
    """

    def __init__(self, runner: Optional[Callable] = None,
                 base_env: Optional[dict[str, str]] = None,
                 timeout: int = 600):
        self._runner = runner or subprocess.run
        self._base_env = dict(base_env or {})
        self.timeout = timeout

    def run(self, command: str) -> ExecutionResult:
        env_over, argv = parse_command(command)
        if not argv:
            raise ValueError("命令字串為空")
        env = {**os.environ, **self._base_env, **env_over}
        proc = self._runner(argv, env=env, capture_output=True, text=True,
                            timeout=self.timeout)
        return ExecutionResult(
            command=command,
            returncode=proc.returncode,
            ok=proc.returncode == 0,
            stdout=proc.stdout or "",
            stderr=proc.stderr or "",
        )

    def run_plan(self, plan: ImportPlan,
                 fail_fast: bool = True) -> list[ExecutionResult]:
        """依序執行 plan.commands；``fail_fast`` 時遇錯即停。"""
        results: list[ExecutionResult] = []
        for command in plan.commands:
            result = self.run(command)
            results.append(result)
            if fail_fast and not result.ok:
                break
        return results