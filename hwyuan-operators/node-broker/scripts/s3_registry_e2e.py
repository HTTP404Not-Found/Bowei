"""1.27a 真實 S3 round-trip E2E：`S3RegistrationStore` 對真實桶。

前置：`aws s3api create-bucket --bucket hwyuan-node-broker`（已建）。
本腳本：register → 讀回物件內容驗證 → 新 store 实例（模擬程序重啟）讀回
→ unregister → 驗證移除。全程真實 boto3、真實桶，結束時清空測試 key。

用法：AWS_PROFILE=hwyuan python3 scripts/s3_registry_e2e.py
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import boto3  # noqa: E402

from node_broker.registry_s3 import S3RegistrationStore  # noqa: E402

BUCKET = os.environ.get("HWYUAN_REGISTRY_BUCKET", "hwyuan-node-broker")
KEY = "registrations-e2e.json"  # 與正式 key 區隔，避免污染
IID = "i-e2e-probe-w2"
TENANT = "t-w2-e2e"


def main() -> int:
    s3 = boto3.client("s3", region_name="us-west-2")
    store = S3RegistrationStore(bucket=BUCKET, key=KEY, s3=s3)

    # 清場（若先前殘留）
    store.unregister(IID)

    print(f"[1] register {IID} → tenant {TENANT} (s3://{BUCKET}/{KEY})")
    store.register(IID, TENANT)

    print("[2] 讀回真實物件內容驗證格式")
    body = s3.get_object(Bucket=BUCKET, Key=KEY)["Body"].read()
    data = json.loads(body)
    rows = {r["instance_id"]: r["tenant"] for r in data["registrations"]}
    assert rows[IID] == TENANT, rows
    print(f"    OK: object has {len(rows)} registration(s), {IID}={TENANT}")

    print("[3] 模擬程序重啟：新 store 实例（同一桶）讀回")
    store2 = S3RegistrationStore(bucket=BUCKET, key=KEY, s3=s3)
    assert store2.tenant_of(IID) == TENANT
    assert store2.tenant_of("i-not-registered") is None
    print("    OK: persisted across 'restart'")

    print("[4] unregister → 驗證移除")
    store2.unregister(IID)
    body2 = s3.get_object(Bucket=BUCKET, Key=KEY)["Body"].read()
    rows2 = json.loads(body2)["registrations"]
    assert all(r["instance_id"] != IID for r in rows2)
    print(f"    OK: object now has {len(rows2)} registration(s)")

    # 清理：刪除 E2E key（正式 key registrations.json 不動）
    s3.delete_object(Bucket=BUCKET, Key=KEY)
    print("[5] cleanup: E2E key deleted")
    print("RESULT: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
