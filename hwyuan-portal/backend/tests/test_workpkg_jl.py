"""工作包 JL：1.39 Route 53 真寫入（boto3 client）的離線測試。

以 fake boto3 client 驗證 ``BotoRoute53Client`` 的 UPSERT／DELETE／list
語義、TXT／CNAME 值正規化、zone→hosted zone id 解析、後端切換
（``apply_route53_backend``）。不打 AWS；真寫入驗證見
``scripts/verify_route53_live.py`` 與 docs/WORKPKG-JL.md。
"""
from __future__ import annotations

import pytest

from app.services import route53 as r53
from app.services import route53_boto as r53b


class FakePaginator:
    def __init__(self, pages):
        self._pages = pages

    def paginate(self, **kwargs):
        return iter(self._pages)


class FakeRoute53Client:
    """最小 boto3 route53 client 替身：記錄存 dict，支援 paginator。"""

    def __init__(self, hosted_zones):
        # hosted_zones: {zone_id: {"Name": "tcp.hwyuan.uk.", "records": {...}}}
        self.zones = hosted_zones
        self.calls: list[tuple[str, dict]] = []

    def get_paginator(self, operation):
        if operation == "list_hosted_zones":
            pages = [
                {"HostedZones": [{"Id": zid, "Name": z["Name"]} for zid, z in self.zones.items()]}
            ]
            return FakePaginator(pages)
        if operation == "list_resource_record_sets":
            def _paginate(**kw):
                zone_id = kw.get("HostedZoneId")
                recs = self.zones[zone_id]["records"]
                name_filter = kw.get("StartRecordName")
                type_filter = kw.get("StartRecordType")
                out = []
                for rrs in recs:
                    if name_filter and rrs["Name"].rstrip(".") != name_filter.rstrip("."):
                        continue
                    if type_filter and rrs["Type"] != type_filter:
                        continue
                    out.append(rrs)
                return iter([{"ResourceRecordSets": out}])
            class _P:
                def paginate(inner, **kw):
                    return _paginate(**kw)
            return _P()
        raise AssertionError(f"unexpected paginator: {operation}")

    def list_resource_record_sets(self, HostedZoneId, **kw):
        recs = self.zones[HostedZoneId]["records"]
        name_filter = kw.get("StartRecordName")
        type_filter = kw.get("StartRecordType")
        out = []
        for rrs in recs:
            if name_filter and rrs["Name"].rstrip(".") != name_filter.rstrip("."):
                continue
            if type_filter and rrs["Type"] != type_filter:
                continue
            out.append(rrs)
        return {"ResourceRecordSets": out}

    def change_resource_record_sets(self, HostedZoneId, ChangeBatch):
        self.calls.append(("change", {"HostedZoneId": HostedZoneId, "ChangeBatch": ChangeBatch}))
        for change in ChangeBatch["Changes"]:
            rrs = change["ResourceRecordSet"]
            key = (rrs["Name"].rstrip("."), rrs["Type"])
            recs = self.zones[HostedZoneId]["records"]
            if change["Action"] == "UPSERT":
                recs[:] = [r for r in recs if (r["Name"].rstrip("."), r["Type"]) != key]
                recs.append(
                    {
                        "Name": rrs["Name"],
                        "Type": rrs["Type"],
                        "TTL": rrs["TTL"],
                        "ResourceRecords": list(rrs["ResourceRecords"]),
                    }
                )
            elif change["Action"] == "DELETE":
                recs[:] = [r for r in recs if (r["Name"].rstrip("."), r["Type"]) != key]


@pytest.fixture
def fake_r53():
    return FakeRoute53Client(
        {
            "ZAPPS": {"Name": "apps.hwyuan.uk.", "records": []},
            "ZTCP": {"Name": "tcp.hwyuan.uk.", "records": []},
            "ZNODE": {"Name": "node.hwyuan.uk.", "records": []},
        }
    )


def test_upsert_then_list_roundtrip(fake_r53):
    client = r53b.BotoRoute53Client(boto_client=fake_r53)
    client.upsert_record(
        "tcp.hwyuan.uk",
        r53.DNSRecord(name="svc-1.tcp.hwyuan.uk", type="CNAME", values=["ingest.example.com"], ttl=60),
    )
    records = client.list_records("tcp.hwyuan.uk")
    assert len(records) == 1
    # CNAME 尾點在 list 時被剝掉，還原應用層格式
    assert records[0].values == ["ingest.example.com"]
    assert records[0].ttl == 60


def test_upsert_sends_normalized_values(fake_r53):
    client = r53b.BotoRoute53Client(boto_client=fake_r53)
    client.upsert_record(
        "tcp.hwyuan.uk",
        r53.DNSRecord(name="t1.tcp.hwyuan.uk", type="TXT", values=["hello"], ttl=300),
    )
    client.upsert_record(
        "tcp.hwyuan.uk",
        r53.DNSRecord(name="t2.tcp.hwyuan.uk", type="CNAME", values=["a.b.c"], ttl=300),
    )
    change_calls = [c for kind, c in fake_r53.calls if kind == "change"]
    txt = change_calls[0]["ChangeBatch"]["Changes"][0]["ResourceRecordSet"]
    assert txt["ResourceRecords"] == [{"Value": '"hello"'}]  # TXT 加引號
    cname = change_calls[1]["ChangeBatch"]["Changes"][0]["ResourceRecordSet"]
    assert cname["ResourceRecords"] == [{"Value": "a.b.c."}]  # CNAME 補尾點


