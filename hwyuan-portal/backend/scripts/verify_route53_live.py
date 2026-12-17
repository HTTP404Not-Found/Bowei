#!/usr/bin/env python
"""工作包 JL：真 Route 53 寫入驗證（task 1.39）。

Through the service layer: ``set_route53_client(boto3 client)`` →
``upsert_subdomain_record`` 建唯一測試記錄 → ``list_records`` 驗證 →
``delete_subdomain_record`` 刪除 → 確認清除。
使用 default credential chain（IAM role / ``AWS_PROFILE``），不寫入任何金鑰。

用法：
    AWS_PROFILE=hwyuan .venv/bin/python scripts/verify_route53_live.py [--zone tcp.hwyuan.uk]

結束時離開碼 0（全通過）或 1（失敗）；測試記錄一定被清理（finally）。
"""
from __future__ import annotations

import argparse
import sys
import uuid

sys.path.insert(0, ".")

from app.services import route53 as r53
from app.services.route53_boto import create_boto_route53_client

LABEL = f"jl-verify-{uuid.uuid4().hex[:10]}"
VALUE = "workpkg-jl-live-verify"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--zone", default="tcp.hwyuan.uk", choices=list(r53.DELEGATED_ZONES))
    args = parser.parse_args()
    zone = args.zone

    # 真 boto3 client 經 set_route53_client 注入 service 層（profile 由
    # AWS_PROFILE 環境變數承接，本腳本不讀金鑰）。
    r53.set_route53_client(create_boto_route53_client())
    client = r53.get_route53_client()
    fqdn = f"{LABEL}.{zone}"

    print(f"[1/4] UPSERT {fqdn} TXT ...")
    rec = r53.upsert_subdomain_record(LABEL, zone, [VALUE], record_type="TXT", ttl=60)
    assert rec is not None and rec.name == fqdn

    ok = False
    try:
        print("[2/4] LIST 驗證 ...")
        match = [r for r in client.list_records(zone) if r.name == fqdn and r.type == "TXT"]
        assert match, f"list 找不到 {fqdn}"
        assert match[0].values == [VALUE], match[0].values
        print(f"    OK：values={match[0].values} ttl={match[0].ttl}")

        print("[3/4] DELETE ...")
        deleted = r53.delete_subdomain_record(LABEL, zone, record_type="TXT")
        assert deleted, "delete_subdomain_record 回報未刪除"

        print("[4/4] 確認已清除 ...")
        assert not [r for r in client.list_records(zone) if r.name == fqdn], "刪除後仍存在"
        print("    OK：記錄已清除")
        ok = True
    finally:
        # 保險：任何失敗路徑都嘗試清理測試記錄
        try:
            client.delete_record(zone, fqdn, "TXT")
        except Exception:
            pass

    print("RESULT: PASS" if ok else "RESULT: FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
