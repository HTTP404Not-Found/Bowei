"""image-importer SSRF 守衛測試（工作包 DO，修 pentest FINDING S7-1）。

純本地邏輯測試：無任何真實網路呼叫（resolver 全部注入 fake）。
對應 docs/pentest/RESULTS.md S7-1：validate_source 曾接受
``169.254.169.254:5000/metadata/latest``，build_crane_command 未做位址檢查，
且目錄內無 egress NetworkPolicy 產生器。
"""

from __future__ import annotations

import pytest
import yaml

from image_importer import (
    EGRESS_BLOCKED_CIDRS,
    ImportPlanner,
    ImportRequest,
    PathRuleError,
    PrivateAddressError,
    UnsafeURLError,
    assert_public_host,
    build_crane_command,
    build_egress_network_policy,
    extract_source_host,
    is_private_address,
    target_path,
    validate_source,
    validate_source_public,
)

D1 = "sha256:" + "a" * 64

# pentest S7-1 的原始挑釁 source
METADATA_SOURCE = "169.254.169.254:5000/metadata/latest"


def fake_resolver(mapping):
    """注入式 resolver：主機名 → 固定回覆位址列表。"""
    def _resolve(host: str):
        return list(mapping.get(host, []))
    return _resolve


# ---------------------------------------------------------------------------
# is_private_address（黑名單本體，含 S7-3 點名的邊界網段）
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "addr",
    [
        "127.0.0.1", "10.0.0.1", "172.16.0.1", "172.31.255.254",
        "192.168.1.1", "169.254.169.254", "169.254.1.1",
        "100.64.0.1", "100.127.255.254",  # CGNAT（S7-3）
        "0.0.0.0", "0.1.2.3",             # 0.0.0.0/8（S7-3）
        "::1", "fc00::1", "fd12:3456::1", "fe80::1",  # IPv6
        "::ffff:169.254.169.254", "::ffff:10.0.0.1",  # IPv4-mapped
    ],
)
def test_private_addresses_detected(addr):
    assert is_private_address(addr) is True


@pytest.mark.parametrize("addr", ["8.8.8.8", "93.184.216.34", "1.1.1.1", "2606:4700::1111"])
def test_public_addresses_pass(addr):
    assert is_private_address(addr) is False


# ---------------------------------------------------------------------------
# validate_source / validate_source_public：S7-1 原始漏洞回归
# ---------------------------------------------------------------------------


def test_metadata_source_now_rejected():
    """S7-1 回归：pentest 挑釁的 metadata source 必須被拒絕。"""
    with pytest.raises(PrivateAddressError):
        validate_source(METADATA_SOURCE)


@pytest.mark.parametrize(
    "source",
    [
        "127.0.0.1:5000/team/app",
        "10.0.0.5/team/app",
        "172.16.5.5/team/app",
        "192.168.0.1/team/app",
        "169.254.169.254/team/app",
        "100.64.0.1/team/app",
        "0.0.0.0/team/app",
        "[::1]:5000/team/app",
        "127.1/team/app",           # 十進位變體（純數字/點形式）
        "2130706433/team/app",      # 整數 IP 變體
    ],
)
def test_private_literal_sources_rejected(source):
    with pytest.raises(PathRuleError):
        validate_source(source)


@pytest.mark.parametrize(
    "source",
    [
        "docker.io/library/nginx",
        "mcr.microsoft.com/dotnet/runtime",
        "nvcr.io/nvidia/pytorch",
        "ghcr.io/owner/repo",
        "registry.corp.example:5000/team/app",
        "registry.corp.example/team/app",
    ],
)
def test_public_sources_still_accepted(source):
    """無誤殺：公開 registry 主機名與既有測試來源仍通過。"""
    validate_source(source)


def test_extract_source_host():
    assert extract_source_host("registry.corp.example:5000/team/app") == "registry.corp.example:5000"
    assert extract_source_host(METADATA_SOURCE) == "169.254.169.254:5000"


# ---------------------------------------------------------------------------
# assert_public_host：URL／host:port／resolver 注入
# ---------------------------------------------------------------------------


def test_url_form_metadata_rejected():
    with pytest.raises(PrivateAddressError):
        assert_public_host("http://169.254.169.254/latest/meta-data")


def test_disallowed_scheme_rejected():
    for url in ["file:///etc/passwd", "gopher://127.0.0.1:6379/x", "dict://10.0.0.1:6379/info"]:
        with pytest.raises(UnsafeURLError):
            assert_public_host(url)


def test_malformed_url_wrapped_as_unsafe_url_error():
    """S4-1 同类语义：畸形 URL 包成 UnsafeURLError，不抛裸 ValueError。"""
    with pytest.raises(UnsafeURLError):
        assert_public_host("http://[bad")


def test_host_port_form_metadata_rejected():
    with pytest.raises(PrivateAddressError):
        assert_public_host("169.254.169.254:5000")


def test_empty_host_rejected():
    with pytest.raises(UnsafeURLError):
        assert_public_host("   ")


def test_dns_rebinding_mixed_response_rejected():
    """S2 同款：主機名解析混合回覆（公開＋私網）→ 拒絕。"""
    resolver = fake_resolver({"evil.example": ["93.184.216.34", "169.254.169.254"]})
    with pytest.raises(PrivateAddressError):
        assert_public_host("evil.example", resolver=resolver)


