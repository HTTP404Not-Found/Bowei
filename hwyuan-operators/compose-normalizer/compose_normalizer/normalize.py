"""compose-normalizer 主流程（任務 1.56）。

管線：
1. 大小上限檢查（compose ≤256 KiB、.env、專案壓縮檔 ≤10 MiB）
2. 若給專案壓縮檔 → 安全解壓（safe_extract）
3. YAML 安全載入（alias 展開上限）
4. 遠端 include／extends 偵測並拒絕
5. 呼叫 `docker compose config --format json`（Runner 介面，可注入 mock）
6. 掃描 compose 文本中的 `${VAR}`／`${VAR:-default}`／`${VAR:?err}`，
   對 .env 與環境變數比對，缺少的變數列成清單回傳
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol

from .limits import Limits
from .safe_extract import safe_extract
from .yaml_safe import safe_load_compose


class NormalizeError(Exception):
    """正規化失敗（大小超限、不安全內容、遠端引用、config 失敗等）。"""


# ---------------------------------------------------------------------------
# 遠端 include／extends 偵測
# ---------------------------------------------------------------------------

_URL_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.\-]*://")


def _is_remote_ref(value: str) -> bool:
    """判斷引用是否為遠端來源（任何 URI scheme，或 git:: 前綴）。"""
    if not value:
        return False
    if value.startswith("git::"):
        return True
    return bool(_URL_RE.match(value.strip()))


def find_remote_refs(doc: dict) -> list[str]:
    """回傳 compose 文件中所有遠端 include／extends 引用的字串清單。"""
    remote: list[str] = []

    # top-level include：字串、映射、或映射列表
    include = doc.get("include")
    entries: list = []
    if isinstance(include, str):
        entries = [include]
    elif isinstance(include, dict):
        entries = [include]
    elif isinstance(include, list):
        entries = include
    for entry in entries:
        if isinstance(entry, str):
            if _is_remote_ref(entry):
                remote.append(f"include: {entry}")
        elif isinstance(entry, dict):
            for key in ("path", "url"):
                value = entry.get(key)
                if isinstance(value, str) and _is_remote_ref(value):
                    remote.append(f"include: {value}")

    # 各服務 extends.file
    services = doc.get("services")
    if isinstance(services, dict):
        for name, svc in services.items():
            if not isinstance(svc, dict):
                continue
            extends = svc.get("extends")
            if isinstance(extends, dict):
                value = extends.get("file")
                if isinstance(value, str) and _is_remote_ref(value):
                    remote.append(f"extends({name}): {value}")
            elif isinstance(extends, str) and _is_remote_ref(extends):
                remote.append(f"extends({name}): {extends}")

    return remote


# ---------------------------------------------------------------------------
# 變數缺失掃描
# ---------------------------------------------------------------------------

# ${VAR}、${VAR:-default}、${VAR-default}、${VAR:?err}、${VAR?err}
_VAR_RE = re.compile(
    r"""\$\{
        (?P<name>[A-Za-z_][A-Za-z0-9_]*)
        (?P<op>
            :-|:=|\?\?|-|\?|:
        )?
        (?P<rest>[^}]*)
    \}""",
    re.VERBOSE,
)


@dataclass
class VariableRef:
    name: str
    has_default: bool  # True 時缺少不算「缺失」（有預設值可用）
    required: bool     # True 時缺少必須報錯（:\/? 語法）


def scan_variables(compose_text: str) -> list[VariableRef]:
    """掃描 compose 文本中的變數引用（去重、保留出現順序）。"""
    seen: dict[str, VariableRef] = {}
    for match in _VAR_RE.finditer(compose_text):
        name = match.group("name")
        op = match.group("op")
        has_default = op in (":-", "-")
        required = op in (":?", "?", "??")
        if name not in seen:
            seen[name] = VariableRef(name=name, has_default=has_default, required=required)
    return list(seen.values())


def parse_env_file(text: str) -> dict[str, str]:
    """解析 .env 文本（KEY=VALUE、export KEY=VALUE、# 註解、空行）。"""
    env: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            env[key] = value
    return env


def missing_variables(
    compose_text: str,
    env: dict[str, str],
    environment: dict[str, str] | None = None,
) -> list[str]:
    """回傳缺少值的變數清單。

    有預設值（${VAR:-x}）者不算缺少；${VAR:?err} 無值時算缺少。
    比對順序：传入的 environment（程序環境）→ env（.env 檔）。
    """
    environment = environment if environment is not None else os.environ
    missing: list[str] = []
    for ref in scan_variables(compose_text):
        if ref.name in environment or ref.name in env:
            continue
        if ref.has_default:
            continue
        missing.append(ref.name)
    return missing


# ---------------------------------------------------------------------------
# x- 擴充欄位保留（J-1 修復）
# ---------------------------------------------------------------------------


def restore_extensions(doc: dict, config_json: dict) -> dict:
    """把原始 compose 的 x- 擴充欄位補回 docker compose config 的輸出（原地修改）。

    背景（J-1／WORKPKG-J 未解決第 5 點、WORKPKG-AQ 第 6 點）：
    實測 docker compose v2.40.3 `config --format json` 會丟棄「服務層級」的
    x- 擴充欄位（top-level x- 則保留），導致下游 compose-converter 收不到
    服務上的 x-hwyuan（plan/subdomain 等「已對應」條目消失）。

    修法：原始 compose 文件在管線第 3 步已安全載入（doc），此處把 doc 中
    服務層級的 x-* 鍵補回 config_json 對應服務（僅補缺，不覆蓋 config 輸出
    已有的值）。top-level x-* 因 docker compose config 已保留，不需處理。

    限制【不確定】：若 compose 使用 include／extends 合併出原始檔中不存在的
    服務，該服務的 x- 欄位無法由此函數還原（需上游提供合併後原始檔）。
    """
    services_in = doc.get("services")
    services_out = config_json.get("services")
    if not isinstance(services_in, dict) or not isinstance(services_out, dict):
        return config_json
    for name, svc in services_in.items():
        if not isinstance(svc, dict):
            continue
        target = services_out.get(name)
        if not isinstance(target, dict):
            continue
        for key, value in svc.items():
            if isinstance(key, str) and key.startswith("x-") and key not in target:
                target[key] = value
    return config_json


