#!/usr/bin/env python3
"""importer Kata Job 実行腳本（WORKPKG-JA，任務 1.36a）。

流程（與 docs/WORKPKG-DE.md 的本地実跑等價，但跑在 Kata microVM 內）：
1. ImportRequest（公開映像 redis:7-alpine 平台 digest、無租戶）；
2. ImportPlanner.plan() → crane 命令（含 SSRF 守衛 validate_source_public）；
3. CraneExecutor.run() 実跑 crane pull 到 /work/mirror-public/<digest>（tarball）；
4. 驗證 tarball 存在且 size>0；
5. 同 digest 第二次 plan → 去重（回傳 None）。

所有輸出以 JSON 印到 stdout（Job 收集點）。
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, "/opt/importer")
from image_importer.executor import CraneExecutor  # noqa: E402
from image_importer.models import ImportRequest  # noqa: E402
from image_importer.paths import target_path  # noqa: E402
from image_importer.planner import ImportPlanner  # noqa: E402

SOURCE = "docker.io/library/redis"
DIGEST = "sha256:e4ee3e03ce8f75471f40937a7c6b2b0e500390b6812fcdf5cb32c01295ded446"
PLATFORM = "linux/amd64"
WORK_ROOT = "/work"


def main() -> None:
    out: dict = {"source": SOURCE, "digest": DIGEST, "platform": PLATFORM}

    request = ImportRequest(source=SOURCE, digest=DIGEST, tenant=None,
                            platform=PLATFORM, note="WORKPKG-JA kata job")
    planner = ImportPlanner()
    command = planner.plan(request)
    out["crane_command"] = command

    rel = target_path(DIGEST, None)  # mirror-public/<digest>（相對工作根）
    target = os.path.join(WORK_ROOT, rel)
    os.makedirs(os.path.dirname(target), exist_ok=True)  # crane pull 不自建父目錄
    out["target"] = target
    os.chdir(WORK_ROOT)  # planner 命令带相對路徑目標，需在工作根執行

    executor = CraneExecutor(timeout=600)
    result = executor.run(command)
    out["returncode"] = result.returncode
    out["ok"] = result.ok
    out["stderr_tail"] = (result.stderr or "").strip()[-500:]

    size = os.path.getsize(target) if os.path.isfile(target) else 0
    out["tarball_size"] = size
    if size > 0:
        with open(target, "rb") as fh:
            fh.seek(257)
            # 驗證是合法 tar（tar 檔第 257 偏移處有 "ustar" magic）
            out["ustar_magic"] = fh.read(5).decode("ascii", "replace")

    dup = planner.plan(request)  # 同 digest 去重
    out["dedup_second_plan"] = dup  # 預期 None

    ok = result.ok and size > 0 and dup is None
    out["overall"] = "PASS" if ok else "FAIL"
    print(json.dumps(out, indent=2, ensure_ascii=False))
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
