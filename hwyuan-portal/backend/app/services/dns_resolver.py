"""WORKPKG-PR6 P0-1：真實 DNS resolver 注入（dnspython）。

問題根因（docs/USER-JOURNEY-6-domains.md P0-1）：production lifespan 從未呼叫
``domains.set_dns_resolver``，「驗證」永遠回 failed「DNS resolver 未設定（離線環境）」。

注入範式跟隨 ``route53_boto.apply_route53_backend``／``certs_boto.apply_cert_backend``：

- ``DNS_RESOLVER_BACKEND``：``system``（/etc/resolv.conf 的 nameserver，
  即集群 CoreDNS）／``public``（1.1.1.1、8.8.8.8）／其他或未設＝不注入。
- ``DNS_RESOLVER_SERVERS``：逗號分隔 nameserver 清單，覆寫上面兩種來源
  （例 ``1.1.1.1,8.8.8.8``）。
- ``dnspython`` 延遲 import：未安裝的環境（測試）不受影響，初始化失敗時
  降級為不注入並回傳 ``none(fallback)``。

查詢一律用 FQDN（結尾加點），避免 pod ``options ndots:5`` 的 search domain
展開；TXT 回傳拼接字串（去引號），CNAME 回傳目標（保留結尾點，呼叫端自剝）。
"""
from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)

_PUBLIC_NS = ["1.1.1.1", "8.8.8.8"]


def _servers() -> list[str]:
    """Resolver server 清單：DNS_RESOLVER_SERVERS ＞ backend 來源 ＞ 備援。"""
    env = [s.strip() for s in os.environ.get("DNS_RESOLVER_SERVERS", "").split(",") if s.strip()]
    if env:
        return env
    backend = os.environ.get("DNS_RESOLVER_BACKEND", "").strip().lower()
    if backend == "public":
        return list(_PUBLIC_NS)
    # system（預設）：解析 /etc/resolv.conf 的 nameserver
    servers: list[str] = []
    try:
        with open("/etc/resolv.conf", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line.startswith("nameserver"):
                    parts = line.split()
                    if len(parts) >= 2 and parts[1]:
                        servers.append(parts[1])
    except OSError:
        logger.warning("/etc/resolv.conf 無法讀取，改用公共 resolver")
    return servers or list(_PUBLIC_NS)


def build_resolver():
    """建立 dnspython Resolver（延遲 import；測試可注入假 resolver 物件）。"""
    import dns.resolver  # noqa: PLC0415

    resolver = dns.resolver.Resolver(configure=False)
    resolver.nameservers = _servers()
    resolver.timeout = 5.0
    resolver.lifetime = 10.0
    return resolver


def make_resolver_fn(resolver):
    """把 resolver 物件包成 ``domains.set_dns_resolver`` 的 ``resolve(record, rtype)``。

    - TXT：每個 RR 的 strings 拼接（去引號）。
    - CNAME：目標（保留結尾點）。
    - NXDOMAIN／NoAnswer／逾時 → ``[]``（由呼叫端決定錯誤訊息）。
    """

    def resolve(record: str, rtype: str) -> list[str]:
        import dns.exception  # noqa: PLC0415
        import dns.resolver  # noqa: PLC0415

        fqdn = record if record.endswith(".") else record + "."
        try:
            answers = resolver.resolve(fqdn, rtype)
        except (
            dns.resolver.NXDOMAIN,
            dns.resolver.NoAnswer,
            dns.resolver.LifetimeTimeout,
            dns.exception.DNSException,
        ):
            return []
        out: list[str] = []
        for rr in answers:
            if rtype == "TXT":
                out.append(b"".join(rr.strings).decode("utf-8", "replace"))
            elif rtype == "CNAME":
                out.append(str(rr.target))
            else:
                out.append(str(rr))
        return out

    return resolve


def apply_dns_resolver_backend(backend: str | None = None) -> str:
    """把真實 DNS resolver 注入 domains 服務（lifespan 啟動鉤子）。

    回傳實際注入的 backend 名稱（供日誌／斷言）：``system``／``public``／
    ``none``（停用）／``none(fallback)``（dnspython 缺失或初始化失敗）。
    """
    backend = (backend or os.environ.get("DNS_RESOLVER_BACKEND", "none")).strip().lower()
    if backend not in ("system", "public"):
        return "none"
    try:
        import dns.resolver  # noqa: F401, PLC0415  # 延遲 import
        from app.services import domains as domains_svc

        domains_svc.set_dns_resolver(make_resolver_fn(build_resolver()))
        logger.info("DNS_RESOLVER_BACKEND=%s 已注入（nameservers=%s）", backend, _servers())
        return backend
    except Exception:  # noqa: BLE001
        logger.exception(
            "DNS_RESOLVER_BACKEND=%s 但 resolver 初始化失敗，降級為不注入", backend
        )
        return "none(fallback)"