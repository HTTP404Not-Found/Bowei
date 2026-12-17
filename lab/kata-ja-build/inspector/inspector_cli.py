#!/usr/bin/env python3
"""inspector CLI wrapper（WORKPKG-JA，任務 1.36 Kata Job 実跑用）。

實作 kata_job.py 產生之 Job 所預期的 `inspector inspect --image <ref> --format json`：
- tag → digest、manifest／config 抓取由本 CLI 以 crane 完成（Kata Job 只能連網際網路）；
- 抓取前以 inspector.assert_public_host 套用 SSRF 私網守衛；
- 解析以 image-inspector 的 inspector.py（pure local parse）為準。

本檔為部署 glue，不属于元件核心邏輯（元件原始碼唯讀掛入／拷入映像）。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from urllib.parse import urlsplit

sys.path.insert(0, "/opt/inspector")
import inspector  # noqa: E402


def _run(argv: list[str]) -> str:
    proc = subprocess.run(argv, capture_output=True, text=True, timeout=300)
    if proc.returncode != 0:
        raise SystemExit(f"crane 失敗: {' '.join(argv)}\n{proc.stderr.strip()}")
    return proc.stdout


def _split_ref(ref: str) -> tuple[str, str | None]:
    """拆 ref 為 (repo[:tag], digest|None)。"""
    if "@" in ref:
        repo, digest = ref.split("@", 1)
        return repo, digest
    return ref, None


def main() -> None:
    parser = argparse.ArgumentParser(prog="inspector")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_inspect = sub.add_parser("inspect")
    p_inspect.add_argument("--image", required=True, help="映像引用（可帶 @digest）")
    p_inspect.add_argument("--format", default="json", choices=["json"])
    p_inspect.add_argument("--platform", default="linux/amd64",
                           help="多平台 index 時選取的平台（os/arch[/variant]）")
    args = parser.parse_args()

    if args.cmd != "inspect":
        parser.error(f"不支援的子命令: {args.cmd}")

    repo, digest = _split_ref(args.image)
    host = repo.split("/", 1)[0]
    # SSRF 守衛：拒绝私网／metadata 位址（與 NetworkPolicy egress 黑名單一致）
    inspector.assert_public_host(host)

    if digest is None:
        digest = _run(["crane", "digest", repo]).strip()

    manifest_list = json.loads(_run(["crane", "manifest", f"{repo}@{digest}"]))

    entries = inspector.parse_manifest_list(manifest_list)
    config = None
    image_manifest = None
    if len(entries) > 1:
        # manifest list → 選平台，取平台 manifest 與 config
        os_name, _, arch = args.platform.partition("/")
        selected = inspector.select_platform(
            entries, architecture=arch or None, os=os_name or None)
        plat_ref = f"{repo}@{selected.digest}"
        image_manifest = json.loads(_run(["crane", "manifest", plat_ref]))
        config = json.loads(_run(["crane", "config", plat_ref]))
        digest = selected.digest
    else:
        # 單一平台 manifest → 直接取 config
        image_manifest = manifest_list
        config = json.loads(_run(["crane", "config", f"{repo}@{digest}"]))

    info = inspector.inspect(
        manifest_list, config,
        digest=digest, image_manifest=image_manifest,
        architecture=args.platform.split("/")[1] if len(entries) > 1 and "/" in args.platform else None,
        os=args.platform.split("/")[0] if len(entries) > 1 else None,
    )
    print(json.dumps(info.to_dict(), indent=2, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
