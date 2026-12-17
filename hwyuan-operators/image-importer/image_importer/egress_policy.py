"""importer Kata Job 的 Egress NetworkPolicy 產生器（工作包 DO，修 pentest S7-1）。

背景：image-importer 目錄原先沒有任何 NetworkPolicy 產生器（與
image-inspector 的 ``kata_job.build_egress_network_policy`` 不对称），
importer Job 的 SSRF 防護單點依赖命令層守衛。本模組補上網路層第二道防護：

- 「只出不進、僅網際網路＋DNS」：``0.0.0.0/0`` minus 私網網段黑名單
  （與 ``ssrf.py`` 的 ``EGRESS_BLOCKED_CIDRS`` 同一份，測試驗證一致性），
  僅放行 TCP 443／80 與 kube-system 的 DNS（53）。
- 本模組只產生 YAML 字串；不做 kubectl、不連叢集、不含任何金鑰。
- NetworkPolicy ipBlock 不支援 IPv6；IPv6 私網（fc00::/7、::1、fe80::/10）
  由 ``ssrf.py`` 的應用層守衛處理。
"""

from __future__ import annotations

import re

from .ssrf import EGRESS_BLOCKED_CIDRS

__all__ = [
    "DEFAULT_NAMESPACE",
    "build_egress_network_policy",
]

DEFAULT_NAMESPACE = "hwyuan-import"

_JOB_NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$")
_NAMESPACE_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$")


def _q(value: str) -> str:
    """以雙引號包裹（輸入已驗證無引號／反斜線／控制字元）。"""
    return '"' + value + '"'


def build_egress_network_policy(job_name: str, *,
                                namespace: str = DEFAULT_NAMESPACE) -> str:
    """產生 importer Job 的「只出不進、僅網際網路＋DNS」Egress NetworkPolicy。

    私網網段黑名單與 ``ssrf.EGRESS_BLOCKED_CIDRS`` 一致（含 169.254.0.0/16
    metadata、CGNAT 100.64.0.0/10、0.0.0.0/8）；DNS 放行到 kube-system
    （cluster DNS 通常是私有 service IP，無法用 ipBlock 表達「僅 DNS」，
    故以 namespaceSelector 限縮）。podSelector 以
    ``app.kubernetes.io/name: image-importer`` ＋ ``job-name`` 比對。
    """
    if not _JOB_NAME_RE.match(job_name) or len(job_name) > 63:
        raise ValueError(f"job_name 不合法: {job_name!r}")
    if not _NAMESPACE_RE.match(namespace):
        raise ValueError(f"namespace 不合法: {namespace!r}")
    lines: list[str] = []
    add = lines.append
    add("apiVersion: networking.k8s.io/v1")
    add("kind: NetworkPolicy")
    add("metadata:")
    add(f"  name: {_q(job_name + '-egress')}")
    add(f"  namespace: {_q(namespace)}")
    add("spec:")
    add("  podSelector:")
    add("    matchLabels:")
    add("      app.kubernetes.io/name: image-importer")
    add(f"      job-name: {_q(job_name)}")
    add("  policyTypes:")
    add("    - Egress")
    add("  egress:")
    add("    - to:")
    add("        - ipBlock:")
    add("            cidr: 0.0.0.0/0")
    add("            except:")
    for cidr in EGRESS_BLOCKED_CIDRS:
        add(f"              - {_q(cidr)}")
    add("      ports:")
    add("        - protocol: TCP")
    add("          port: 443")
    add("        - protocol: TCP")
    add("          port: 80")
    add("    - to:")
    add("        - namespaceSelector:")
    add("            matchLabels:")
    add("              kubernetes.io/metadata.name: kube-system")
    add("      ports:")
    add("        - protocol: UDP")
    add("          port: 53")
    add("        - protocol: TCP")
    add("          port: 53")
    return "\n".join(lines) + "\n"
