"""映像 registry 抓取（WORKPKG-BH1：部署精靈步驟 1 真資料來源）。

任务 1.36 的 image-inspector（``app/services/image_inspector.py``，hwyuan-operators
image-inspector/inspector.py 的鏡像）是**純本地解析**：tag → digest 與
manifest/config 抓取原本由 Kata Job＋crane 執行。本模組補上 portal backend 側的
抓取端（httpx，對 Docker Hub 與一般 registry v2 API）：

1. 解析映像引用（``nginx``、``ollama/ollama:latest``、``repo@sha256:...``、
   ``ghcr.io/org/img:tag``）→ (registry host, repository, tag|digest)；
2. SSRF 守衛（``image_inspector.assert_public_host``）拒絕私網／metadata 位址；
3. Docker Hub 匿名 token（auth.docker.io）或一般 registry 的 Bearer challenge
   （WWW-Authenticate realm）取得 pull token；
4. GET manifest（Accept：manifest list v2／OCI index／docker v2 manifest），
   digest 以回應標頭 ``Docker-Content-Digest`` 為準；
5. manifest list → 選平台（預設 linux/amd64）→ 取平台 manifest 與 config blob；
6. 交给 ``image_inspector.inspect()`` 解析成 ImageInfo（digest、OS/arch、
   壓縮大小、ExposedPorts、Volumes、Healthcheck、User…）。

HTTP client 可注入（duck-typed ``get``），單元測試以 fake client 覆盖、不觸網。
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Callable, Optional
from urllib.parse import urlencode, urlsplit

from app.services import image_inspector
from app.services.image_inspector import (
    DIGEST_RE,
    InspectorError,
    assert_public_host,
)

DEFAULT_REGISTRY = "registry-1.docker.io"
DOCKER_HUB_TOKEN_URL = "https://auth.docker.io/token"
DOCKER_HUB_SERVICE = "registry.docker.io"
DEFAULT_PLATFORM = "linux/amd64"
DEFAULT_TIMEOUT_S = 20.0
# 工作包 CU1：ECR 私有映像支援。`<acct>.dkr.ecr.<region>.amazonaws.com` 是平台
# 自己的 registry（build 推送落點 ``tenants/<ns>/<image>``）；匿名存取必回 401，
# 後端以 boto3 ``get_authorization_token``（backend SA/node role 既有 ECR 權限）
# 取得 ``AWS:<token>`` 後改用 HTTP Basic 认证呼叫 registry v2 API。
ECR_HOST_RE = re.compile(
    r"^(?P<account>[0-9]{12})\.dkr\.ecr\.(?P<region>[a-z0-9-]+)\.amazonaws\.com$"
)
# Basic token 網內快取（12h 有效；快取 10 分鐘避免每次 inspect 都打 STS）。
_ECR_BASIC_CACHE: dict[str, tuple[float, str]] = {}
_ECR_BASIC_TTL_S = 600.0
# WORKPKG-CF1：Docker Hub 別名 host——這些域名不走 v2 API（docker.io 會 302
# 到行銷站回 200 HTML、無 Bearer challenge），必須正規化成 registry-1.docker.io
# 才拿得到正確的 401/404/manifest 語義。
DOCKER_HUB_ALIASES = frozenset(
    {"docker.io", "index.docker.io", "registry.hub.docker.com"}
)

MANIFEST_ACCEPT = ", ".join(
    [
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.docker.distribution.manifest.v2+json",
        "application/vnd.oci.image.manifest.v1+json",
    ]
)


class ImageRefError(InspectorError):
    """映像引用不合法（空字串、無法解析 host/repo）。"""


class RegistryUpstreamError(InspectorError):
    """registry 回傳非預期狀態（404 映像不存在、401/403 憑證、5xx…）。

    WORKPKG-BP1：保留上游原始 ``status_code`` 與 ``message``，由路由層
    （``app/routers/images.py``）決定 HTTP 語義——匿名被拒（401/403）與
    404 同屬「找不到映像或需登入」；5xx/429/格式錯誤才是「上游故障」502。
    """

    def __init__(self, status_code: int, message: str = ""):
        self.status_code = status_code
        self.message = message
        super().__init__(f"registry 错误 HTTP {status_code}：{message}" if message
                         else f"registry 错误 HTTP {status_code}")


def parse_image_ref(ref: str) -> tuple[str, str, Optional[str], Optional[str]]:
    """解析映像引用 → (registry_host, repository, tag, digest)。

    - ``nginx``                → (registry-1.docker.io, library/nginx, latest, None)
    - ``ollama/ollama:latest`` → (registry-1.docker.io, ollama/ollama, latest, None)
    - ``ghcr.io/org/img:1.2``  → (ghcr.io, org/img, 1.2, None)
    - ``repo@sha256:...``      → digest 釘選（tag 為 None）
    """
    ref = (ref or "").strip()
    if not ref:
        raise ImageRefError("映像引用不可為空")
    digest: Optional[str] = None
    if "@" in ref:
        ref, _, dig = ref.rpartition("@")
        if not DIGEST_RE.match(dig):
            raise ImageRefError(f"digest 不合法：{dig!r}")
        digest = dig
    tag: Optional[str] = None
    # tag 在最後一個「不含金斜線」的冒號之後（避開 host:port）
    head, sep, tail = ref.rpartition(":")
    if sep and "/" not in tail:
        ref, tag = head, tail
    if not ref:
        raise ImageRefError("映像引用缺少 repository")
    first = ref.split("/", 1)[0]
    if "." in first or ":" in first or first == "localhost":
        host, repo = ref.split("/", 1)
        # WORKPKG-CF1：Docker Hub 別名（docker.io／index.docker.io／
        # registry.hub.docker.com）正規化成 registry-1.docker.io，否則
        # _token_for 會打 https://docker.io/v2/ → 302 到行銷站回 200 HTML
        # （無 Bearer challenge）→「registry 認証 handshake 失敗」HTTP 200，
        # 而非真正的 401/404。單段 repo 也依 Docker Hub 慣例補 library/
        # 前綴（docker.io/n8n ≡ library/n8n）。
        if host.lower() in DOCKER_HUB_ALIASES:
            host = DEFAULT_REGISTRY
            if "/" not in repo:
                repo = f"library/{repo}"
    else:
        host = DEFAULT_REGISTRY
        repo = f"library/{ref}" if "/" not in ref else ref
    if not repo:
        raise ImageRefError("映像引用缺少 repository")
    if tag is None and digest is None:
        tag = "latest"
    return host, repo, tag, digest


def is_ecr_host(host: str) -> bool:
    """``<12碼账号>.dkr.ecr.<region>.amazonaws.com`` → True（工作包 CU1）。"""
    return bool(ECR_HOST_RE.match((host or "").strip().lower()))


def _dockerconfig_auth(host: str, path: str) -> Optional[str]:
    """從 dockerconfigjson 檔取 ``host`` 的 ``auth`` 栏位 → Basic 标头值。

    Lab 环境（IAM 明确 deny ``ecr:GetAuthorizationToken``）的凭据来源：
    ``ecr-pull``／``ecr-push-auth`` secret 挂载档（与 buildkitd 的
    ``DOCKER_CONFIG=/docker-config`` 同惯例）。

    WORKPKG-PR4：kubernetes secret volume 挂载 dockerconfigjson 时档名是
    ``.dockerconfigjson``（secret 的 key 名），不是 ``config.json``——两个
    候选名都试，避免挂载了 secret 却因档名不符静默退回 boto3 路径。
    """
    import base64
    import json
    import os

    candidates = [path]
    directory = os.path.dirname(path)
    stem = os.path.basename(path)
    if stem != ".dockerconfigjson":
        candidates.append(os.path.join(directory, ".dockerconfigjson"))
    cfg = None
    for cand in candidates:
        try:
            with open(cand, "r", encoding="utf-8") as fh:
                cfg = json.load(fh)
            break
        except (OSError, ValueError):
            continue
    if cfg is None:
        return None
    auths = cfg.get("auths") or {}
    entry = auths.get(host) or {}
    raw = entry.get("auth")
    if raw:
        return "Basic " + raw
    user, password = entry.get("username"), entry.get("password")
    if user is not None and password:
        token = base64.b64encode(f"{user}:{password}".encode()).decode()
        return "Basic " + token
    return None


def _ecr_basic_auth(host: str, *, token_provider: Optional[Callable[[], str]] = None,
                    now: Optional[Callable[[], float]] = None) -> str:
    """ECR pull 用 ``Authorization`` 標頭值（``Basic base64(AWS:<token>)``）。

    凭据来源（依序）：
    1. ``ECR_DOCKERCONFIG_PATH`` 挂载的 dockerconfigjson（Lab：IAM deny
       ``GetAuthorizationToken``，靠 ``ecr-pull``／``ecr-push-auth`` secret）；
    2. ``boto3.client('ecr').get_authorization_token()``（正式环境 node/SA 权限）；
    3. ``token_provider`` 注入（离线测试 seam）。
    10 分钟在程序内快取。
    """
    import base64
    import os
    import time

    host = host.strip().lower()
    clock = now or time.monotonic
    cached = _ECR_BASIC_CACHE.get(host)
    if cached and clock() - cached[0] < _ECR_BASIC_TTL_S:
        return cached[1]

    if token_provider is not None:
        raw = token_provider()
    else:
        dc_path = os.environ.get("ECR_DOCKERCONFIG_PATH", "/docker-config/config.json")
        header = _dockerconfig_auth(host, dc_path)
        if header:
            _ECR_BASIC_CACHE[host] = (clock(), header)
            return header
        import boto3  # lazy import：离线测试不需要

        region = ECR_HOST_RE.match(host).group("region")
        resp = boto3.client("ecr", region_name=region).get_authorization_token()
        data = (resp.get("authorizationData") or [{}])[0]
        raw = data.get("authorizationToken") or ""
        if not raw:
            raise RegistryUpstreamError(401, "ECR get_authorization_token 无 token")
        # WORKPKG-PR4（根因修正）：boto3 的 ``authorizationToken`` **已经是**
        # base64("AWS:<password>")；再 encode 一次会双重编码 → ECR 回 401
        # 「Not Authorized」（实测：pod 内双重编码 header → /v2/ 401，
        # 解码后 → 200）。先解码还原成 ``AWS:<token>`` 原文，再与
        # token_provider seam 统一走下面的单次编码。
        try:
            raw = base64.b64decode(raw).decode()
        except Exception:
            pass  # 已是原文（非 base64）→ 维持原样
    header = "Basic " + base64.b64encode(raw.encode()).decode()
    _ECR_BASIC_CACHE[host] = (clock(), header)
    return header


def _fetch_json(client: Any, url: str, *, headers: Optional[dict] = None,
                timeout_s: float = DEFAULT_TIMEOUT_S) -> Any:
    resp = client.get(url, headers=headers or {}, timeout=timeout_s)
    status = getattr(resp, "status_code", None)
    if status == 404:
        raise RegistryUpstreamError(404, "映像或 manifest 不存在")
    if status in (401, 403):
        raise RegistryUpstreamError(status, "需要認證或拒絕存取（公開映像請確認引用正確）")
    if status is None or status >= 400:
        raise RegistryUpstreamError(status or 0, f"非預期回應（status={status}）")
    return resp


def _token_for(client: Any, host: str, repo: str, *,
               timeout_s: float) -> Optional[str]:
    """取得 pull token：Docker Hub 用 auth.docker.io 匿名 token；其他 registry
    先試匿名請求，401 時依 WWW-Authenticate Bearer challenge 取 token。"""
    if host == DEFAULT_REGISTRY:
        params = urlencode({
            "service": DOCKER_HUB_SERVICE,
            "scope": f"repository:{repo}:pull",
        })
        resp = _fetch_json(client, f"{DOCKER_HUB_TOKEN_URL}?{params}", timeout_s=timeout_s)
        try:
            body = resp.json()
        except Exception:
            raise RegistryUpstreamError(0, "token 回應非 JSON")
        token = body.get("token") or body.get("access_token")
        if not token:
            raise RegistryUpstreamError(0, "token 回應缺少 token 欄位")
        return token
    # 一般 registry：先送匿名請求探 Bearer challenge
    url = f"https://{host}/v2/"
    resp = client.get(url, headers={}, timeout=timeout_s)
    status = getattr(resp, "status_code", None)
    if status in (200, 401):
        www = None
        try:
            headers = getattr(resp, "headers", {}) or {}
            www = headers.get("WWW-Authenticate") or headers.get("www-authenticate")
        except Exception:
            www = None
        if status == 401 and www and www.lower().startswith("bearer"):
            challenge = _parse_www_authenticate(www)
            realm = challenge.get("realm")
            if realm:
                assert_public_host(realm)
                params = {k: v for k, v in challenge.items() if k in ("service", "scope")}
                qs = f"?{urlencode(params)}" if params else ""
                token_resp = _fetch_json(client, f"{realm}{qs}", timeout_s=timeout_s)
                try:
                    body = token_resp.json()
                except Exception:
                    raise RegistryUpstreamError(0, "token 回應非 JSON")
                return body.get("token") or body.get("access_token")
    raise RegistryUpstreamError(status or 0, "registry 認証 handshake 失敗")


def _parse_www_authenticate(value: str) -> dict:
    """解析 ``Bearer realm="...",service="...",scope="..."``。"""
    out: dict[str, str] = {}
    for m in re.finditer(r'(\w+)="([^"]*)"', value):
        out[m.group(1).lower()] = m.group(2)
    return out


def _manifest_url(host: str, repo: str, ref: str) -> str:
    return f"https://{host}/v2/{repo}/manifests/{ref}"


def _blob_url(host: str, repo: str, digest: str) -> str:
    return f"https://{host}/v2/{repo}/blobs/{digest}"


def _get_manifest(client: Any, host: str, repo: str, ref: str, token: Optional[str],
                  *, timeout_s: float, authorization: Optional[str] = None) -> tuple[Any, Optional[str]]:
    """GET manifest → (json body, digest)。digest 優先取 Docker-Content-Digest 標頭，
    其次以 body sha256 推算。``authorization`` 給定時優先於 Bearer token
    （工作包 CU1：ECR 用 Basic auth）。"""
    headers = {"Accept": MANIFEST_ACCEPT}
    if authorization:
        headers["Authorization"] = authorization
    elif token:
        headers["Authorization"] = f"Bearer {token}"
    resp = _fetch_json(client, _manifest_url(host, repo, ref), headers=headers,
                       timeout_s=timeout_s)
    try:
        body = resp.json()
    except Exception:
        raise RegistryUpstreamError(0, "manifest 回應非 JSON")
    digest = None
    try:
        hdrs = getattr(resp, "headers", {}) or {}
        digest = hdrs.get("Docker-Content-Digest") or hdrs.get("docker-content-digest")
    except Exception:
        digest = None
    if not digest:
        raw = getattr(resp, "content", None)
        if raw is None:
            raw = json.dumps(body).encode()
        digest = "sha256:" + hashlib.sha256(raw).hexdigest()
    return body, digest


def _get_blob_json(client: Any, host: str, repo: str, digest: str,
                   token: Optional[str], *, timeout_s: float,
                   authorization: Optional[str] = None) -> Any:
    headers = {}
    if authorization:
        headers["Authorization"] = authorization
    elif token:
        headers["Authorization"] = f"Bearer {token}"
    resp = _fetch_json(client, _blob_url(host, repo, digest), headers=headers,
                       timeout_s=timeout_s)
    try:
        return resp.json()
    except Exception:
        raise RegistryUpstreamError(0, "blob 回應非 JSON")


def inspect_image(
    ref: str,
    *,
    client: Any = None,
    platform: str = DEFAULT_PLATFORM,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    ecr_token_provider: Optional[Callable[[], str]] = None,
) -> dict:
    """抓取映像 metadata 並以 image_inspector.inspect() 解析。

    回傳 dict（ImageInfo.to_dict()）＋ ``registry``／``repository``／``tag``／
    ``index_digest``（multi-platform 時的 manifest list digest）。

    工作包 CU1：``ecr_token_provider`` 為 ECR Basic auth 的離線測試 seam；
    ECR host 略過匿名 Bearer challenge（必 401），直接用平台憑據。
    """
    host, repo, tag, digest = parse_image_ref(ref)
    # 工作包 CU1：ECR host 已由 ``ECR_HOST_RE`` 限定為 AWS 域名（12 碼账号＋
    # dkr.ecr.<region>.amazonaws.com），且集群內可能經 VPC endpoint 解析到
    # 私網位址——此類 host 跳过 SSRF 私網守衛；其他 host 維持原本守衛。
    if not is_ecr_host(host):
        assert_public_host(host)  # SSRF 守衛：拒绝私网／metadata 位址

    owns_client = client is None
    if owns_client:
        import httpx  # lazy import：單側測試注入 fake client，不載入 httpx
        client = httpx.Client(timeout=timeout_s, follow_redirects=True)
    entries: list[Any] = []  # manifest list 平台條目（單一平台 manifest 時保持空；
    # WORKPKG-BP1：BP1 前未初始化，單平台路徑到 index_digest 计算处会 UnboundLocalError）
    # 工作包 CU1：ECR 私有映像——用平台自己的授权 token 走 Basic auth，
    # 不做匿名 Bearer handshake（ECR 對匿名 /v2/ 必回 401）。
    ecr_auth: Optional[str] = None
    token: Optional[str] = None
    if is_ecr_host(host):
        ecr_auth = _ecr_basic_auth(host, token_provider=ecr_token_provider)
    try:
        if not is_ecr_host(host):
            token = _token_for(client, host, repo, timeout_s=timeout_s)
        manifest_ref = digest if digest else (tag or "latest")
        manifest, content_digest = _get_manifest(
            client, host, repo, manifest_ref, token, timeout_s=timeout_s,
            authorization=ecr_auth)

        is_list = isinstance(manifest.get("manifests"), list) and bool(
            manifest.get("manifests")) or "list.v2+json" in str(
            manifest.get("mediaType") or "") or "oci.image.index" in str(
            manifest.get("mediaType") or "")

        if is_list:
            entries = image_inspector.parse_manifest_list(manifest)
            if len(entries) > 1:
                os_name, _, arch = platform.partition("/")
                selected = image_inspector.select_platform(
                    entries, architecture=arch or None, os=os_name or None)
                image_manifest, _ = _get_manifest(
                    client, host, repo, selected.digest, token, timeout_s=timeout_s,
                    authorization=ecr_auth)
                config_digest = (image_manifest.get("config") or {}).get("digest")
                config = None
                if config_digest:
                    config = _get_blob_json(
                        client, host, repo, config_digest, token, timeout_s=timeout_s,
                        authorization=ecr_auth)
                info = image_inspector.inspect(
                    manifest, config,
                    digest=selected.digest, image_manifest=image_manifest,
                    architecture=arch or None, os=os_name or None,
                )
            else:
                # 单条目 index：等同单一平台 manifest
                only = entries[0]
                image_manifest = manifest
                config_digest = (image_manifest.get("config") or {}).get("digest")
                config = None
                if config_digest:
                    config = _get_blob_json(
                        client, host, repo, config_digest, token, timeout_s=timeout_s,
                        authorization=ecr_auth)
                info = image_inspector.inspect(
                    manifest, config, digest=only.digest,
                    image_manifest=image_manifest,
                    architecture=only.architecture or None, os=only.os or None,
                )
        else:
            # 单一平台 image manifest（无 manifests 阵列）：先取 config 得
            # os/arch，再组 synthetic manifest list 走 inspect()（镜像逻辑复用）
            image_manifest = manifest
            config_digest = (image_manifest.get("config") or {}).get("digest")
            config = None
            if config_digest:
                config = _get_blob_json(
                    client, host, repo, config_digest, token, timeout_s=timeout_s,
                    authorization=ecr_auth)
            cfg = (config or {}).get("config") or {}
            arch = (config or {}).get("architecture") or "amd64"
            os_name = (config or {}).get("os") or "linux"
            layer_total = sum(
                item.get("size", 0) for item in (image_manifest.get("layers") or [])
                if isinstance(item, dict) and isinstance(item.get("size"), int))
            synthetic_list = {
                "schemaVersion": 2,
                "mediaType": "application/vnd.docker.distribution.manifest.list.v2+json",
                "manifests": [{
                    "digest": content_digest or (digest or ""),
                    "size": layer_total,
                    "platform": {"architecture": arch, "os": os_name},
                }],
            }
            info = image_inspector.inspect(
                synthetic_list, config,
                digest=content_digest or digest, image_manifest=image_manifest,
                architecture=arch, os=os_name,
            )
        out = info.to_dict()
        out["registry"] = host
        out["repository"] = repo
        out["tag"] = tag
        out["requested_ref"] = ref
        out["index_digest"] = content_digest if len(entries) > 1 else None
        out["platform_requested"] = platform
        return out
    finally:
        if owns_client:
            try:
                client.close()
            except Exception:
                pass
