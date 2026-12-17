#!/usr/bin/env python3
"""任務 1.64 配套腳本：對 fixtures/*.yaml 逐一執行 normalizer，
把 config_json 輸出到 compose-converter/testdata/compat/<name>.json，
並寫 summary.json（missing_vars 等），供 Go 端 table-driven test 使用。

用法：
    cd hwyuan-operators/compose-normalizer
    python3 scripts/run_compat_fixtures.py

需求：本機 docker compose v2（SubprocessComposeRunner）。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent  # compose-normalizer/
FIXTURES = HERE / "fixtures"
OUT = HERE.parent / "compose-converter" / "testdata" / "compat"


def main() -> int:
    sys.path.insert(0, str(HERE))
    from compose_normalizer import normalize, SubprocessComposeRunner  # type: ignore

    OUT.mkdir(parents=True, exist_ok=True)
    summary = {"fixtures": {}, "errors": {}}
    runner = SubprocessComposeRunner()

    for path in sorted(FIXTURES.glob("*.yaml")):
        name = path.stem
        try:
            res = normalize(
                compose_text=path.read_text(encoding="utf-8"),
                env_text="",
                runner=runner,
            )
        except Exception as exc:  # NormalizeError 或其他
            summary["errors"][name] = f"{type(exc).__name__}: {exc}"
            continue
        # config_json 已是 dict（勿再 json.loads）
        (OUT / f"{name}.json").write_text(
            json.dumps(res.config_json, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        summary["fixtures"][name] = {
            "services": sorted((res.config_json.get("services") or {}).keys()),
            "missing_vars": res.missing_vars,
        }

    (OUT / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    ok = len(summary["fixtures"])
    total = ok + len(summary["errors"])
    print(f"normalizer: {ok}/{total} fixtures OK")
    for name, err in summary["errors"].items():
        print(f"  ERROR {name}: {err}")
    for name, info in sorted(summary["fixtures"].items()):
        print(f"  {name}: services={info['services']} missing_vars={info['missing_vars']}")
    return 0 if not summary["errors"] else 1


if __name__ == "__main__":
    raise SystemExit(main())