"""image-inspector — hwyuan 任務 1.36 核心邏輯。

解析 OCI/Docker manifest list 與 image config，抽出結構化映像metadata
（OS、os.version、所有平台、ExposedPorts、Volumes、Env、Entrypoint、Cmd、
User、WorkingDir、Healthcheck、StopSignal、壓縮後大小），並提供 SSRF
私網位址守衛。

設計约束：
- 本模組為純本地解析，不發起任何網路請求（單元測試全部使用 fixture JSON）。
- tag → digest 解析與 manifest/config 抓取由上層 Kata Job 執行（只能連網際網路）；
  本模組提供 `assert_public_host` 供抓取端驗證目標位址，拒絕私網網段。
- 拒絕規則：
  * schemaVersion == 1（或 Docker Schema 1 指紋：無 schemaVersion 但有 fsLayers/signatures）
  * mediaType 含 "artifact"（非映像 artifact）
  * 目標位址落在 127.0.0.0/8、10.0.0.0/8、172.16.0.0/12、192.168.0.0/16、
    169.254.0.0/16、fc00::/7、::1（含 IPv4-mapped IPv6 變體）
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Optional, Sequence
from urllib.parse import urlsplit

__all__ = [
    "InspectorError",
    "InvalidManifestError",
    "UnsupportedSchemaError",
    "ArtifactManifestError",
    "AmbiguousPlatformError",
    "PlatformNotFoundError",
    "PrivateAddressError",
    "UnsafeURLError",
    "PlatformEntry",
    "ImageInfo",
    "parse_manifest_list",
    "select_platform",
    "parse_config",
    "inspect",
    "is_private_address",
    "assert_public_host",
    "DIGEST_RE",
]

DIGEST_RE = re.compile(r"^sha256:[a-f0-9]{64}$")


# ---------------------------------------------------------------------------
# 例外
# ---------------------------------------------------------------------------


class InspectorError(Exception):
    """image-inspector 所有錯誤的基類。"""


class InvalidManifestError(InspectorError):
    """manifest 結構不合法（非物件、缺 manifests、digest 不合法等）。"""


class UnsupportedSchemaError(InspectorError):
    """拒絕 Schema 1（schemaVersion == 1）或 Docker Schema 1 指紋。"""


class ArtifactManifestError(InspectorError):
    """拒絕非映像 artifact（mediaType 含 'artifact'）。"""


class AmbiguousPlatformError(InspectorError):
    """有多個平台可用卻未指定選擇條件。"""


class PlatformNotFoundError(InspectorError):
    """manifest list 中沒有符合條件的平台。"""


class PrivateAddressError(InspectorError):
    """SSRF 守衛：目標位址落在私網網段，拒絕。"""


class UnsafeURLError(InspectorError):
    """URL 通訊協定不允许、host 格式不合法或無法解析。"""


# ---------------------------------------------------------------------------
# SSRF 守衛
# ---------------------------------------------------------------------------

_PRIVATE_V4_NETWORKS = (
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("169.254.0.0/16"),
)
_PRIVATE_V6_NETWORKS = (
    ipaddress.ip_network("fc00::/7"),  # unique-local
    ipaddress.ip_network("::1/128"),   # loopback
)

_HOSTNAME_RE = re.compile(
    r"^(?=.{1,253}$)"
    r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?"
    r"(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*\.?$"
)


def is_private_address(host: str) -> bool:
    """判斷 IP 字面量（含 IPv4-mapped IPv6）是否落在私網網段。

    非 IP 字面量回傳 False（呼叫端應先解析再逐個檢查位址）。
    """
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    networks = (
        _PRIVATE_V4_NETWORKS if isinstance(addr, ipaddress.IPv4Address) else _PRIVATE_V6_NETWORKS
    )
    return any(addr in net for net in networks)


def _default_resolver(host: str) -> list[str]:
    """預設 DNS 解析（僅限真實執行環境使用；測試必須注入 fake resolver）。"""
    import socket

    return sorted({info[4][0] for info in socket.getaddrinfo(host, None)})


def assert_public_host(
    host: str,
    *,
    resolver: Optional[Callable[[str], Sequence[str]]] = None,
    allowed_schemes: Sequence[str] = ("http", "https"),
) -> None:
    """SSRF 守衛：斷言 host（IP 字面量、主機名或 http(s) URL）指向公開位址。

    - IP 字面量：直接比對私網網段。
    - 主機名：經 resolver（預設 DNS）解析後逐個檢查所有回覆位址；
      測試必須注入 fake resolver 以避免真實網路呼叫。
    - URL：仅允许 http/https，取 host 後套用上述規則；支援 "host:port" 形式。

    拒絕時拋 PrivateAddressError 或 UnsafeURLError。
    """
    target = str(host).strip()
    if "://" in target:
        parts = urlsplit(target)
        scheme = (parts.scheme or "").lower()
        if scheme not in allowed_schemes:
            raise UnsafeURLError(
                f"不允许的通訊協定: {parts.scheme!r}（僅允许 {', '.join(allowed_schemes)}）"
            )
        target = parts.hostname or ""
    elif target.count(":") == 1:
        # 允许 "host:port"（括號 IPv6 字面量請用 URL 或裸 IP 形式）
        head, _, port = target.partition(":")
        if port.isdigit():
            target = head
    if not target:
        raise UnsafeURLError("空 host")

    # 1) IP 字面量：直接檢查
    try:
        ipaddress.ip_address(target)
    except ValueError:
        pass
    else:
        if is_private_address(target):
            raise PrivateAddressError(f"拒絕私網位址: {target}")
        return

    # 2) 純數字/點形式（如 "0177.0.0.1"、"2130706433" 等十進位/八進位 IP 變體）
    #    不是合法 IP 字面量，直接拒絕，避免不同解析棧解讀差異造成繞過。
    if re.fullmatch(r"[0-9.]+", target):
        raise UnsafeURLError(f"不合法的 IP 字面量: {target!r}")

    # 3) 主機名：格式檢查後解析
    if not _HOSTNAME_RE.match(target):
        raise UnsafeURLError(f"不合法的主機名: {target!r}")
    resolve = resolver or _default_resolver
    addresses = list(resolve(target))
    if not addresses:
        raise UnsafeURLError(f"无法解析主机: {target}")
    for address in addresses:
        if is_private_address(address):
            raise PrivateAddressError(f"拒絕私網位址: {target} -> {address}")


# ---------------------------------------------------------------------------
# manifest / config 解析
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PlatformEntry:
    """manifest list 中的一個平台條目。"""

    digest: str
    architecture: str
    os: str
    variant: Optional[str] = None
    os_version: Optional[str] = None
    size: Optional[int] = None

    @property
    def platform_string(self) -> str:
        value = f"{self.os}/{self.architecture}"
        if self.variant:
            value += f"/{self.variant}"
        return value


def _validate_manifest(data: Any, *, what: str) -> None:
    """共同驗證：拒絕 Schema 1 與非映像 artifact。"""
    if not isinstance(data, dict):
        raise InvalidManifestError(f"{what} 必須為 JSON 物件，得到 {type(data).__name__}")
    schema_version = data.get("schemaVersion")
    if schema_version == 1:
        raise UnsupportedSchemaError(f"{what}: 拒絕 Schema 1（schemaVersion == 1）")
    if schema_version is None and ("fsLayers" in data or "signatures" in data):
        raise UnsupportedSchemaError(f"{what}: 偵測到 Docker Schema 1 指紋（fsLayers/signatures）")
    media_type = str(data.get("mediaType") or "")
    if "artifact" in media_type.lower():
        raise ArtifactManifestError(f"{what}: 拒絕非映像 artifact（mediaType={media_type}）")


def parse_manifest_list(data: Any) -> list[PlatformEntry]:
    """解析 manifest list / image index，回傳所有平台條目。"""
    _validate_manifest(data, what="manifest list")
    manifests = data.get("manifests")
    if not isinstance(manifests, list) or not manifests:
        raise InvalidManifestError("manifest list 缺少非空的 'manifests' 阵列")
    entries: list[PlatformEntry] = []
    for index, item in enumerate(manifests):
        if not isinstance(item, dict):
            raise InvalidManifestError(f"manifests[{index}] 不是物件")
        digest = item.get("digest")
        if not isinstance(digest, str) or not DIGEST_RE.match(digest):
            raise InvalidManifestError(f"manifests[{index}] digest 不合法: {digest!r}")
        platform = item.get("platform") or {}
        if not isinstance(platform, dict):
            raise InvalidManifestError(f"manifests[{index}].platform 不是物件")
        entries.append(
            PlatformEntry(
                digest=digest,
                architecture=str(platform.get("architecture") or ""),
                os=str(platform.get("os") or ""),
                variant=platform.get("variant"),
                os_version=platform.get("os.version"),
                size=item.get("size"),
            )
        )
    return entries


def select_platform(
    entries: Sequence[PlatformEntry],
    *,
    architecture: Optional[str] = None,
    os: Optional[str] = None,
    variant: Optional[str] = None,
) -> PlatformEntry:
    """依條件選擇平台；无條件且多於一個平台時拋 AmbiguousPlatformError。"""
    matches = [
        entry
        for entry in entries
        if (architecture is None or entry.architecture == architecture)
        and (os is None or entry.os == os)
        and (variant is None or entry.variant == variant)
    ]
    if not matches:
        raise PlatformNotFoundError(
            f"找不到符合條件的平台（architecture={architecture!r}, os={os!r}, variant={variant!r}）"
        )
    if architecture is None and os is None and variant is None and len(matches) > 1:
        raise AmbiguousPlatformError(f"有 {len(matches)} 個平台，必須指定 architecture/os/variant")
    return matches[0]


def parse_config(data: Any) -> dict:
    """解析 image config JSON，回傳抽出的欄位字典。"""
    _validate_manifest(data, what="config")
    config = data.get("config")
    if not isinstance(config, dict):
        raise InvalidManifestError("config 缺少 'config' 物件")
    exposed = config.get("ExposedPorts") or {}
    volumes = config.get("Volumes") or {}
    return {
        "architecture": data.get("architecture"),
        "os": data.get("os"),
        "os_version": data.get("os.version"),
        "exposed_ports": dict(exposed) if isinstance(exposed, dict) else {},
        "volumes": dict(volumes) if isinstance(volumes, dict) else {},
        "env": list(config.get("Env") or []),
        "entrypoint": config.get("Entrypoint"),
        "cmd": config.get("Cmd"),
        "user": config.get("User"),
        "working_dir": config.get("WorkingDir"),
        "healthcheck": config.get("Healthcheck"),
        "stop_signal": config.get("StopSignal"),
        "labels": dict(config.get("Labels") or {}),
    }


@dataclass
class ImageInfo:
    """結構化解析結果（含 digest）。"""

    digest: str
    schema_version: Any = None
    media_type: str = ""
    platforms: list[PlatformEntry] = field(default_factory=list)
    selected_platform: Optional[PlatformEntry] = None
    architecture: Optional[str] = None
    os: Optional[str] = None
    os_version: Optional[str] = None
    exposed_ports: dict = field(default_factory=dict)
    volumes: dict = field(default_factory=dict)
    env: list = field(default_factory=list)
    entrypoint: Optional[list] = None
    cmd: Optional[list] = None
    user: Optional[str] = None
    working_dir: Optional[str] = None
    healthcheck: Optional[dict] = None
    stop_signal: Optional[str] = None
    labels: dict = field(default_factory=dict)
    compressed_size: Optional[int] = None

    def to_dict(self) -> dict:
        return asdict(self)


def inspect(
    manifest_list: Any,
    config: Any = None,
    *,
    digest: Optional[str] = None,
    architecture: Optional[str] = None,
    os: Optional[str] = None,
    variant: Optional[str] = None,
    image_manifest: Any = None,
) -> ImageInfo:
    """主入口：manifest list（＋可選 config / image manifest）→ ImageInfo。

    - digest：被檢視映像的 digest（平台 manifest digest）；未给時使用
      所選平台條目的 digest。
    - 平台選擇：有給 config 或未给 digest 時必須能唯一選出一個平台
      （无條件且多平台 → AmbiguousPlatformError）。
    - compressed_size：預設為所選平台條目的 size（registry 回報的平台
      manifest blob 大小）；若给 image_manifest，改用其 layers 壓縮大小總和。
    """
    entries = parse_manifest_list(manifest_list)
    if digest is not None and (not isinstance(digest, str) or not DIGEST_RE.match(digest)):
        raise InvalidManifestError(f"digest 不合法: {digest!r}")

    selection_required = config is not None or digest is None
    filters_given = architecture is not None or os is not None or variant is not None
    selected: Optional[PlatformEntry] = None
    if selection_required or filters_given:
        selected = select_platform(entries, architecture=architecture, os=os, variant=variant)
    elif len(entries) == 1:
        selected = entries[0]

    info = ImageInfo(
        digest=digest if digest is not None else (selected.digest if selected else entries[0].digest),
        schema_version=manifest_list.get("schemaVersion"),
        media_type=str(manifest_list.get("mediaType") or ""),
        platforms=list(entries),
        selected_platform=selected,
    )
    if selected is not None:
        info.architecture = selected.architecture or None
        info.os = selected.os or None
        info.os_version = selected.os_version
        info.compressed_size = selected.size

    if config is not None:
        fields = parse_config(config)
        info.architecture = fields["architecture"] or info.architecture
        info.os = fields["os"] or info.os
        info.os_version = fields["os_version"] or info.os_version
        info.exposed_ports = fields["exposed_ports"]
        info.volumes = fields["volumes"]
        info.env = fields["env"]
        info.entrypoint = fields["entrypoint"]
        info.cmd = fields["cmd"]
        info.user = fields["user"]
        info.working_dir = fields["working_dir"]
        info.healthcheck = fields["healthcheck"]
        info.stop_signal = fields["stop_signal"]
        info.labels = fields["labels"]

    if image_manifest is not None:
        _validate_manifest(image_manifest, what="image manifest")
        layers = image_manifest.get("layers")
        if isinstance(layers, list):
            total = sum(
                item.get("size", 0)
                for item in layers
                if isinstance(item, dict) and isinstance(item.get("size"), int)
            )
            if total > 0:
                info.compressed_size = total

    return info