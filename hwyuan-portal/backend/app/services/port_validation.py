"""連接埠驗證（階段 A：自訂連接埠）。

純函式：輸入 ``RunOptions.ports``（int 或 PortSpec／dict），違規擲
:class:`PortValidationError`（含 ``field`` 路徑，供 API 回 422）。
"""
from __future__ import annotations

from typing import Any, Iterable

from app.services.template_ports import SSH_PORTS


class PortValidationError(ValueError):
    def __init__(self, field: str, message: str) -> None:
        self.field = field
        super().__init__(f"{field}: {message}")


def normalize(ports: Iterable[Any]) -> list[dict[str, Any]]:
    """int／dict／PortSpec 一律轉成 dict(container_port, protocol, expose, name)。"""
    out: list[dict[str, Any]] = []
    for p in ports or []:
        if hasattr(p, "model_dump"):
            p = p.model_dump()
        if isinstance(p, dict):
            out.append({
                "container_port": int(p.get("container_port") or p.get("containerPort") or p.get("port") or 0),
                "protocol": str(p.get("protocol") or "TCP").upper(),
                "expose": str(p.get("expose") or "none"),
                "name": p.get("name"),
            })
        else:
            # 舊格式 int：不對外（主埠由既有通用規則決定，不計入外部埠）
            out.append({"container_port": int(p), "protocol": "TCP", "expose": "legacy", "name": None})
    return out


def external_count(ports: Iterable[Any]) -> int:
    """計入方案 max_external_ports 的埠數（expose 為 tcp／udp）。"""
    return sum(1 for p in normalize(ports) if p["expose"] in ("tcp", "udp"))


def validate_ports(ports: Iterable[Any], *, max_external_ports: int | None = None,
                   other_external: int = 0) -> None:
    items = normalize(ports)
    seen: set[tuple[int, str]] = set()
    names: set[str] = set()
    http_count = 0
    for i, p in enumerate(items):
        f = f"run_options.ports[{i}]"
        if not 1 <= p["container_port"] <= 65535:
            raise PortValidationError(f, "連接埠須介於 1–65535")
        if p["protocol"] not in ("TCP", "UDP"):
            raise PortValidationError(f, "協定須為 TCP 或 UDP")
        key = (p["container_port"], p["protocol"])
        if key in seen:
            raise PortValidationError(f, f"{p['container_port']}/{p['protocol']} 重複")
        seen.add(key)
        if p["name"]:
            if p["name"] in names:
                raise PortValidationError(f, f"名稱 {p['name']} 重複")
            names.add(p["name"])
        if p["expose"] == "http":
            http_count += 1
            if p["protocol"] != "TCP":
                raise PortValidationError(f, "HTTP 對外只能使用 TCP")
            if p["container_port"] in SSH_PORTS:
                raise PortValidationError(f, "不得把 SSH 埠（22）作為 HTTP 對外埠")
        if p["expose"] == "tcp" and p["protocol"] != "TCP":
            raise PortValidationError(f, "expose=tcp 須搭配協定 TCP")
        if p["expose"] == "udp" and p["protocol"] != "UDP":
            raise PortValidationError(f, "expose=udp 須搭配協定 UDP")
    if http_count > 1:
        raise PortValidationError("run_options.ports", "每個應用最多只能有 1 個 HTTP 對外埠")
    if max_external_ports is not None:
        total = external_count(items) + other_external
        if total > max_external_ports:
            raise PortValidationError(
                "run_options.ports",
                f"對外 TCP/UDP 埠 {total} 個，超過方案上限 {max_external_ports}",
            )
