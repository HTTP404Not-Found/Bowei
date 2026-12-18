"""工作包 BH1：POST /v1/images/inspect（部署精靈步驟 1 真資料來源）。

覆蓋：
1. 鑑權（未帶 token → 401）
2. parse_image_ref 各形式（library 補全、tag、digest、自帶 host）
3. SSRF 守衛（私網 host → 422）
4. registry 抓取流程（fake client：Docker Hub token → manifest list →
   平台 manifest → config → ImageInfo 欄位齊全）
5. 錯誤語義（WORKPKG-BP1）：上游 404／401／403（不存在或私有映像）→ HTTP 404
   「找不到映像或需登入」；上游 5xx／429／非 JSON → 502「上游故障」；
   平台鉴權 401 維持；單一平台 manifest 路径不得 NameError
6. parity：backend 鏡像 app/services/image_inspector.py 與
   hwyuan-operators/image-inspector/inspector.py 對同一 fixture 輸出一致
   （operators 目录不存在時跳過；部署邊界：不跨 repo import）
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

HDRS = {"X-Test-Sub": "test-sub-alice"}

OPERATORS_DIR = Path("/home/ubuntu/hwyuan/hwyuan-operators")
INSPECTOR_SRC = OPERATORS_DIR / "image-inspector" / "inspector.py"

DIGEST_AMD64 = "sha256:" + "a" * 64
DIGEST_ARM64 = "sha256:" + "b" * 64
DIGEST_INDEX = "sha256:" + "c" * 64

MANIFEST_LIST = {
    "schemaVersion": 2,
    "mediaType": "application/vnd.docker.distribution.manifest.list.v2+json",
    "manifests": [
        {"digest": DIGEST_AMD64, "size": 512,
         "platform": {"architecture": "amd64", "os": "linux"}},
        {"digest": DIGEST_ARM64, "size": 480,
         "platform": {"architecture": "arm64", "os": "linux", "variant": "v8"}},
    ],
}

IMAGE_MANIFEST = {
    "schemaVersion": 2,
    "mediaType": "application/vnd.docker.distribution.manifest.v2+json",
    "config": {"mediaType": "application/vnd.docker.container.image.v1+json",
               "digest": "sha256:" + "d" * 64, "size": 700},
    "layers": [
        {"mediaType": "application/vnd.docker.image.rootfs.diff.tar.gzip",
         "digest": "sha256:" + "e" * 64, "size": 30_000_000},
        {"mediaType": "application/vnd.docker.image.rootfs.diff.tar.gzip",
         "digest": "sha256:" + "f" * 64, "size": 42_000_000},
    ],
}

CONFIG = {
    "schemaVersion": 2,
    "mediaType": "application/vnd.docker.container.image.v1+json",
    "architecture": "amd64",
    "os": "linux",
    "config": {
        "Env": ["PATH=/usr/local/bin:/usr/bin:/bin"],
        "ExposedPorts": {"80/tcp": {}},
        "Cmd": ["nginx", "-g", "daemon off;"],
    },
}


class FakeResponse:
    def __init__(self, body=None, *, status_code=200, headers=None, content=b""):
        self._body = body
        self.status_code = status_code
        self.headers = headers or {}
        self.content = content

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


class FakeRegistryClient:
    """Docker Hub 流程 fake：token → manifest list → 平台 manifest → config。

    WORKPKG-BP1：新增 token_status／single_manifest 注入，覆蓋錯誤語義測試
    （token 401/403/429／非 JSON、單一平台 manifest 路徑）。
    """

    def __init__(self, *, manifest_list=MANIFEST_LIST, image_manifest=IMAGE_MANIFEST,
                 config=CONFIG, manifest_status=200, token_status=200,
                 single_manifest=None):
        self.manifest_list = manifest_list
        self.image_manifest = image_manifest
        self.config = config
        self.manifest_status = manifest_status
        self.token_status = token_status
        self.single_manifest = single_manifest
        self.requests: list[tuple[str, dict]] = []

    def get(self, url, headers=None, timeout=None, params=None):
        self.requests.append((url, dict(headers or {})))
        if url.startswith("https://auth.docker.io/token"):
            if self.token_status != 200:
                return FakeResponse(status_code=self.token_status)
            return FakeResponse({"token": "***"}, status_code=200)
        if "/manifests/" in url:
            if self.manifest_status != 200:
                return FakeResponse(status_code=self.manifest_status)
            if self.single_manifest is not None:
                return FakeResponse(self.single_manifest, status_code=200,
                                    headers={"Docker-Content-Digest": DIGEST_AMD64})
            if url.endswith(DIGEST_AMD64):
                return FakeResponse(self.image_manifest, status_code=200,
                                    headers={"Docker-Content-Digest": DIGEST_AMD64})
            return FakeResponse(self.manifest_list, status_code=200,
                                headers={"Docker-Content-Digest": DIGEST_INDEX})
        if "/blobs/" in url:
            return FakeResponse(self.config, status_code=200)
        return FakeResponse(status_code=404)


class TokenNonJsonClient(FakeRegistryClient):
    """token 端點回 200 但非 JSON（上游格式故障，WORKPKG-BP1）。"""

    def get(self, url, headers=None, timeout=None, params=None):
        if url.startswith("https://auth.docker.io/token"):
            return FakeResponse(body=None, status_code=200)
        return super().get(url, headers=headers, timeout=timeout, params=params)


# ---------- 1. 鑑權 ----------


def test_inspect_requires_auth(client):
    resp = client.post("/v1/images/inspect", json={"image": "nginx"})
    assert resp.status_code == 401


# ---------- 2. parse_image_ref ----------


def test_parse_ref_variants():
    from app.services.image_registry import parse_image_ref

    assert parse_image_ref("nginx") == (
        "registry-1.docker.io", "library/nginx", "latest", None)
    assert parse_image_ref("ollama/ollama:latest") == (
        "registry-1.docker.io", "ollama/ollama", "latest", None)
    host, repo, tag, dig = parse_image_ref(f"ghcr.io/org/img:1.2@{DIGEST_AMD64}")
    assert (host, repo, tag, dig) == ("ghcr.io", "org/img", "1.2", DIGEST_AMD64)
    assert parse_image_ref("localhost:5000/app")[0] == "localhost:5000"


def test_parse_ref_rejects_bad_digest():
    from app.services.image_registry import parse_image_ref, ImageRefError

    with pytest.raises(ImageRefError):
        parse_image_ref("nginx@sha256:zzz")
    with pytest.raises(ImageRefError):
        parse_image_ref("")


# ---------- 3. SSRF 守衛 ----------


def test_inspect_rejects_private_host(client):
    resp = client.post(
        "/v1/images/inspect",
        json={"image": "127.0.0.1:5000/secret/app"},
        headers=HDRS,
    )
    assert resp.status_code == 422
    assert "私網" in resp.json()["detail"] or "拒绝" in resp.json()["detail"]


# ---------- 4. 抓取＋解析流程（fake client） ----------


def test_inspect_full_flow(monkeypatch):
    from app.services import image_registry

    fake = FakeRegistryClient()
    out = image_registry.inspect_image("nginx", client=fake)
    assert out["digest"] == DIGEST_AMD64
    assert out["index_digest"] == DIGEST_INDEX
    assert out["os"] == "linux"
    assert out["architecture"] == "amd64"
    assert out["compressed_size"] == 72_000_000
    assert "80/tcp" in out["exposed_ports"]
    assert out["registry"] == "registry-1.docker.io"
    assert out["repository"] == "library/nginx"
    # Docker Hub 匿名 token 有送、manifest 請求帶 Bearer
    assert any("auth.docker.io/token" in u for u, _ in fake.requests)
    assert any(h.get("Authorization") == "Bearer ***" for _, h in fake.requests)


def test_inspect_platform_selection(monkeypatch):
    from app.services import image_registry

    fake = FakeRegistryClient()
    out = image_registry.inspect_image("nginx", client=fake, platform="linux/arm64")
    assert out["digest"] == DIGEST_ARM64
    assert out["architecture"] == "arm64"


def test_inspect_not_found_maps_404(client):
    # 路由層：RegistryUpstreamError(404) → HTTP 404（monkeypatch service）
    from app.services import image_registry
    from app.routers import images as images_router

    def boom(ref, **kw):
        raise image_registry.RegistryUpstreamError(404, "manifest unknown")

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(images_router.image_registry, "inspect_image", boom)
    try:
        resp = client.post("/v1/images/inspect", json={"image": "no/such:img"},
                           headers=HDRS)
        assert resp.status_code == 404
        # WORKPKG-BP1：detail 要含「找不到映像」＋請求的引用＋上游原因
        detail = resp.json()["detail"]
        assert "找不到映像" in detail
        assert "no/such:img" in detail
        assert "manifest unknown" in detail
    finally:
        monkeypatch.undo()


def test_inspect_bad_ref_maps_422(client):
    resp = client.post("/v1/images/inspect", json={"image": ""}, headers=HDRS)
    assert resp.status_code == 422


# ---------- 5. 錯誤語義（WORKPKG-BP1：不存在／私有／上游故障分流） ----------
#
# 根因：Docker Hub 對「不存在或私有」repo 的匿名 token 請求回 **401**（非 404），
# ghcr.io 等回 403；BP1 前路由把非 404 一律包成 502，使用者看到
# 「HTTP 502：registry 错误 HTTP 401」。BP1 後：上游 401/403（匿名被拒）與 404
# 同屬「找不到映像或需登入」→ HTTP 404；平台鉴權 401（缺 token）與上游 5xx/429
# （真故障）維持原語義。


def _router_with(monkeypatch, fake_client):
    """讓路由層用 fake client 跑真 inspect_image（端對端過 service＋router）。"""
    from app.services import image_registry
    from app.routers import images as images_router

    real = image_registry.inspect_image

    def wrapper(ref, **kw):
        kw["client"] = fake_client
        return real(ref, **kw)

    monkeypatch.setattr(images_router.image_registry, "inspect_image", wrapper)


def test_token_401_maps_404_not_found(client, monkeypatch):
    """Docker Hub 匿名 token 401（不存在／私有 repo）→ 404「找不到映像或需登入」。"""
    fake = FakeRegistryClient(token_status=401)
    _router_with(monkeypatch, fake)
    resp = client.post("/v1/images/inspect",
                       json={"image": "no-such-repo-xyz/img"}, headers=HDRS)
    assert resp.status_code == 404
    detail = resp.json()["detail"]
    assert "找不到映像或需登入" in detail
    assert "no-such-repo-xyz/img" in detail


def test_token_403_maps_404(client, monkeypatch):
    """上游 403（ghcr.io 等對不存在 repo 回 403；此處以 token 403 模擬）→ 404。"""
    fake = FakeRegistryClient(token_status=403)
    _router_with(monkeypatch, fake)
    resp = client.post("/v1/images/inspect",
                       json={"image": "no-such-repo-xyz/img"}, headers=HDRS)
    assert resp.status_code == 404
    assert "找不到映像或需登入" in resp.json()["detail"]


def test_manifest_401_maps_404(client, monkeypatch):
    """token 成功但 manifest 401（私有映像）→ 404。"""
    fake = FakeRegistryClient(manifest_status=401)
    _router_with(monkeypatch, fake)
    resp = client.post("/v1/images/inspect", json={"image": "private/img"},
                       headers=HDRS)
    assert resp.status_code == 404
    assert "找不到映像或需登入" in resp.json()["detail"]


def test_service_keeps_upstream_status_and_message():
    """service 層：token 401 → RegistryUpstreamError，status_code／message 保留。"""
    from app.services import image_registry

    fake = FakeRegistryClient(token_status=401)
    with pytest.raises(image_registry.RegistryUpstreamError) as ei:
        image_registry.inspect_image("no/such:img", client=fake)
    assert ei.value.status_code == 401
    assert ei.value.message  # BP1：message 屬性保留上游原因（路由層組語義）


def test_upstream_500_maps_502(client, monkeypatch):
    """上游 5xx＝真故障 → 502（不可混入 404）。"""
    fake = FakeRegistryClient(manifest_status=500)
    _router_with(monkeypatch, fake)
    resp = client.post("/v1/images/inspect", json={"image": "nginx"}, headers=HDRS)
    assert resp.status_code == 502
    assert "上游故障" in resp.json()["detail"]


def test_token_rate_limit_429_maps_502(client, monkeypatch):
    """Docker Hub 匿名 token 限流 429＝上游故障（可重試）→ 502，不是 404。"""
    fake = FakeRegistryClient(token_status=429)
    _router_with(monkeypatch, fake)
    resp = client.post("/v1/images/inspect", json={"image": "nginx"}, headers=HDRS)
    assert resp.status_code == 502


def test_token_non_json_maps_502(client, monkeypatch):
    """token 200 但非 JSON＝上游格式故障 → 502。"""
    fake = TokenNonJsonClient()
    _router_with(monkeypatch, fake)
    resp = client.post("/v1/images/inspect", json={"image": "nginx"}, headers=HDRS)
    assert resp.status_code == 502


def test_single_platform_manifest_flow(monkeypatch):
    """單一平台 image manifest（無 manifests 阵列）：不得因 entries 未初始化而
    NameError（BP1 前此路径回 502「name 'entries' is not defined」）。"""
    from app.services import image_registry

    fake = FakeRegistryClient(single_manifest=IMAGE_MANIFEST)
    out = image_registry.inspect_image("some/single-platform:1.0", client=fake)
    assert out["digest"] == DIGEST_AMD64      # Docker-Content-Digest 標頭為準
    assert out["index_digest"] is None        # 無 index（單平台）
    assert out["architecture"] == "amd64"
    assert out["os"] == "linux"
    assert out["compressed_size"] == 72_000_000
    assert "80/tcp" in out["exposed_ports"]


# ---------- 6. parity：backend 鏡像 vs operators 原檔 ----------


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.skipif(not INSPECTOR_SRC.exists(), reason="operators 目录不存在")
def test_image_inspector_parity():
    from app.services import image_inspector as backend_mod

    upstream = _load_module("operators_inspector_parity", INSPECTOR_SRC)
    for manifest, config, kwargs in [
        (MANIFEST_LIST, CONFIG, {"digest": DIGEST_AMD64, "image_manifest": IMAGE_MANIFEST,
                                 "architecture": "amd64", "os": "linux"}),
        (MANIFEST_LIST, None, {"digest": DIGEST_ARM64}),
    ]:
        a = backend_mod.inspect(manifest, config, **kwargs).to_dict()
        b = upstream.inspect(manifest, config, **kwargs).to_dict()
        assert a == b


# ---------- 7. 工作包 CU1：ECR 私有映像（Basic auth，免匿名 handshake） ----------


ECR_HOST = "175827184138.dkr.ecr.us-west-2.amazonaws.com"
ECR_REPO = "tenants/t-hf-test/app"
ECR_REF = f"{ECR_HOST}/{ECR_REPO}@{DIGEST_AMD64}"


class FakeECRClient:
    """ECR 流程 fake：無 auth.docker.io token；manifest/blob 帶 Basic auth。"""

    def __init__(self, *, manifest=IMAGE_MANIFEST, config=CONFIG, manifest_status=200):
        self.manifest = manifest
        self.config = config
        self.manifest_status = manifest_status
        self.requests: list[tuple[str, dict]] = []

    def get(self, url, headers=None, timeout=None, params=None):
        self.requests.append((url, dict(headers or {})))
        if "/manifests/" in url:
            if self.manifest_status != 200:
                return FakeResponse(status_code=self.manifest_status)
            return FakeResponse(self.manifest, status_code=200,
                                headers={"Docker-Content-Digest": DIGEST_AMD64})
        if "/blobs/" in url:
            return FakeResponse(self.config, status_code=200)
        return FakeResponse(status_code=404)


def test_ecr_host_detection():
    from app.services.image_registry import is_ecr_host

    assert is_ecr_host(ECR_HOST)
    assert is_ecr_host(ECR_HOST.upper())
    assert not is_ecr_host("registry-1.docker.io")
    assert not is_ecr_host("ghcr.io")
    assert not is_ecr_host("127.0.0.1:5000")


def test_ecr_ref_parses_to_ecr_host():
    from app.services.image_registry import parse_image_ref

    host, repo, tag, dig = parse_image_ref(ECR_REF)
    assert host == ECR_HOST
    assert repo == ECR_REPO
    assert tag is None
    assert dig == DIGEST_AMD64


def test_ecr_inspect_uses_basic_auth(monkeypatch):
    """ECR host：跳過匿名 Bearer handshake，用注入的 token_provider 走 Basic auth。"""
    from app.services import image_registry

    image_registry._ECR_BASIC_CACHE.clear()
    fake = FakeECRClient()
    calls = {"token": 0}

    def fake_provider():
        calls["token"] += 1
        return "AWS:***"

    out = image_registry.inspect_image(ECR_REF, client=fake,
                                       ecr_token_provider=fake_provider)
    image_registry._ECR_BASIC_CACHE.clear()
    assert out["digest"] == DIGEST_AMD64
    assert out["registry"] == ECR_HOST
    assert out["repository"] == ECR_REPO
    assert calls["token"] == 1
    # 不打 auth.docker.io token（ECR 略過匿名 handshake）
    assert not any("auth.docker.io" in u for u, _ in fake.requests)
    # manifest / blob 请求都带 Basic auth 标头
    auth_headers = [h.get("Authorization") for url, h in fake.requests
                    if "/manifests/" in url or "/blobs/" in url]
    assert auth_headers and all(a.startswith("Basic ") for a in auth_headers)


def test_ecr_basic_auth_header_format(monkeypatch):
    """_ecr_basic_auth：token_provider 回原始 token → Basic base64 标头，且快取。"""
    from app.services import image_registry

    image_registry._ECR_BASIC_CACHE.clear()
    calls = {"n": 0}

    def provider():
        calls["n"] += 1
        return "AWS:***"

    clock = {"t": 0.0}
    hdr = image_registry._ecr_basic_auth(ECR_HOST, token_provider=provider,
                                         now=lambda: clock["t"])
    import base64
    assert hdr.startswith("Basic ")
    assert base64.b64decode(hdr.split(" ", 1)[1]).decode() == "AWS:***"
    # 第二次呼叫命中快取，不再打 provider
    image_registry._ecr_basic_auth(ECR_HOST, token_provider=provider,
                                   now=lambda: clock["t"] + 1)
    assert calls["n"] == 1
    # TTL 过期后重新取
    image_registry._ecr_basic_auth(ECR_HOST, token_provider=provider,
                                   now=lambda: clock["t"] + image_registry._ECR_BASIC_TTL_S + 1)
    assert calls["n"] == 2
    image_registry._ECR_BASIC_CACHE.clear()


def test_ecr_boto3_token_single_encoded(monkeypatch):
    """WORKPKG-PR4：boto3 ``authorizationToken`` 已是 base64("AWS:<token>")——
    _ecr_basic_auth 不得再编码一次（双重编码 → ECR 401「Not Authorized」，
    Lab 实测 pb1-nginx digest ref inspect 失败根因）。"""
    import base64
    import types
    from app.services import image_registry

    image_registry._ECR_BASIC_CACHE.clear()
    raw_token = "AWS:***"
    api_token = base64.b64encode(raw_token.encode()).decode()  # boto3 回傳形式

    fake_boto3 = types.ModuleType("boto3")

    class FakeECRClient:
        def get_authorization_token(self):
            return {"authorizationData": [{"authorizationToken": api_token}]}

    fake_boto3.client = lambda *a, **k: FakeECRClient()
    monkeypatch.setitem(sys.modules, "boto3", fake_boto3)
    monkeypatch.delenv("ECR_DOCKERCONFIG_PATH", raising=False)

    hdr = image_registry._ecr_basic_auth(ECR_HOST)
    assert hdr.startswith("Basic ")
    decoded = base64.b64decode(hdr.split(" ", 1)[1]).decode()
    # 单次编码：解出来就是 AWS:<token> 原文（不是再一层 base64）
    assert decoded == raw_token
    image_registry._ECR_BASIC_CACHE.clear()


def test_ecr_manifest_404_maps_404(client):
    """路由层：ECR digest 不存在（上游 404）→ HTTP 404「找不到映像」。"""
    from app.services import image_registry
    from app.routers import images as images_router

    def boom(ref, **kw):
        raise image_registry.RegistryUpstreamError(404, "manifest unknown")

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(images_router.image_registry, "inspect_image", boom)
    try:
        resp = client.post("/v1/images/inspect", json={"image": ECR_REF},
                           headers=HDRS)
        assert resp.status_code == 404
        assert "找不到映像" in resp.json()["detail"]
    finally:
        monkeypatch.undo()