def test_dns_pure_public_response_accepted():
    resolver = fake_resolver({"good.example": ["93.184.216.34"]})
    assert_public_host("good.example", resolver=resolver)  # 不抛錯


def test_unresolvable_host_rejected_with_resolver():
    resolver = fake_resolver({})
    with pytest.raises(UnsafeURLError):
        assert_public_host("nx.example", resolver=resolver)


def test_no_resolver_means_offline_literal_check_only():
    """resolver=None：主機名只做格式檢查，不發 DNS（離線測試语义）。"""
    assert_public_host("registry.corp.example")  # 不抛錯、不解析


# ---------------------------------------------------------------------------
# planner / build_crane_command 整合（命令產生層守衛）
# ---------------------------------------------------------------------------


def test_planner_rejects_metadata_source():
    planner = ImportPlanner()
    with pytest.raises(PrivateAddressError):
        planner.plan(ImportRequest(source=METADATA_SOURCE, digest=D1))


def test_build_crane_command_rejects_private_source():
    request = ImportRequest(source="10.1.2.3:5000/team/app", digest=D1)
    with pytest.raises(PrivateAddressError):
        build_crane_command(request, target_path(D1))


def test_planner_with_resolver_blocks_rebinding():
    resolver = fake_resolver({"evil.registry": ["169.254.169.254"]})
    planner = ImportPlanner(resolver=resolver)
    with pytest.raises(PrivateAddressError):
        planner.plan(ImportRequest(source="evil.registry/team/app", digest=D1))


def test_planner_with_resolver_accepts_public():
    resolver = fake_resolver({"registry.example": ["93.184.216.34"]})
    planner = ImportPlanner(resolver=resolver)
    command = planner.plan(ImportRequest(source="registry.example/team/app", digest=D1))
    assert command == f"crane pull registry.example/team/app@{D1} mirror-public/{D1}"


def test_plan_many_fail_fast_on_ssrfViolation():
    planner = ImportPlanner()
    with pytest.raises(PrivateAddressError):
        planner.plan_many([
            ImportRequest(source="docker.io/library/nginx", digest=D1),
            ImportRequest(source=METADATA_SOURCE, digest="sha256:" + "b" * 64),
        ])
    # D1 已通過驗證並記錄（與既有 fail-fast 语义一致）
    assert planner.plan(ImportRequest(source="docker.io/library/nginx", digest=D1)) is None


# ---------------------------------------------------------------------------
# egress NetworkPolicy（S7-1 第二層防護）
# ---------------------------------------------------------------------------


def test_egress_policy_blocks_private_cidrs():
    parsed = yaml.safe_load(build_egress_network_policy("import-abc123"))
    assert parsed["kind"] == "NetworkPolicy"
    assert parsed["apiVersion"] == "networking.k8s.io/v1"
    egress = parsed["spec"]["egress"]
    internet_rule = egress[0]
    block = internet_rule["to"][0]["ipBlock"]
    assert block["cidr"] == "0.0.0.0/0"
    assert block["except"] == EGRESS_BLOCKED_CIDRS
    assert "169.254.0.0/16" in block["except"]
    ports = {p["port"] for p in internet_rule["ports"]}
    assert ports == {443, 80}
    # DNS 規則限縮到 kube-system
    dns_rule = egress[1]
    assert dns_rule["to"][0]["namespaceSelector"]["matchLabels"][
        "kubernetes.io/metadata.name"] == "kube-system"
    assert {p["port"] for p in dns_rule["ports"]} == {53}
    assert parsed["spec"]["policyTypes"] == ["Egress"]


def test_egress_policy_pod_selector_targets_importer():
    parsed = yaml.safe_load(build_egress_network_policy("import-abc123", namespace="ns-1"))
    assert parsed["metadata"]["name"] == "import-abc123-egress"
    assert parsed["metadata"]["namespace"] == "ns-1"
    labels = parsed["spec"]["podSelector"]["matchLabels"]
    assert labels["app.kubernetes.io/name"] == "image-importer"
    assert labels["job-name"] == "import-abc123"


def test_egress_blocked_cidrs_consistent_with_guard():
    """黑名單一致性：每個 blocked CIDR 的樣本位址都被 is_private_address 拒絕。"""
    samples = {
        "0.0.0.0/8": "0.9.9.9",
        "10.0.0.0/8": "10.1.2.3",
        "100.64.0.0/10": "100.64.0.1",
        "127.0.0.0/8": "127.0.0.1",
        "169.254.0.0/16": "169.254.169.254",
        "172.16.0.0/12": "172.20.0.5",
        "192.168.0.0/16": "192.168.1.1",
    }
    assert sorted(EGRESS_BLOCKED_CIDRS) == sorted(samples)
    for cidr in EGRESS_BLOCKED_CIDRS:
        assert is_private_address(samples[cidr]) is True
    assert is_private_address("8.8.8.8") is False


@pytest.mark.parametrize("job_name", ["", "BAD", "a b", "-lead", "x" * 64, 'q"uote'])
def test_egress_policy_invalid_job_name_rejected(job_name):
    with pytest.raises(ValueError):
        build_egress_network_policy(job_name)


@pytest.mark.parametrize("namespace", ["", "NS", "a_b", 'q"uote'])
def test_egress_policy_invalid_namespace_rejected(namespace):
    with pytest.raises(ValueError):
        build_egress_network_policy("import-abc123", namespace=namespace)
