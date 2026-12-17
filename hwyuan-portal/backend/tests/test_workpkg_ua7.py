"""UA7 測試：``AwsSecretsManager.put_secret`` upsert 語意。

背景：UA7 真測（``scripts/verify_ua7_live.py`` sm 探针）發現 AWS
``put_secret_value`` 對「不存在的密鑰」拋 ``ResourceNotFoundException``
（API 語意：put 值需密鑰已存在）。修補後 ``put_secret`` 应為 upsert：
不存在→先 ``create_secret``；併發碰撞（``ResourceExistsException``）→
重試 put；其他錯誤→原样抛出。

以 fake boto3 client 測試（monkeypatch ``boto3.client``），零真實 AWS 呼叫。
"""
from __future__ import annotations

import json

import pytest

from app.services.secrets_manager import AwsSecretsManager


class ResourceNotFoundException(Exception):
    """模拟 boto3 的 ResourceNotFoundException（比對 type name）。"""


class ResourceExistsException(Exception):
    """模拟 boto3 的 ResourceExistsException（比對 type name）。"""


class FakeSecretsClient:
    """最小 fake：store + 呼叫记录；异常 type name 与被测代码比对一致。"""

    def __init__(self) -> None:
        self.store: dict[str, str] = {}
        self.calls: list[tuple[str, str]] = []
        self.fail_create_once = False  # 模拟併發碰撞

    @staticmethod
    def _resolve(secret_id: str) -> str:
        """真實 AWS 的 SecretId 接受 name 或 ARN；fake 需同樣解析。"""
        if secret_id.startswith("arn:"):
            return secret_id.split(":secret:", 1)[1]
        return secret_id

    def put_secret_value(self, SecretId: str, SecretString: str) -> dict:
        name = self._resolve(SecretId)
        self.calls.append(("put", name))
        if name not in self.store:
            raise ResourceNotFoundException(
                "An error occurred (ResourceNotFoundException) when calling "
                "the PutSecretValue operation"
            )
        self.store[name] = SecretString
        return {"ARN": f"arn:aws:secretsmanager:us-west-2:1:secret:{name}"}

    def create_secret(self, Name: str, SecretString: str) -> dict:
        name = self._resolve(Name)
        self.calls.append(("create", name))
        if self.fail_create_once:
            self.fail_create_once = False
            # 模擬併發：对手已建立密鑰（值已入 store），本呼叫碰撞報錯
            self.store.setdefault(name, SecretString)
            raise ResourceExistsException(
                "An error occurred (ResourceExistsException) when calling "
                "the CreateSecret operation"
            )
        if name in self.store:
            raise ResourceExistsException("already exists")
        self.store[name] = SecretString
        return {"ARN": f"arn:aws:secretsmanager:us-west-2:1:secret:{name}"}

    def get_secret_value(self, SecretId: str) -> dict:
        name = self._resolve(SecretId)
        self.calls.append(("get", name))
        if name not in self.store:
            raise ResourceNotFoundException("not found")
        return {"SecretString": self.store[name]}

    def delete_secret(self, SecretId: str, ForceDeleteWithoutRecovery: bool) -> dict:
        name = self._resolve(SecretId)
        self.calls.append(("delete", name))
        self.store.pop(name, None)
        return {}


@pytest.fixture()
def mgr(monkeypatch):
    """monkeypatch boto3.client → fake；回傳 (manager, fake)。"""
    import boto3

    fake = FakeSecretsClient()
    monkeypatch.setattr(boto3, "client", lambda *a, **k: fake)
    return AwsSecretsManager(region="us-west-2"), fake


def test_put_secret_creates_when_missing(mgr):
    manager, fake = mgr
    arn = manager.put_secret("hwyuan/tenants/t1/registries/r1", {"user": "u"})
    assert arn.endswith("hwyuan/tenants/t1/registries/r1")
    assert ("create", "hwyuan/tenants/t1/registries/r1") in fake.calls
    assert json.loads(fake.store["hwyuan/tenants/t1/registries/r1"]) == {"user": "u"}


def test_put_secret_updates_existing_without_create(mgr):
    manager, fake = mgr
    manager.put_secret("s", {"v": 1})
    fake.calls.clear()
    arn = manager.put_secret("s", {"v": 2})
    assert arn
    assert ("put", "s") in fake.calls
    assert ("create", "s") not in fake.calls
    assert json.loads(fake.store["s"]) == {"v": 2}


def test_put_secret_race_exists_retries_put(mgr):
    manager, fake = mgr
    fake.fail_create_once = True  # 第一次 create 碰撞 → 应重试 put 成功
    arn = manager.put_secret("s", {"v": 1})
    assert arn
    kinds = [c[0] for c in fake.calls]
    assert kinds == ["put", "create", "put"]  # put(404)→create(碰撞)→put(成功)
    assert json.loads(fake.store["s"]) == {"v": 1}


def test_put_secret_reraises_other_errors(mgr):
    manager, fake = mgr

    def boom(SecretId, SecretString):
        raise ValueError("unexpected failure")

    fake.put_secret_value = boom
    with pytest.raises(ValueError, match="unexpected failure"):
        manager.put_secret("s", {"v": 1})


def test_round_trip_get_delete(mgr):
    manager, _ = mgr
    ref = manager.put_secret("s", {"k": "v"})
    assert manager.get_secret(ref) == {"k": "v"}
    assert manager.secret_exists(ref) is True
    manager.delete_secret(ref)
    assert manager.get_secret(ref) is None
    assert manager.secret_exists(ref) is False
    # delete 幂等：已不存在再删不抛错
    manager.delete_secret(ref)
