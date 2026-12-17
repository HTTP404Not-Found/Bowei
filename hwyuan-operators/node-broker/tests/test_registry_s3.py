"""`S3RegistrationStore` 單元測試（DoD 1.27a）：fake S3 client，不碰真實 AWS。

對照 `registry.py` 的 `RegistrationRegistry` 行為：同介面的 register／
unregister／lookup／tenant_of 语义必須一致，且持久化到「物件」內容。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from node_broker.errors import S3UnavailableError
from node_broker.registry import Registration, RegistrationRegistry
from node_broker.registry_s3 import S3RegistrationStore


class FakeS3:
    """最小 fake：get_object／put_object，内存 dict 模擬桶。"""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def get_object(self, Bucket: str, Key: str):  # noqa: N803 - boto3 签名
        if Key not in self.objects:
            raise NoSuchKeyError("NoSuchKey")
        body = self.objects[Key]

        class _Resp:
            def read(self_inner) -> bytes:
                return body

        return {"Body": _Resp()}

    def put_object(self, Bucket: str, Key: str, Body: bytes):  # noqa: N803
        self.objects[Key] = Body


class NoSuchKeyError(Exception):
    response = {"Error": {"Code": "NoSuchKey"}}


@pytest.fixture()
def store() -> tuple[S3RegistrationStore, FakeS3]:
    fake = FakeS3()
    return S3RegistrationStore(bucket="hwyuan-node-broker-test", s3=fake), fake


def test_register_persists_to_object(store) -> None:
    s, fake = store
    s.register("i-abc", "t1")
    data = json.loads(fake.objects["registrations.json"])
    assert data["registrations"] == [{"instance_id": "i-abc", "tenant": "t1"}]


def test_roundtrip_lookup_and_tenant_of(store) -> None:
    s, _ = store
    s.register("i-abc", "t1")
    assert s.lookup("i-abc") == Registration(instance_id="i-abc", tenant="t1")
    assert s.tenant_of("i-abc") == "t1"
    assert s.tenant_of("i-zzz") is None


def test_unregister_removes_persisted_entry(store) -> None:
    s, fake = store
    s.register("i-abc", "t1")
    s.register("i-def", "t2")
    s.unregister("i-abc")
    data = json.loads(fake.objects["registrations.json"])
    assert [r["instance_id"] for r in data["registrations"]] == ["i-def"]
    assert s.lookup("i-abc") is None


def test_unregister_missing_is_noop(store) -> None:
    s, _ = store
    s.unregister("i-nope")  # 不拋錯
    assert s.snapshot() == {}


def test_missing_object_is_empty_table(store) -> None:
    s, _ = store
    assert s.snapshot() == {}
    assert s.tenant_of("i-x") is None


def test_reload_from_persisted_state(store) -> None:
    """持久化語義：新程序（新 store 实例、同一 fake 桶）讀回同一表。"""
    s1, fake = store
    s1.register("i-abc", "t1")
    s2 = S3RegistrationStore(bucket="hwyuan-node-broker-test", s3=fake)
    assert s2.tenant_of("i-abc") == "t1"


def test_corrupt_object_fails_closed(store) -> None:
    """损坏 JSON → load 拋錯（不 silently 當空表掩蓋损坏）。"""
    s, fake = store
    fake.objects["registrations.json"] = b"{not json"
    with pytest.raises(json.JSONDecodeError):
        s.snapshot()


def test_interface_parity_with_memory_registry(store) -> None:
    """S3 版與記憶體版行為一致（同輸入同輸出）。"""
    s, _ = store
    mem = RegistrationRegistry()
    for iid, tenant in [("i-1", "a"), ("i-2", "b"), ("i-3", "c")]:
        s.register(iid, tenant)
        mem.register(iid, tenant)
    assert s.snapshot() == mem.entries
    s.unregister("i-2")
    mem.unregister("i-2")
    assert s.snapshot() == mem.entries


def test_boto3_unavailable_raises_typed_error(monkeypatch) -> None:
    """無注入 s3 且 boto3 不可用 → `S3UnavailableError`（import 不炸）。"""
    import builtins

    real_import = builtins.__import__

    def blocked(name, *args, **kwargs):
        if name == "boto3":
            raise ImportError("no boto3")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", blocked)
    s = S3RegistrationStore(bucket="b")
    with pytest.raises(S3UnavailableError):
        s.snapshot()


def test_bucket_required() -> None:
    with pytest.raises(ValueError):
        S3RegistrationStore(bucket="")
