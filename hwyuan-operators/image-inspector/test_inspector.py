"""image-inspector 單元測試（任務 1.36）。

全部使用 fixture JSON；涉及 DNS 的測試注入 fake resolver，
不使用預設 resolver，因此不會有真實網路呼叫。
"""

from dataclasses import asdict

import pytest

from inspector import (
    AmbiguousPlatformError,
    ArtifactManifestError,
    ImageInfo,
    InvalidManifestError,
    PlatformNotFoundError,
    PrivateAddressError,
    UnsafeURLError,
    UnsupportedSchemaError,
    assert_public_host,
    inspect,
    is_private_address,
    parse_config,
    parse_manifest_list,
    select_platform,
)

DIGEST_AMD64_LINUX = "sha256:" + "a" * 64
DIGEST_ARM64_LINUX = "sha256:" + "b" * 64
DIGEST_AMD64_WINDOWS = "sha256:" + "c" * 64

MANIFEST_LIST = {
    "schemaVersion": 2,
    "mediaType": "application/vnd.docker.distribution.manifest.list.v2+json",
    "manifests": [
        {
            "digest": DIGEST_AMD64_LINUX,
            "size": 512,
            "platform": {"architecture": "amd64", "os": "linux"},
        },
        {
            "digest": DIGEST_ARM64_LINUX,
            "size": 480,
            "platform": {"architecture": "arm64", "os": "linux", "variant": "v8"},
        },
        {
            "digest": DIGEST_AMD64_WINDOWS,
            "size": 600,
            "platform": {"architecture": "amd64", "os": "windows", "os.version": "10.0.17763.1"},
        },
    ],
}

CONFIG_LINUX = {
    "schemaVersion": 2,
    "mediaType": "application/vnd.oci.image.config.v1+json",
    "architecture": "amd64",
    "os": "linux",
    "config": {
        "Env": ["PATH=/usr/local/bin:/usr/bin:/bin"],
        "Cmd": ["nginx", "-g", "daemon off;"],
        "Entrypoint": ["/docker-entrypoint.sh"],
        "ExposedPorts": {"80/tcp": {}, "443/tcp": {}},
        "Volumes": {"/var/cache/nginx": {}},
        "User": "nginx",
        "WorkingDir": "/etc/nginx",
        "Healthcheck": {
            "Test": ["CMD", "curl", "-fsS", "http://localhost/healthz"],
            "Interval": 30_000_000_000,
            "Timeout": 3_000_000_000,
            "Retries": 3,
        },
        "StopSignal": "SIGQUIT",
        "Labels": {"maintainer": "hwyuan-test"},
    },
    "rootfs": {"type": "layers", "diff_ids": ["sha256:" + "d" * 64]},
}

CONFIG_MINIMAL = {
    "schemaVersion": 2,
    "architecture": "arm64",
    "os": "linux",
    "config": {},
    "rootfs": {"type": "layers", "diff_ids": []},
}

SINGLE_ENTRY_LIST = {
    "schemaVersion": 2,
    "mediaType": "application/vnd.oci.image.index.v1+json",
    "manifests": [MANIFEST_LIST["manifests"][0]],
}


# ---------------------------------------------------------------------------
# 正常解析 / 平台選擇
# ---------------------------------------------------------------------------


def test_inspect_full_linux_amd64():
    info = inspect(
        MANIFEST_LIST,
        CONFIG_LINUX,
        digest=DIGEST_AMD64_LINUX,
        architecture="amd64",
        os="linux",
    )
    assert isinstance(info, ImageInfo)
    assert info.digest == DIGEST_AMD64_LINUX
    assert len(info.platforms) == 3  # 所有平台都要回報
    assert info.selected_platform is not None
    assert info.selected_platform.platform_string == "linux/amd64"
    assert info.architecture == "amd64"
    assert info.os == "linux"
    assert info.exposed_ports == {"80/tcp": {}, "443/tcp": {}}
    assert info.volumes == {"/var/cache/nginx": {}}
    assert info.env == ["PATH=/usr/local/bin:/usr/bin:/bin"]
    assert info.entrypoint == ["/docker-entrypoint.sh"]
    assert info.cmd == ["nginx", "-g", "daemon off;"]
    assert info.user == "nginx"
    assert info.working_dir == "/etc/nginx"
    assert info.stop_signal == "SIGQUIT"
    assert info.labels == {"maintainer": "hwyuan-test"}
    assert info.compressed_size == 512
    assert asdict(info)["selected_platform"]["variant"] is None


