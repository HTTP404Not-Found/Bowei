"""Route 53 record interface (task 1.39 / 0.14, skeleton).

architecture.md: ``*.apps.hwyuan.uk`` is a single wildcard record on
Route 53 — individual tenant subdomains need no DNS record of their own;
``*.tcp.hwyuan.uk`` entries are created per-record by external-dns. This
module is the portal-side interface to the three delegated zones
(apps / tcp / node) with a pluggable client: tests and the offline
skeleton use :class:`InMemoryRoute53Client`; production wiring injects a
boto3-backed client authenticated via IAM role (no stored keys).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

# The three hosted zones delegated for the platform (task 0.14).
DELEGATED_ZONES: tuple[str, ...] = (
    "apps.hwyuan.uk",
    "tcp.hwyuan.uk",
    "node.hwyuan.uk",
)

# Zones served by a single wildcard record (no per-label records needed).
WILDCARD_ZONES: tuple[str, ...] = ("apps.hwyuan.uk",)


class Route53Error(ValueError):
    """Raised for invalid zone / record operations."""


@dataclass(frozen=True)
class DNSRecord:
    name: str  # e.g. "*.apps.hwyuan.uk" or "svc-1.tcp.hwyuan.uk"
    type: str  # A | AAAA | CNAME | TXT
    values: list[str] = field(default_factory=list)
    ttl: int = 300


class Route53Client(Protocol):
    def upsert_record(self, zone: str, record: DNSRecord) -> None: ...

    def delete_record(self, zone: str, name: str, record_type: str) -> None: ...

    def list_records(self, zone: str) -> list[DNSRecord]: ...


class InMemoryRoute53Client:
    """Offline skeleton: records live in-process. Production injects a
    real client (boto3 + IAM role); this class never calls AWS."""

    def __init__(self) -> None:
        self._records: dict[tuple[str, str, str], DNSRecord] = {}

    def upsert_record(self, zone: str, record: DNSRecord) -> None:
        _validate_zone(zone)
        self._records[(zone, record.name, record.type)] = record

    def delete_record(self, zone: str, name: str, record_type: str) -> None:
        _validate_zone(zone)
        self._records.pop((zone, name, record_type), None)

    def list_records(self, zone: str) -> list[DNSRecord]:
        _validate_zone(zone)
        return [r for (z, _n, _t), r in self._records.items() if z == zone]


_client: Route53Client | None = None


def set_route53_client(client: Route53Client | None) -> None:
    global _client
    _client = client


def reset_route53_client() -> None:
    """Restore the default in-memory client (used by tests)."""
    global _client
    _client = None


def get_route53_client() -> Route53Client:
    global _client
    if _client is None:
        _client = InMemoryRoute53Client()
    return _client


def _validate_zone(zone: str) -> None:
    if zone not in DELEGATED_ZONES:
        raise Route53Error(f"非委派網域：{zone}")


def ensure_wildcard_record(
    zone: str,
    values: list[str],
    record_type: str = "A",
    ttl: int = 300,
) -> DNSRecord:
    """Ensure the single wildcard record for a wildcard-served zone.

    ``*.apps.hwyuan.uk`` covers every tenant subdomain, so allocation
    (task 1.39) never creates per-label records in that zone.
    """
    _validate_zone(zone)
    if zone not in WILDCARD_ZONES:
        raise Route53Error(f"{zone} 不是萬用紀錄網域")
    record = DNSRecord(name=f"*.{zone}", type=record_type, values=list(values), ttl=ttl)
    get_route53_client().upsert_record(zone, record)
    return record


def subdomain_needs_dns_record(zone: str) -> bool:
    """True when a per-label record is required (tcp / node zones);
    False for wildcard-served zones such as apps.hwyuan.uk."""
    _validate_zone(zone)
    return zone not in WILDCARD_ZONES


def upsert_subdomain_record(
    label: str,
    zone: str,
    values: list[str],
    record_type: str = "CNAME",
    ttl: int = 300,
) -> DNSRecord | None:
    """Create/update the record for ``label.zone`` when the zone needs one.

    Returns None for wildcard-served zones (the wildcard record already
    covers every label — task 1.39 DoD and architecture.md).
    """
    _validate_zone(zone)
    if not subdomain_needs_dns_record(zone):
        return None
    record = DNSRecord(
        name=f"{label}.{zone}", type=record_type, values=list(values), ttl=ttl
    )
    get_route53_client().upsert_record(zone, record)
    return record


def delete_subdomain_record(
    label: str, zone: str, record_type: str = "CNAME"
) -> bool:
    """Delete the per-label record; returns False for wildcard zones."""
    _validate_zone(zone)
    if not subdomain_needs_dns_record(zone):
        return False
    client = get_route53_client()
    before = len(client.list_records(zone))
    client.delete_record(zone, f"{label}.{zone}", record_type)
    return len(client.list_records(zone)) < before