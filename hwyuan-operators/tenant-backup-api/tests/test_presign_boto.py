"""BotoPresignIssuer 單元測試（【WORKPKG-UA6】新增；不改既有測試）。

以 fake boto3 client 驗證：
1. presign 呼叫 generate_presigned_url("get_object", Params, ExpiresIn) 正確傳參；
2. ttl_seconds <= 0 拒绝；
3. 與 issue_download 整合：真实 issuer 签出的 grant 带正确 url/expires/one_time；
4. profile_name/region_name 延迟建 client 的路徑（monkeypatch boto3.Session）。
"""
from __future__ import annotations

import pytest

from tenant_backup_api.download import issue_download
from tenant_backup_api.presign_boto import BotoPresignIssuer


class FakeBotoClient:
    """記錄 generate_presigned_url 呼叫參數的 fake。"""

    def __init__(self):
        self.calls: list[dict] = []

    def generate_presigned_url(self, method, Params=None, ExpiresIn=None, **kw):
        self.calls.append(
            {"method": method, "params": Params, "expires_in": ExpiresIn}
        )
        return (
            f"https://{Params['Bucket']}.s3.us-west-2.amazonaws.com/"
            f"{Params['Key']}?X-Amz-Expires={ExpiresIn}&X-FakeSig=1"
        )


def test_presign_passes_params():
    fake = FakeBotoClient()
    issuer = BotoPresignIssuer(client=fake)
    url = issuer.presign(bucket="bkt", key="backups/tb-x/velero-backup.json", ttl_seconds=900)
    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert call["method"] == "get_object"
    assert call["params"] == {"Bucket": "bkt", "Key": "backups/tb-x/velero-backup.json"}
    assert call["expires_in"] == 900
    assert "X-Amz-Expires=900" in url


def test_presign_rejects_non_positive_ttl():
    issuer = BotoPresignIssuer(client=FakeBotoClient())
    with pytest.raises(ValueError):
        issuer.presign(bucket="b", key="k", ttl_seconds=0)
    with pytest.raises(ValueError):
        issuer.presign(bucket="b", key="k", ttl_seconds=-5)


def test_issue_download_with_real_issuer_shape():
    fake = FakeBotoClient()
    grants = issue_download(
        backup_name="bs-demo-backup",
        object_keys=[
            "backups/bs-demo-backup/velero-backup.json",
            "backups/bs-demo-backup/bs-demo-backup.tar.gz",
        ],
        bucket="hwyuan-velero-test",
        issuer=BotoPresignIssuer(client=fake),
        ttl_seconds=600,
    )
    assert len(grants) == 2
    for g in grants:
        assert g.one_time is True
        assert "X-Amz-Expires=600" in g.url
        assert g.expires_at.timestamp() - 0 > 0  # 有 expires_at


def test_lazy_client_uses_profile_and_region(monkeypatch):
    import types

    captured = {}

    class FakeSession:
        def __init__(self, profile_name=None):
            captured["profile"] = profile_name

        def client(self, name, region_name=None):
            captured["service"] = name
            captured["region"] = region_name
            return FakeBotoClient()

    fake_boto3 = types.ModuleType("boto3")
    fake_boto3.Session = FakeSession
    monkeypatch.setitem(__import__("sys").modules, "boto3", fake_boto3)

    issuer = BotoPresignIssuer(profile_name="hwyuan", region_name="us-west-2")
    issuer.presign(bucket="b", key="k", ttl_seconds=60)
    assert captured == {"profile": "hwyuan", "service": "s3", "region": "us-west-2"}