def test_healthcheck_extracted():
    info = inspect(
        MANIFEST_LIST, CONFIG_LINUX, digest=DIGEST_AMD64_LINUX, architecture="amd64", os="linux"
    )
    healthcheck = info.healthcheck
    assert healthcheck is not None
    assert healthcheck["Test"] == ["CMD", "curl", "-fsS", "http://localhost/healthz"]
    assert healthcheck["Interval"] == 30_000_000_000
    assert healthcheck["Retries"] == 3


def test_select_windows_platform_with_os_version():
    info = inspect(MANIFEST_LIST, digest=DIGEST_AMD64_WINDOWS, architecture="amd64", os="windows")
    assert info.os_version == "10.0.17763.1"
    assert info.selected_platform is not None
    assert info.selected_platform.variant is None
    assert info.compressed_size == 600


def test_select_arm64_variant():
    entries = parse_manifest_list(MANIFEST_LIST)
    entry = select_platform(entries, architecture="arm64", os="linux", variant="v8")
    assert entry.digest == DIGEST_ARM64_LINUX
    assert entry.platform_string == "linux/arm64/v8"


def test_single_platform_auto_selected():
    info = inspect(SINGLE_ENTRY_LIST, CONFIG_LINUX, digest=DIGEST_AMD64_LINUX)
    assert info.selected_platform is not None
    assert info.selected_platform.digest == DIGEST_AMD64_LINUX


def test_ambiguous_platform_raises():
    with pytest.raises(AmbiguousPlatformError):
        inspect(MANIFEST_LIST, CONFIG_LINUX, digest=DIGEST_AMD64_LINUX)


def test_platform_not_found():
    with pytest.raises(PlatformNotFoundError):
        select_platform(parse_manifest_list(MANIFEST_LIST), architecture="riscv64")


def test_digest_only_reports_all_platforms():
    info = inspect(MANIFEST_LIST, digest=DIGEST_AMD64_LINUX)
    assert info.selected_platform is None
    assert len(info.platforms) == 3
    assert info.digest == DIGEST_AMD64_LINUX
    assert info.compressed_size is None


def test_no_expose_no_volumes():
    single = {"schemaVersion": 2, "manifests": [MANIFEST_LIST["manifests"][1]]}
    info = inspect(single, CONFIG_MINIMAL, digest=DIGEST_ARM64_LINUX)
    assert info.exposed_ports == {}
    assert info.volumes == {}
    assert info.env == []
    assert info.entrypoint is None
    assert info.cmd is None
    assert info.healthcheck is None
    assert info.user is None
    assert info.working_dir is None


def test_config_os_version_from_config():
    fields = parse_config(
        {
            "schemaVersion": 2,
            "architecture": "amd64",
            "os": "windows",
            "os.version": "10.0.14393.0",
            "config": {},
        }
    )
    assert fields["os_version"] == "10.0.14393.0"


# ---------------------------------------------------------------------------
# 拒絕：Schema 1 / artifact / 不合法結構
# ---------------------------------------------------------------------------


def test_schema1_rejected():
    schema1 = {
        "schemaVersion": 1,
        "name": "library/nginx",
        "tag": "latest",
        "fsLayers": [{"blobSum": "sha256:" + "e" * 64}],
        "history": [],
        "signatures": [],
    }
    with pytest.raises(UnsupportedSchemaError):
        inspect(schema1)


def test_schema1_fingerprint_without_schema_version():
    legacy = {
        "name": "library/nginx",
        "tag": "latest",
        "fsLayers": [{"blobSum": "sha256:" + "e" * 64}],
        "signatures": [],
    }
    with pytest.raises(UnsupportedSchemaError):
        parse_manifest_list(legacy)


def test_artifact_manifest_rejected():
    artifact = dict(MANIFEST_LIST)
    artifact["mediaType"] = "application/vnd.oci.artifact.manifest.v1+json"
    artifact["artifactType"] = "application/vnd.example.thing"
    with pytest.raises(ArtifactManifestError):
        inspect(artifact)


def test_config_artifact_rejected():
    bad_config = dict(CONFIG_LINUX)
    bad_config["mediaType"] = "application/vnd.oci.artifact.config.v1+json"
    with pytest.raises(ArtifactManifestError):
        inspect(MANIFEST_LIST, bad_config, digest=DIGEST_AMD64_LINUX, architecture="amd64", os="linux")


