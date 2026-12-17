#!/usr/bin/env python3
"""【WORKPKG-UA6】任務 2.1a DoD 第 3 項：備份下載真 E2E（真实 S3 presign＋下载）。

流程（全部唯讀，不建立不刪除任何 S3 物件）：
1. 以 boto3 list 出 ``backups/<backup>/`` 下真实物件（预設 bs-demo-backup）；
2. 经 ``BotoPresignIssuer``（boto3 generate_presigned_url）签出 TTL 限定的下载 URL；
3. 用 urllib 真实下载该 URL，验证 HTTP 200 且字节数与 S3 HeadObject ContentLength 一致；
4. 验证越 prefix 鍵被 issue_download 拒绝（安全断言）；
5. 输出 PASS/FAIL 摘要。

凭証：仅经 AWS profile（环境变量注入）；不写金鑰、不打印凭証。
用法：
    AWS_PROFILE=hwyuan python3 scripts/download_e2e.py \
        [--bucket hwyuan-velero-175827184138] [--backup bs-demo-backup] [--region us-west-2]
"""
from __future__ import annotations

import argparse
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tenant_backup_api.download import issue_download  # noqa: E402
from tenant_backup_api.presign_boto import BotoPresignIssuer  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bucket", default="hwyuan-velero-175827184138")
    ap.add_argument("--backup", default="bs-demo-backup")
    ap.add_argument("--region", default="us-west-2")
    ap.add_argument("--profile", default="hwyuan")
    ap.add_argument("--ttl", type=int, default=300)
    ap.add_argument("--max-keys", type=int, default=3)
    args = ap.parse_args()

    import boto3

    session = boto3.Session(profile_name=args.profile)
    s3 = session.client("s3", region_name=args.region)
    prefix = f"backups/{args.backup}/"

    # 1) list 真实物件
    resp = s3.list_objects_v2(Bucket=args.bucket, Prefix=prefix, MaxKeys=args.max_keys)
    keys = [o["Key"] for o in resp.get("Contents", [])]
    print(f"[1] list {args.bucket}/{prefix} -> {len(keys)} keys")
    for k in keys:
        print(f"    - {k}")
    if not keys:
        print("FAIL: 找不到任何 backup 物件")
        return 1

    # 2) 真实 presign（经 issue_download 的前缀安全闸）
    issuer = BotoPresignIssuer(client=s3)
    grants = issue_download(
        backup_name=args.backup,
        object_keys=keys,
        bucket=args.bucket,
        issuer=issuer,
        ttl_seconds=args.ttl,
    )
    print(f"[2] presign {len(grants)} grants (ttl={args.ttl}s, one_time={grants[0].one_time})")

    # 3) 真实下载验证（逐键：HTTP 200 + 字节数 == HeadObject ContentLength）
    ok = True
    for g, key in zip(grants, keys):
        head = s3.head_object(Bucket=args.bucket, Key=key)
        with urllib.request.urlopen(g.url, timeout=60) as r:
            status = r.status
            data = r.read()
        match = status == 200 and len(data) == head["ContentLength"]
        ok = ok and match
        print(
            f"[3] GET {key} -> HTTP {status}, {len(data)} bytes "
            f"(S3 ContentLength={head['ContentLength']}) {'OK' if match else 'MISMATCH'}"
        )

    # 4) 安全断言：越 prefix 鍵必须被拒
    try:
        issue_download(
            backup_name=args.backup,
            object_keys=["secrets/other-tenant.json"],
            bucket=args.bucket,
            issuer=issuer,
            ttl_seconds=args.ttl,
        )
        print("[4] FAIL: 越 prefix 鍵未被拒绝")
        ok = False
    except ValueError as e:
        print(f"[4] 越 prefix 鍵拒绝 OK: {e}")

    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
