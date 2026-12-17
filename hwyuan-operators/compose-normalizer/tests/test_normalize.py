"""任務 1.56 compose-normalizer 單元測試。

涵蓋 DoD 每一條：
- compose ≤256 KiB、專案壓縮檔 ≤10 MiB 大小上限
- 解壓拒絕絕對路徑、`..`、符號連結；檔案數與大小上限
- YAML 別名展開上限（billion laughs）
- 遠端 include／extends 拒絕
- `docker compose config --format json` 介面（mock，無真實網路呼叫）
- 缺少變數列成清單回傳
"""

from __future__ import annotations

import io
import stat
import zipfile
from pathlib import Path

import pytest

from compose_normalizer import (
    Limits,
    NormalizeError,
    YamlUnsafeError,
    UnsafeArchiveError,
    find_remote_refs,
    missing_variables,
    normalize,
    parse_env_file,
    restore_extensions,
    safe_extract,
    safe_load_compose,
    scan_variables,
)


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------


def make_zip(entries: dict[str, bytes | str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in entries.items():
            if isinstance(data, str):
                data = data.encode("utf-8")
            zf.writestr(name, data)
    return buf.getvalue()


def make_symlink_zip(link_name: str, target: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        info = zipfile.ZipInfo(link_name)
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(info, target)
    return buf.getvalue()


class MockRunner:
    """記錄呼叫參數並回傳固定 JSON 的 mock runner。"""

    def __init__(self, output: str = '{"services": {"web": {"image": "nginx"}}}'):
        self.output = output
        self.calls: list[tuple] = []

    def __call__(self, workdir, files, env, timeout):
        self.calls.append((workdir, files, env, timeout))
        return self.output


COMPOSE_OK = """\
services:
  web:
    image: nginx
    ports:
      - "${WEB_PORT:-8080}:80"
"""


# ---------------------------------------------------------------------------
# 1. 大小上限
# ---------------------------------------------------------------------------


def test_compose_over_256kib_rejected():
    big = "services:\n  web:\n    image: nginx\n" + "# " + "x" * (256 * 1024)
    with pytest.raises(ValueError, match="262144"):
        normalize(compose_text=big, runner=MockRunner())


def test_compose_exactly_256kib_ok():
    body = "services:\n  web:\n    image: nginx\n"
    pad = 256 * 1024 - len(body.encode())
    text = body + "#" + " " * (pad - 1)
    assert len(text.encode()) == 256 * 1024
    result = normalize(compose_text=text, runner=MockRunner())
    assert result.config_json["services"]["web"]["image"] == "nginx"


def test_project_archive_over_10mib_rejected():
    # ZIP 壓縮後可能小於 10 MiB，因此直接用未壓縮的假位元組測試上限檢查本身
    with pytest.raises(ValueError, match="10485760"):
        normalize(project_archive=b"\x00" * (10 * 1024 * 1024 + 1), runner=MockRunner())


def test_env_file_over_limit_rejected():
    limits = Limits(env_file_max_bytes=100)
    with pytest.raises(ValueError):
        normalize(compose_text=COMPOSE_OK, env_text="A=1\n" * 100, limits=limits, runner=MockRunner())


# ---------------------------------------------------------------------------
# 2. 安全解壓
# ---------------------------------------------------------------------------


def test_extract_rejects_absolute_path(tmp_path):
    archive = make_zip({"/etc/passwd": "hacked"})
    with pytest.raises(UnsafeArchiveError, match="絕對路徑"):
        safe_extract(archive, tmp_path, Limits())
    assert list(tmp_path.iterdir()) == []  # 未寫入任何檔案


def test_extract_rejects_dotdot(tmp_path):
    archive = make_zip({"../escape.txt": "bad"})
    with pytest.raises(UnsafeArchiveError, match="路徑遍歷"):
        safe_extract(archive, tmp_path, Limits())
    archive2 = make_zip({"a/../../escape.txt": "bad"})
    with pytest.raises(UnsafeArchiveError, match="路徑遍歷"):
        safe_extract(archive2, tmp_path, Limits())


def test_extract_rejects_symlink(tmp_path):
    archive = make_symlink_zip("link", "/etc/passwd")
    with pytest.raises(UnsafeArchiveError, match="符號連結"):
        safe_extract(archive, tmp_path, Limits())
    assert list(tmp_path.iterdir()) == []


def test_extract_rejects_too_many_files(tmp_path):
    entries = {f"f{i}.txt": "x" for i in range(300)}
    with pytest.raises(UnsafeArchiveError, match="檔案數"):
        safe_extract(make_zip(entries), tmp_path, Limits(max_extract_files=256))


def test_extract_rejects_zip_bomb(tmp_path):
    # 宣稱 uncompressed 總大小超過上限
    entries = {f"f{i}.txt": "x" * 4096 for i in range(20)}
    with pytest.raises(UnsafeArchiveError, match="解壓後總大小"):
        safe_extract(make_zip(entries), tmp_path, Limits(max_uncompressed_bytes=64 * 1024))


def test_extract_safe_file_written(tmp_path):
    written = safe_extract(make_zip({"docker-compose.yml": COMPOSE_OK}), tmp_path, Limits())
    assert len(written) == 1
    assert written[0].name == "docker-compose.yml"
    assert written[0].read_text() == COMPOSE_OK


# ---------------------------------------------------------------------------
# 3. YAML 安全載入與 alias 展開上限
# ---------------------------------------------------------------------------


def test_yaml_alias_expansion_bomb_rejected():
    # billion laughs：壓縮態很小，展開態節點數爆炸
    bomb = """\
a: &a ["x","x","x","x","x","x","x","x","x","x"]
b: &b [*a,*a,*a,*a,*a,*a,*a,*a,*a,*a]
c: &c [*b,*b,*b,*b,*b,*b,*b,*b,*b,*b]
d: &d [*c,*c,*c,*c,*c,*c,*c,*c,*c,*c]
e: &e [*d,*d,*d,*d,*d,*d,*d,*d,*d,*d]
"""
    with pytest.raises(YamlUnsafeError, match="別名展開"):
        safe_load_compose(bomb, Limits(max_alias_expansion=50_000))


def test_yaml_normal_aliases_ok():
    text = """\
x: &base
  image: nginx
services:
  web: *base
  api: *base
"""
    doc = safe_load_compose(text, Limits())
    assert doc["services"]["web"]["image"] == "nginx"
    assert doc["services"]["api"]["image"] == "nginx"


def test_yaml_rejects_non_mapping():
    with pytest.raises(YamlUnsafeError, match="映射"):
        safe_load_compose("- a\n- b\n", Limits())


# ---------------------------------------------------------------------------
# 4. 遠端 include／extends 拒絕
# ---------------------------------------------------------------------------


def test_remote_include_rejected():
    doc = {
        "include": [{"path": "https://example.com/remote.yml"}],
        "services": {"web": {"image": "nginx"}},
    }
    refs = find_remote_refs(doc)
    assert refs == ["include: https://example.com/remote.yml"]
    with pytest.raises(NormalizeError, match="遠端"):
        normalize(compose_text=_doc_to_yaml(doc), runner=MockRunner())


def test_remote_include_git_prefix_rejected():
    doc = {"include": ["git::https://example.com/repo//compose.yml"]}
    assert find_remote_refs(doc)


def test_remote_extends_rejected():
    text = """\
services:
  web:
    extends:
      file: https://example.com/base.yml
      service: base
"""
    with pytest.raises(NormalizeError, match="遠端"):
        normalize(compose_text=text, runner=MockRunner())


def test_local_include_and_extends_ok():
    doc = {
        "include": [{"path": "./shared.yml"}],
        "services": {"web": {"image": "nginx", "extends": {"file": "base.yml", "service": "b"}}},
    }
    assert find_remote_refs(doc) == []


# ---------------------------------------------------------------------------
# 5. docker compose config 介面（mock）
# ---------------------------------------------------------------------------


def test_normalize_calls_runner_with_expected_args(tmp_path):
    runner = MockRunner('{"services": {"web": {"image": "nginx"}}}')
    result = normalize(
        compose_text=COMPOSE_OK, runner=runner, workdir=tmp_path,
        environment={},
    )
    assert len(runner.calls) == 1
    workdir, files, env, timeout = runner.calls[0]
    assert workdir == tmp_path
    assert timeout == Limits().compose_config_timeout_seconds
    assert result.config_json["services"]["web"]["image"] == "nginx"


def test_normalize_runner_timeout_becomes_normalize_error(tmp_path, monkeypatch):
    import subprocess

    from compose_normalizer.normalize import SubprocessComposeRunner

    def fake_run(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="docker compose config", timeout=kwargs.get("timeout"))

    monkeypatch.setattr(subprocess, "run", fake_run)
    runner = SubprocessComposeRunner()
    with pytest.raises(NormalizeError, match="超過時間上限"):
        normalize(
            compose_text=COMPOSE_OK,
            runner=runner,
            limits=Limits(compose_config_timeout_seconds=0.1),
            workdir=tmp_path,
            environment={},
        )


def test_normalize_runner_nonzero_exit():
    class FailRunner:
        def __call__(self, workdir, files, env, timeout):
            raise NormalizeError("docker compose config 失敗（rc=1）：boom")

    with pytest.raises(NormalizeError, match="失敗"):
        normalize(compose_text=COMPOSE_OK, runner=FailRunner(), environment={})


def test_normalize_invalid_json_output():
    class BadJsonRunner:
        def __call__(self, workdir, files, env, timeout):
            return "not json"

    with pytest.raises(NormalizeError, match="JSON"):
        normalize(compose_text=COMPOSE_OK, runner=BadJsonRunner(), environment={})


# ---------------------------------------------------------------------------
# 6. 缺少變數清單
# ---------------------------------------------------------------------------


def test_missing_variables_listed():
    text = """\
services:
  web:
    image: nginx
    ports:
      - "${WEB_PORT}:80"
      - "${DB_URL:?db required}:5432"
      - "${CACHE:-mem}:6379"
"""
    refs = scan_variables(text)
    names = [r.name for r in refs]
    assert names == ["WEB_PORT", "DB_URL", "CACHE"]
    missing = missing_variables(text, env={"DB_URL": "postgres://x"}, environment={})
    assert missing == ["WEB_PORT"]  # DB_URL 有值、CACHE 有預設值


def test_missing_variables_from_env_file_and_process_env():
    text = 'services:\n  a:\n    image: ${IMAGE}\n    environment:\n      - K=${SECRET}\n'
    env = parse_env_file("IMAGE=nginx\nexport SECRET=\"s3cr3t\"\n# comment\n")
    assert env == {"IMAGE": "nginx", "SECRET": "s3cr3t"}
    missing = missing_variables(text, env=env, environment={"PATH": "/bin"})
    assert missing == []


def test_missing_variables_in_result():
    text = """\
services:
  web:
    image: nginx
    environment:
      - TOKEN=${APP_TOKEN}
"""
    result = normalize(compose_text=text, env_text=None, runner=MockRunner(), environment={})
    assert result.missing_vars == ["APP_TOKEN"]


# ---------------------------------------------------------------------------
# 7. 端到端（壓縮檔 → 正規化）
# ---------------------------------------------------------------------------


def test_normalize_from_project_archive(tmp_path):
    archive = make_zip({
        "docker-compose.yml": 'services:\n  web:\n    image: nginx\n    environment:\n      - T=${TOKEN}\n',
        ".env": "TOKEN=abc\n",
    })
    result = normalize(project_archive=archive, runner=MockRunner(), environment={})
    assert result.missing_vars == []
    assert result.env == {"TOKEN": "abc"}


def test_normalize_requires_one_input():
    with pytest.raises(NormalizeError, match="必須提供"):
        normalize(runner=MockRunner())


# ---------------------------------------------------------------------------
# 8. J-1：x- 擴充欄位保留（docker compose config 丟棄服務層級 x-*）
# ---------------------------------------------------------------------------


def test_restore_extensions_backfills_service_level_x_fields():
    doc = {
        "services": {
            "web": {
                "image": "nginx",
                "x-hwyuan": {"plan": "starter", "subdomain": "blog-demo"},
            }
        }
    }
    # 模擬 docker compose config 輸出：服務層級 x- 已被上游丟棄
    config_json = {"services": {"web": {"image": "nginx"}}}
    restore_extensions(doc, config_json)
    assert config_json["services"]["web"]["x-hwyuan"] == {
        "plan": "starter",
        "subdomain": "blog-demo",
    }


def test_restore_extensions_does_not_overwrite_existing():
    doc = {"services": {"web": {"x-hwyuan": {"plan": "starter"}}}}
    config_json = {"services": {"web": {"x-hwyuan": {"plan": "upstream-wins"}}}}
    restore_extensions(doc, config_json)
    assert config_json["services"]["web"]["x-hwyuan"] == {"plan": "upstream-wins"}


def test_restore_extensions_ignores_non_x_and_missing_services():
    doc = {"services": {"web": {"image": "nginx", "custom": 1}}}
    config_json = {"services": {"other": {"image": "busybox"}}}
    restore_extensions(doc, config_json)
    assert config_json["services"]["other"] == {"image": "busybox"}
    assert "web" not in config_json["services"]


def test_normalize_preserves_x_hwyuan_end_to_end():
    """J-1 回歸：mock runner 重現 docker compose config 丟棄服務層級 x- 的行為，
    normalize() 應從原始 doc 補回，使下游 converter 收得到 x-hwyuan。"""
    compose = """\
services:
  web:
    image: nginx
    x-hwyuan:
      plan: starter
      subdomain: blog-demo
"""
    # mock 上游行為：config json 不含服務層級 x-hwyuan（實測 v2.40.3 會丟棄）
    runner = MockRunner(output='{"services": {"web": {"image": "nginx"}}}')
    result = normalize(compose_text=compose, runner=runner, environment={})
    assert result.config_json["services"]["web"]["x-hwyuan"] == {
        "plan": "starter",
        "subdomain": "blog-demo",
    }


# ---------------------------------------------------------------------------
# 輔助
# ---------------------------------------------------------------------------


def _doc_to_yaml(doc: dict) -> str:
    import yaml

    return yaml.safe_dump(doc, allow_unicode=True)
