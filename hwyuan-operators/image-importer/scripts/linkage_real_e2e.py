#!/usr/bin/env python3
"""任務 1.57↔1.36 聯動真測 E2E（工作包 UA6，2026-12-17）。

流程（全部真執行，無 mock）：
1. 讀 compose-converter 的 fixture `testdata/demo-stack.json`（任務 1.57 輸入）。
2. 抽出 services.*.image（nginx:1.27、postgres:16）並正規化為 registry 引用。
3. 用真 gcrane 解析每个 image 的真实 manifest digest。
4. 以真 digest 构造 ImportRequest → ImportPlanner.plan_many() 產生 crane 命令
   （任務 1.36a 規劃器，含 SSRF 守衛與 mirror-public/ 路徑規則）。
5. CraneExecutor 用真 runner（subprocess＋crane→gcrane shim）实际 pull 到
   mirror-public/<digest>，驗證產物存在且非空。

用法：
    python3 scripts/linkage_real_e2e.py
環境：
    需要網路（docker.io）與 /home/ubuntu/go/bin/gcrane、
    crane shim：~/.hermes/profiles/mian/cache/scratch/ua6bin/crane。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)  # image-importer/
sys.path.insert(0, ROOT)

from image_importer.executor import CraneExecutor  # noqa: E402
from image_importer.models import ImportRequest  # noqa: E402
from image_importer.planner import ImportPlanner  # noqa: E402

GCRANE = "/home/ubuntu/go/bin/gcrane"
SHIM_DIR = os.path.expanduser("~/.hermes/profiles/mian/cache/scratch/ua6bin")
STACK = os.path.normpath(
    os.path.join(ROOT, "..", "compose-converter", "testdata", "demo-stack.json"))
WORKDIR = os.path.join(
    os.environ.get("UA6_WORK", "/tmp/ua6-work"), "linkage-e2e")


def normalize_image(image: str) -> str:
    """把 compose 的短引用補成正規 registry 引用（docker.io 官方鏡像）。"""
    if "/" not in image:
        return f"docker.io/library/{image}"
    return image


def split_reference(ref: str) -> tuple[str, str]:
    """nginx:1.27 → (docker.io/library/nginx, 1.27)；回傳（repository, tag）。"""
    repo, _, tag = ref.rpartition(":")
    if not repo:
        repo, tag = ref, "latest"
    return repo, tag


def resolve_digest(ref: str) -> str:
    proc = subprocess.run([GCRANE, "digest", ref],
                          capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise RuntimeError(f"gcrane digest {ref} 失敗：{proc.stderr.strip()}")
    return proc.stdout.strip()


def main() -> int:
    os.makedirs(os.path.join(WORKDIR, "mirror-public"), exist_ok=True)

    with open(STACK, encoding="utf-8") as fh:
        stack = json.load(fh)
    images = [svc["image"] for svc in stack["services"].values()
              if svc.get("image")]
    print(f"[1] demo-stack.json 抽出映像：{images}")

    requests: list[ImportRequest] = []
    for image in images:
        full = normalize_image(image)
        repo, tag = split_reference(full)
        digest = resolve_digest(f"{repo}:{tag}")
        print(f"[2] 真 digest 解析：{full} → {digest}")
        requests.append(ImportRequest(
            source=repo, digest=digest, tenant=None,
            platform="linux/amd64",
            note=f"UA6 1.57↔1.36 聯動（{image}）"))

    planner = ImportPlanner()
    plan = planner.plan_many(requests)
    print(f"[3] ImportPlanner 規劃：{len(plan.commands)} 條命令、"
          f"去重跳过 {len(plan.skipped)} 筆")
    for cmd in plan.commands:
        print(f"    {cmd}")
    assert len(plan.commands) == len(requests), "每個映像各一筆命令"

    # 真執行：runner 注入 cwd；PATH 前置 crane→gcrane shim。
    def runner(argv, **kw):
        return subprocess.run(argv, cwd=WORKDIR, **kw)

    executor = CraneExecutor(
        runner=runner,
        base_env={"PATH": f"{SHIM_DIR}:{os.environ.get('PATH', '')}"},
        timeout=600,
    )
    results = executor.run_plan(plan, fail_fast=True)
    print(f"[4] CraneExecutor 真執行：{len(results)} 個結果")
    ok = True
    for res in results:
        target = res.command.split()[-1]
        path = os.path.join(WORKDIR, target)
        size = os.path.getsize(path) if os.path.exists(path) else -1
        status = "OK" if res.ok and size > 1_000_000 else "FAIL"
        ok = ok and status == "OK"
        print(f"    [{status}] rc={res.returncode} {target} "
              f"({size:,} bytes)")
        if not res.ok:
            print(f"        stderr: {res.stderr.strip()[:300]}")

    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())