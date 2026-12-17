"""image-importer SSRF 守衛（工作包 DO，修 pentest FINDING S7-1）。

背景：`validate_source` 只驗格式，會接受 ``169.254.169.254:5000/metadata/latest``
这类指向私網／metadata 位址的 source，且 `build_crane_command` 未做任何位址檢查
（docs/pentest/RESULTS.md S7-1，嚴重度：高）。

本模組提供與 image-inspector `assert_public_host` 同構的守衛：

- IP 字面量：直接比對私網網段黑名單（含 169.254.0.0/16 metadata、CGNAT、
  0.0.0.0/8、IPv6 link-local／unique-local／loopback、IPv4-mapped 變體）。
- 主機名：格式檢查後，若有注入 ``resolver`` 则逐一解析並檢查所有回覆位址
  （DNS rebinding 防护：混合回覆含私網即拒）。``resolver`` 為 None 時只做
  字面量／格式檢查（離線單元測試不發真实網路呼叫）；正式執行層（Kata Job）
  應注入真实 resolver，並由 egress NetworkPolicy（`egress_policy.py`）在網路層
  挡掉私網 CIDR 作为第二層防護。
- 純數字／點形式（如 ``0177.0.0.1``、``2130706433``）：不同解析棧解读不同，
  直接拒絕，避免繞過。
- URL 形式：僅允许 http/https，取 host 後套用上述規則；支援 "host:port"。

拒绝時拋 `PrivateAddressError` 或 `UnsafeURLError`；兩者皆為 `PathRuleError`
 subclass，維持 planner／呼叫端既有 fail-fast 捕獲语义。

本模組自身不發起任何網路請求（預設 resolver 僅在显式使用時呼叫 DNS）。
"""

from __future__ import annotations

import ipaddress
import re
import socket
from typing import Callable, Optional, Sequence
from urllib.parse import urlsplit

from .paths import PathRuleError

__all__ = [
    "PrivateAddressError",
    "UnsafeURLError",
    "EGRESS_BLOCKED_CIDRS",
    "is_private_address",
    "extract_source_host",
    "assert_public_host",
    "validate_source_public",
    "default_resolver",
]


class PrivateAddressError(PathRuleError):
    """SSRF 守衛：目標位址落在私網網段，拒絕。"""


class UnsafeURLError(PathRuleError):
    """SSRF 守衛：位址／主機名格式不合法、通訊協定不允许或无法解析。"""


# 與下方 is_private_address 的黑名單一致（egress NetworkPolicy 用同一份，
# 測試會驗證一致性）。NetworkPolicy ipBlock 不支援 IPv6，IPv6 私網
# （fc00::/7、::1、fe80::/10）由本模組的應用層守衛處理。
# 相对 image-inspector 额外涵盖 S7-3 点名的 100.64.0.0/10（CGNAT）与 0.0.0.0/8。
EGRESS_BLOCKED_CIDRS = [
    "0.0.0.0/8",
    "10.0.0.0/8",
    "100.64.0.0/10",
    "127.0.0.0/8",
    "169.254.0.0/16",
    "172.16.0.0/12",
    "192.168.0.0/16",
]

_PRIVATE_V4_NETWORKS = tuple(
    ipaddress.ip_network(cidr) for cidr in EGRESS_BLOCKED_CIDRS
)
_PRIVATE_V6_NETWORKS = (
    ipaddress.ip_network("fc00::/7"),   # unique-local
    ipaddress.ip_network("fe80::/10"),  # link-local（S7-3）
    ipaddress.ip_network("::1/128"),    # loopback
)

_HOSTNAME_RE = re.compile(
    r"^(?=.{1,253}$)"
    r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?"
    r"(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*\.?$"
)


def is_private_address(host: str) -> bool:
    """判斷 IP 字面量（含 IPv4-mapped IPv6）是否落在私網／保留網段。

    非 IP 字面量回傳 False（呼叫端應先解析再逐個檢查位址）。
    """
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    networks = (
        _PRIVATE_V4_NETWORKS if isinstance(addr, ipaddress.IPv4Address)
        else _PRIVATE_V6_NETWORKS
    )
    return any(addr in net for net in networks)


def default_resolver(host: str) -> list[str]:
    """預設 DNS 解析（僅限真實執行環境使用；單元測試必須注入 fake resolver）。"""
    return sorted({info[4][0] for info in socket.getaddrinfo(host, None)})


def extract_source_host(source: str) -> str:
    """從 registry source 引用取出主機部分。

    ``"registry.corp.example:5000/team/app"`` → ``"registry.corp.example:5000"``
    （保留 port 供 assert_public_host 剥離；此函式只切第一段）。
    """
    return source.split("/", 1)[0]


def assert_public_host(
    host: str,
    *,
    resolver: Optional[Callable[[str], Sequence[str]]] = None,
    allowed_schemes: Sequence[str] = ("http", "https"),
) -> None:
    """SSRF 守衛：斷言 host（IP 字面量、主機名、host:port 或 http(s) URL）
    指向公開位址。

    - IP 字面量：直接比對私網網段。
    - 主機名：格式檢查；有 ``resolver`` 時解析後逐個檢查所有回覆位址
      （DNS rebinding：混合回覆含私網即拒）。``resolver`` 為 None 時
      不做 DNS（離線測試语义），僅格式檢查。
    - URL：仅允许 http/https，取 host 後套用上述規則。

    拒绝時拋 PrivateAddressError 或 UnsafeURLError。
    """
    target = str(host).strip()
    if "://" in target:
        try:
            parts = urlsplit(target)
        except ValueError as exc:
            # 畸形 URL（如 "http://[bad"）：包成 UnsafeURLError，避免裸 ValueError
            raise UnsafeURLError(f"不合法的 URL: {host!r}（{exc}）") from exc
        scheme = (parts.scheme or "").lower()
        if scheme not in allowed_schemes:
            raise UnsafeURLError(
                f"不允許的通訊協定: {parts.scheme!r}（僅允許 {', '.join(allowed_schemes)}）"
            )
        try:
            target = parts.hostname or ""
        except ValueError as exc:
            raise UnsafeURLError(f"不合法的 URL: {host!r}（{exc}）") from exc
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

    # 3) 主機名：格式檢查；有 resolver 時解析並逐一位址檢查
    if not _HOSTNAME_RE.match(target):
        raise UnsafeURLError(f"不合法的主機名: {target!r}")
    if resolver is None:
        return
    addresses = list(resolver(target))
    if not addresses:
        raise UnsafeURLError(f"無法解析主機: {target}")
    for address in addresses:
        if is_private_address(address):
            raise PrivateAddressError(f"拒絕私網位址: {target} -> {address}")


def validate_source_public(
    source: str,
    *,
    resolver: Optional[Callable[[str], Sequence[str]]] = None,
) -> None:
    """對 importer source 引用套用 SSRF 守衛。

    source 格式已由 `validate_source` 驗證（``registry[:port]/path/...``）；
    本函式取出主機部分後呼叫 `assert_public_host`。

    ``resolver`` 為 None 時只做 IP 字面量與主機名格式檢查（離線语义）；
    正式執行層應注入 resolver（或依赖 egress NetworkPolicy 網路層防護）。
    """
    assert_public_host(extract_source_host(source), resolver=resolver)