def test_delete_removes_record(fake_r53):
    client = r53b.BotoRoute53Client(boto_client=fake_r53)
    rec = r53.DNSRecord(name="svc-1.tcp.hwyuan.uk", type="A", values=["1.2.3.4"], ttl=300)
    client.upsert_record("tcp.hwyuan.uk", rec)
    assert client.list_records("tcp.hwyuan.uk")
    client.delete_record("tcp.hwyuan.uk", "svc-1.tcp.hwyuan.uk", "A")
    assert client.list_records("tcp.hwyuan.uk") == []


def test_delete_missing_record_is_noop(fake_r53):
    client = r53b.BotoRoute53Client(boto_client=fake_r53)
    client.delete_record("tcp.hwyuan.uk", "ghost.tcp.hwyuan.uk", "A")  # 不丟例外
    assert client.list_records("tcp.hwyuan.uk") == []


def test_list_includes_system_record_types(fake_r53):
    """WORKPKG-QS1：NS／SOA 等系統記錄一併列出——admin/dns 要顯示「現在的 DNS」。"""
    fake_r53.zones["ZTCP"]["records"].append(
        {"Name": "tcp.hwyuan.uk.", "Type": "NS", "TTL": 172800, "ResourceRecords": [{"Value": "ns-1.awsdns-0.com."}]}
    )
    fake_r53.zones["ZTCP"]["records"].append(
        {"Name": "tcp.hwyuan.uk.", "Type": "SOA", "TTL": 900, "ResourceRecords": [{"Value": "ns-1.awsdns-0.com. hostmaster. 1 2 3 4 5"}]}
    )
    client = r53b.BotoRoute53Client(boto_client=fake_r53)
    types = {r.type for r in client.list_records("tcp.hwyuan.uk")}
    assert {"NS", "SOA"} <= types


def test_list_unescapes_wildcard_and_shows_alias_target(fake_r53):
    """WORKPKG-QS1：wildcard「*」API 回傳係「\\052」→ 轉回「*」；
    alias 記錄（*.apps.hwyuan.uk → NLB）無 ResourceRecords → 顯示 AliasTarget。"""
    fake_r53.zones["ZAPPS"]["records"].append(
        {
            "Name": "\\052.apps.hwyuan.uk.",
            "Type": "A",
            "AliasTarget": {"HostedZoneId": "ZNLB", "DNSName": "nlb-1.example.com."},
        }
    )
    client = r53b.BotoRoute53Client(boto_client=fake_r53)
    records = client.list_records("apps.hwyuan.uk")
    assert len(records) == 1
    assert records[0].name == "*.apps.hwyuan.uk"
    assert records[0].values == ["nlb-1.example.com"]
    assert records[0].ttl == 0  # alias 記錄無 TTL


def test_client_error_becomes_route53_error():
    """WORKPKG-QS1：boto3 ClientError → Route53Error（router 回 400 而非 500）。"""
    from botocore.exceptions import ClientError

    class Boom:
        def get_paginator(self, operation):
            raise ClientError(
                {"Error": {"Code": "AccessDenied", "Message": "no permission"}},
                operation,
            )

    client = r53b.BotoRoute53Client(boto_client=Boom())
    with pytest.raises(r53.Route53Error):
        client.list_records("apps.hwyuan.uk")


def test_undelegated_zone_rejected(fake_r53):
    client = r53b.BotoRoute53Client(boto_client=fake_r53)
    with pytest.raises(r53.Route53Error):
        client.upsert_record(
            "evil.example.com",
            r53.DNSRecord(name="x.evil.example.com", type="A", values=["1.2.3.4"]),
        )


def test_zone_id_resolution_and_cache(fake_r53):
    client = r53b.BotoRoute53Client(boto_client=fake_r53)
    client.upsert_record(
        "node.hwyuan.uk", r53.DNSRecord(name="n1.node.hwyuan.uk", type="A", values=["5.6.7.8"])
    )
    assert client._zone_ids == {"node.hwyuan.uk": "ZNODE"}


def test_apply_route53_backend_default_memory(monkeypatch):
    monkeypatch.delenv("ROUTE53_BACKEND", raising=False)
    r53.reset_route53_client()
    backend = r53b.apply_route53_backend()
    assert backend == "memory"
    assert isinstance(r53.get_route53_client(), r53.InMemoryRoute53Client)
    r53.reset_route53_client()


def test_apply_route53_backend_boto3(monkeypatch):
    monkeypatch.setenv("ROUTE53_BACKEND", "boto3")
    monkeypatch.setenv("ROUTE53_AWS_PROFILE", "hwyuan")
    sentinel = object()
    monkeypatch.setattr(r53b, "create_boto_route53_client", lambda profile=None, region=None: sentinel)
    r53.reset_route53_client()
    backend = r53b.apply_route53_backend()
    assert backend == "boto3"
    assert r53.get_route53_client() is sentinel
    r53.reset_route53_client()


def test_lifespan_injects_backend(monkeypatch):
    """main.py lifespan 會呼叫 apply_route53_backend（預設 memory，不打 AWS）。"""
    monkeypatch.delenv("ROUTE53_BACKEND", raising=False)
    calls = []
    monkeypatch.setattr(r53b, "apply_route53_backend", lambda: calls.append(1) or "memory")
    from fastapi.testclient import TestClient

    from app.main import app as fastapi_app

    with TestClient(fastapi_app):
        pass
    assert calls == [1]