def test_invalid_manifest_type():
    with pytest.raises(InvalidManifestError):
        parse_manifest_list(["not", "a", "dict"])
    with pytest.raises(InvalidManifestError):
        parse_manifest_list({"schemaVersion": 2, "manifests": []})
    with pytest.raises(InvalidManifestError):
        parse_manifest_list({"schemaVersion": 2, "manifests": [{"digest": "sha256:zz", "platform": {}}]})


def test_invalid_digest_argument():
    with pytest.raises(InvalidManifestError):
        inspect(MANIFEST_LIST, digest="sha256:XYZ", architecture="amd64", os="linux")


# ---------------------------------------------------------------------------
# SSRF：私網拒絕 / 公開允许
# ---------------------------------------------------------------------------

PRIVATE_IPS = [
    "127.0.0.1",
    "127.8.8.8",  # 127.0.0.0/8
    "10.0.0.1",
    "10.255.255.255",  # 10.0.0.0/8
    "172.16.0.1",
    "172.31.255.255",  # 172.16.0.0/12
    "192.168.0.1",
    "192.168.255.255",  # 192.168.0.0/16
    "169.254.169.254",  # 169.254.0.0/16（雲端 metadata）
    "fc00::1",
    "fd12:3456:789a::1",  # fc00::/7
    "::1",  # IPv6 loopback
    "::ffff:10.0.0.1",  # IPv4-mapped
    "::ffff:127.0.0.1",
]

PUBLIC_IPS = [
    "8.8.8.8",
    "1.1.1.1",
    "93.184.216.34",
    "172.15.0.1",  # 172.16/12 邊界外
    "172.32.0.1",  # 172.16/12 邊界外
    "11.0.0.1",  # 10/8 邊界外
    "192.169.1.1",  # 192.168/16 邊界外
    "2001:4860:4860::8888",
    "2606:4700:4700::1111",
]


@pytest.mark.parametrize("ip", PRIVATE_IPS)
def test_private_addresses_rejected(ip):
    assert is_private_address(ip)
    with pytest.raises(PrivateAddressError):
        assert_public_host(ip)


@pytest.mark.parametrize("ip", PUBLIC_IPS)
def test_public_addresses_allowed(ip):
    assert not is_private_address(ip)
    assert_public_host(ip)  # 不應拋错


def _fake_resolver(host):
    table = {
        "registry.example.com": ["93.184.216.34"],
        "mirror.internal.corp": ["10.1.2.3"],
        "dual.internal.corp": ["93.184.216.34", "192.168.0.9"],  # 含私網 → 拒絕
        "localhost": ["127.0.0.1"],
    }
    return table.get(host, [])


def test_hostname_public_via_resolver():
    assert_public_host("registry.example.com", resolver=_fake_resolver)
    assert_public_host("https://registry.example.com/v2/", resolver=_fake_resolver)
    assert_public_host("registry.example.com:5000", resolver=_fake_resolver)


def test_hostname_private_via_resolver():
    with pytest.raises(PrivateAddressError):
        assert_public_host("mirror.internal.corp", resolver=_fake_resolver)
    with pytest.raises(PrivateAddressError):
        assert_public_host("https://dual.internal.corp/v2/", resolver=_fake_resolver)
    with pytest.raises(PrivateAddressError):
        assert_public_host("localhost", resolver=_fake_resolver)


def test_private_url_forms_rejected():
    with pytest.raises(PrivateAddressError):
        assert_public_host("http://127.0.0.1:5000/v2/")
    with pytest.raises(PrivateAddressError):
        assert_public_host("https://[::1]/v2/")


def test_unresolvable_host():
    with pytest.raises(UnsafeURLError):
        assert_public_host("nowhere.invalid", resolver=lambda host: [])


def test_unsafe_scheme():
    with pytest.raises(UnsafeURLError):
        assert_public_host("file:///etc/passwd")
    with pytest.raises(UnsafeURLError):
        assert_public_host("gopher://registry.example.com/")


def test_ip_like_invalid_forms():
    # 十進位/八進位 IP 變體：不是合法 IP 字面量，直接拒絕（不走 DNS）
    with pytest.raises(UnsafeURLError):
        assert_public_host("0177.0.0.1")
    with pytest.raises(UnsafeURLError):
        assert_public_host("2130706433")
    with pytest.raises(UnsafeURLError):
        assert_public_host("3232235521")  # 192.168.1.1 的十進位形式