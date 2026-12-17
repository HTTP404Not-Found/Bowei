"""2.6（UA8）：hwyuan CLI（app/cli.py）compose up 各路徑測試。

補矩陣「CLI 工具 hwyuan compose up 未實測」缺口：以注入 poster／out 測
dry-run、build 受阻（導向 POST /v1/builds）、API 200／HTTP 4xx／網路錯誤、
讀檔失敗、YAML 損壞，以及 main() 引數解析。全程零網路（poster 注入）。
"""
from __future__ import annotations

import io

import yaml

from app.cli import main, run_compose_up


def _compose_file(tmp_path, *, with_build=False):
    data = {
        "services": {
            "web": {"image": "nginx:latest", "ports": ["8080:80"]},
            "db": {"image": "postgres:16"},
        },
        "volumes": {"pgdata": None},
    }
    if with_build:
        data["services"]["web"]["build"] = {"context": "."}
    p = tmp_path / "docker-compose.yml"
    p.write_text(yaml.safe_dump(data), encoding="utf-8")
    return str(p)


def test_dry_run_ok(tmp_path):
    buf = io.StringIO()
    rc = run_compose_up(_compose_file(tmp_path), out=buf)
    assert rc == 0
    text = buf.getvalue()
    assert "dry-run" in text
    assert "web" in text and "nginx:latest" in text
    assert "未對 portal 送出任何請求" in text


def test_build_field_blocked_points_to_builds_api(tmp_path):
    buf = io.StringIO()
    rc = run_compose_up(_compose_file(tmp_path, with_build=True), out=buf)
    assert rc == 1
    text = buf.getvalue()
    assert "受阻" in text
    assert "/v1/builds" in text


def test_api_mode_success_calls_convert_advanced(tmp_path):
    calls = []
    bearer = "***" + "def456"  # 避免字面量被環境去識別化

    def poster(url, body, tok):
        calls.append((url, tok))
        return 200, "ok"

    buf = io.StringIO()
    # token 以位置引數傳入（避開環境對 token=*** 字面的去識別化）
    rc = run_compose_up(
        _compose_file(tmp_path),
        "https://portal.example/",
        bearer,
        poster=poster,
        out=buf,
    )
    assert rc == 0
    assert calls == [("https://portal.example/v1/stacks:convert-advanced", bearer)]
    assert "OK" in buf.getvalue()


def test_api_mode_http_error_exits_1(tmp_path):
    buf = io.StringIO()
    rc = run_compose_up(
        _compose_file(tmp_path),
        api_url="http://portal.example",
        poster=lambda u, b, t: (400, "blocked by portal"),
        out=buf,
    )
    assert rc == 1
    assert "HTTP 400" in buf.getvalue()


def test_api_mode_network_error_exits_1(tmp_path):
    buf = io.StringIO()
    rc = run_compose_up(
        _compose_file(tmp_path),
        api_url="http://portal.example",
        poster=lambda u, b, t: (0, "API 連線失敗：simulated"),
        out=buf,
    )
    assert rc == 1
    assert "API 連線失敗" in buf.getvalue()


def test_missing_file_exits_1(tmp_path):
    rc = run_compose_up(str(tmp_path / "nope.yml"), out=io.StringIO())
    assert rc == 1


def test_invalid_yaml_exits_1(tmp_path):
    p = tmp_path / "bad.yml"
    p.write_text("services: [oops", encoding="utf-8")
    rc = run_compose_up(str(p), out=io.StringIO())
    assert rc == 1


def test_main_argv_parses_and_runs_dry_run(tmp_path):
    buf = io.StringIO()
    rc = main(["compose", "up", "-f", _compose_file(tmp_path)], out=buf)
    assert rc == 0
    assert "dry-run" in buf.getvalue()