# ---------------------------------------------------------------------------
# docker compose config 執行介面
# ---------------------------------------------------------------------------


class ComposeRunner(Protocol):
    """執行 `docker compose config --format json` 的介面（可注入 mock）。"""

    def __call__(
        self,
        workdir: Path,
        files: list[Path],
        env: dict[str, str],
        timeout: float,
    ) -> str: ...


class SubprocessComposeRunner:
    """實際呼叫 docker compose 子行程的 Runner。"""

    def __call__(
        self,
        workdir: Path,
        files: list[Path],
        env: dict[str, str],
        timeout: float,
    ) -> str:
        cmd = ["docker", "compose"]
        for f in files:
            cmd += ["-f", str(f)]
        cmd += ["config", "--format", "json"]
        run_env = {**os.environ, **env}
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(workdir),
                env=run_env,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise NormalizeError(
                f"docker compose config 執行超過時間上限 {timeout} 秒"
            ) from exc
        if proc.returncode != 0:
            raise NormalizeError(
                f"docker compose config 失敗（rc={proc.returncode}）：{proc.stderr.strip()[:500]}"
            )
        return proc.stdout


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


@dataclass
class NormalizeResult:
    config_json: dict            # docker compose config 的解析結果
    missing_vars: list[str]      # 缺少值的變數清單
    env: dict[str, str]          # 實際使用的 .env 內容
    remote_refs_rejected: bool = False


COMPOSE_FILENAMES = ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml")


def normalize(
    compose_text: str | None = None,
    env_text: str | None = None,
    project_archive: bytes | None = None,
    limits: Limits = Limits(),
    runner: ComposeRunner | None = None,
    environment: dict[str, str] | None = None,
    workdir: Path | None = None,
) -> NormalizeResult:
    """執行完整正規化管線，回傳 NormalizeResult。

    輸入三选一（至少一種）：
    - compose_text：直接給 compose 內容
    - project_archive：專案 ZIP（會先安全解壓再找 compose 檔）
    - env_text：.env 內容（可獨立提供）

    runner 預設為 SubprocessComposeRunner（實際呼叫 docker）；測試可注入 mock。
    """
    if compose_text is None and project_archive is None:
        raise NormalizeError("必須提供 compose_text 或 project_archive 其中一個")

    runner = runner if runner is not None else SubprocessComposeRunner()

    # 1. 大小上限
    if compose_text is not None:
        limits.check_size("compose", compose_text, limits.compose_max_bytes)
    if env_text is not None:
        limits.check_size(".env", env_text, limits.env_file_max_bytes)
    if project_archive is not None:
        limits.check_size("專案壓縮檔", project_archive, limits.project_archive_max_bytes)

    # 2. 解壓（若有壓縮檔）
    compose_file: Path | None = None
    env_from_archive: dict[str, str] = {}
    if project_archive is not None:
        import tempfile

        tmpdir = Path(tempfile.mkdtemp(prefix="compose-normalizer-"))
        safe_extract(project_archive, tmpdir, limits)
        for name in COMPOSE_FILENAMES:
            candidate = tmpdir / name
            if candidate.exists():
                compose_file = candidate
                break
        if compose_file is None:
            # 找任何 yml/yaml
            for candidate in sorted(tmpdir.rglob("*.y*ml")):
                compose_file = candidate
                break
        if compose_file is None:
            raise NormalizeError("專案壓縮檔中找不到 compose 檔（*.yml／*.yaml）")
        env_candidate = tmpdir / ".env"
        if env_candidate.exists():
            env_text = env_candidate.read_text(encoding="utf-8")

    if compose_text is None:
        compose_text = compose_file.read_text(encoding="utf-8")

    # 3. YAML 安全載入（alias 展開上限）
    doc = safe_load_compose(compose_text, limits)

    # 4. 遠端 include／extends 拒絕
    remote = find_remote_refs(doc)
    if remote:
        raise NormalizeError("拒絕遠端 include／extends 引用：" + "; ".join(remote))

    # 5. 變數缺失清單
    env = parse_env_file(env_text) if env_text else {}
    missing = missing_variables(compose_text, env, environment)

    # 6. docker compose config --format json
    if workdir is None:
        import tempfile

        workdir = Path(tempfile.mkdtemp(prefix="compose-normalizer-run-"))
    if compose_file is None:
        # 只有文字內容：寫成 docker-compose.yml 供 docker compose 讀取
        compose_file = workdir / "docker-compose.yml"
        compose_file.write_text(compose_text, encoding="utf-8")
        if env:
            (workdir / ".env").write_text(
                "\n".join(f"{k}={v}" for k, v in env.items()) + "\n", encoding="utf-8"
            )
    files = [compose_file]
    raw = runner(workdir, files, env, limits.compose_config_timeout_seconds)
    try:
        config_json = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise NormalizeError(f"docker compose config 輸出不是有效 JSON：{exc}") from exc

    # 7. J-1：docker compose config 會丟棄服務層級 x- 擴充欄位，從原始 doc 補回
    restore_extensions(doc, config_json)

    return NormalizeResult(
        config_json=config_json,
        missing_vars=missing,
        env=env,
        remote_refs_rejected=bool(remote),
    )
