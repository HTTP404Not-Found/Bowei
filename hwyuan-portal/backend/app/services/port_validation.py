"""WORKPKG-PA1: 埠驗證（app-custom-ports-plan 階段 A.2——HTTP／叢集內多埠）。

規則：
- 範圍：container_port 須為 1–65535 的整數（int 與 PortSpec／dict  alike）
- 重複：同一 (container_port, protocol) 只可出現一次（80/TCP 與 80/UDP 可共存）
- 保留埠：template_ports.SSH_PORTS（22）不可為 expose=http、不可為 primary_port
- 最多 1 個 HTTP 暴露埠：expose=http 的 PortSpec 與「int 主埠」（部署端會把
  int 主埠標 expose=http）合計 ≤ 1
- 对外埠配額：expose=tcp/udp/tls 的數量 ≤ 方案 max_external_ports
  （WORKPKG-PA4：tls 計入——SNI passthrough 同样对外；plans.yaml 權威；
  解析順序 run_options["plan"] → tenant.plan_id → DEFAULT_PLAN_ID(shared-mini)；
  都找不到才不擋）
- expose 詞彙：前端 "only-cluster" 正規化為 "none"（與 schemas.PortSpec 一致）

純函式、無 DB／網路依賴；失敗升 PortValidationError（附欄位路徑清單），
router（apps.py）轉 422。沿用 QuotaViolation 教訓：錯誤型別带结构化資訊。
"""
from __future__ import annotations

from typing import Any

from app.services.plans_data import get_plan
from app.services.quotas import DEFAULT_PLAN_ID
from app.services.template_ports import SSH_PORTS, resolve_primary_port


class PortValidationError(ValueError):
    """埠驗證失敗；``errors`` 為 {"path": ..., "message": ...} 清單。"""

    def __init__(self, errors: list[dict[str, str]]):
        self.errors = list(errors)
        super().__init__(
            "; ".join(f"{e['path']}: {e['message']}" for e in self.errors)
        )


def resolve_max_external_ports(
    plan_id: str | None = None, tenant_plan_id: str | None = None
) -> int | None:
    """解析方案 max_external_ports；找不到回落 DEFAULT_PLAN_ID（shared-mini）。

    tenant.plan_id 通常是 DB Plan.id（UUID，不在 plans.yaml）→ get_plan 找不到
    → 回落默认方案（與 quotas.resolve_plan_id 同語意）。只有 plans.yaml 整個
    壞掉（連 shared-mini 都讀不到）才回 None，由決定是否不擋。
    """
    for pid in (plan_id, tenant_plan_id):
        if not pid:
            continue
        plan = get_plan(pid)
        if plan is not None and plan.get("max_external_ports") is not None:
            return int(plan["max_external_ports"])
    plan = get_plan(DEFAULT_PLAN_ID)
    if plan is None:
        return None
    return int(plan.get("max_external_ports") or 0)


def normalize_port(p: Any) -> dict:
    """把 int／PortSpec／dict 統一成 {"container_port", "protocol", "expose"}。

    int 埠的 expose 為 None（未显式設定；部署端依主埠規則決定 http／tcp）。
    protocol 正規化为 TCP/UDP（未知值回落 TCP，與 argocd_kubectl 一致）。
    """
    if isinstance(p, bool):
        raise PortValidationError(
            [{"path": "run_options.ports", "message": f"无效埠值：{p!r}"}]
        )
    if isinstance(p, int):
        return {"container_port": p, "protocol": "TCP", "expose": None}
    if isinstance(p, dict):
        cp = p.get("container_port")
        if cp is None:
            cp = p.get("containerPort")
        if cp is None:
            cp = p.get("port")
        proto = str(p.get("protocol") or "TCP").strip().upper()
        expose = p.get("expose")
        if isinstance(expose, str):
            expose = expose.strip().lower()
            if expose == "only-cluster":  # 前端詞彙 → 後端詞彙（PA4）
                expose = "none"
    else:
        cp = getattr(p, "container_port", None)
        proto = str(getattr(p, "protocol", "TCP") or "TCP").strip().upper()
        expose = getattr(p, "expose", None)
        if isinstance(expose, str):
            expose = expose.strip().lower()
            if expose == "only-cluster":  # 前端詞彙 → 後端詞彙（PA4）
                expose = "none"
    if proto not in ("TCP", "UDP"):
        proto = "TCP"
    return {"container_port": cp, "protocol": proto, "expose": expose}


def ports_differ(old: list | None, new: list | None) -> bool:
    """新舊 ports 是否不同（正規化後比較；供 changed_fields／稽核 diff 使用）。"""
    return [normalize_port(p) for p in (old or [])] != [
        normalize_port(p) for p in (new or [])
    ]


def validate_ports(
    ports: list | None,
    max_external_ports: int | None = None,
    *,
    primary_port: int | None = None,
    plan_id: str | None = None,
    tenant_plan_id: str | None = None,
) -> None:
    """驗證 ports；失敗升 PortValidationError（附欄位路徑）。

    - int 埠不計入对外配額（部署端把非主埠標為集群內 tcp）；只有显式
      expose=tcp/udp/tls 的 PortSpec 計入 max_external_ports（PA4：tls 計入）。
    - max_external_ports 未給時由 plan_id／tenant_plan_id 解析（含默认回落）。
    """
    if max_external_ports is None:
        max_external_ports = resolve_max_external_ports(plan_id, tenant_plan_id)
    errors: list[dict[str, str]] = []
    seen: dict[tuple, int] = {}
    http_count = 0
    external_count = 0
    int_ports: list[int] = []

    for i, raw in enumerate(ports or []):
        path = f"run_options.ports[{i}]"
        n = normalize_port(raw)
        cp = n["container_port"]
        proto = n["protocol"]
        # 1) 範圍
        if not isinstance(cp, int) or isinstance(cp, bool) or not (1 <= cp <= 65535):
            errors.append(
                {
                    "path": f"{path}.container_port",
                    "message": f"埠號須為 1–65535 的整數（收到：{cp!r}）",
                }
            )
            continue
        # 2) 重複（container_port + protocol）
        key = (cp, proto)
        if key in seen:
            errors.append(
                {
                    "path": path,
                    "message": f"重复埠：{cp}/{proto}（与 ports[{seen[key]}] 相同）",
                }
            )
        else:
            seen[key] = i
        # 3) 保留埠：SSH 不可作為 HTTP 主埠
        if cp in SSH_PORTS and n["expose"] == "http":
            errors.append(
                {
                    "path": f"{path}.expose",
                    "message": f"保留埠 {cp}（SSH）不可设為 HTTP 主埠",
                }
            )
        # 4) HTTP 暴露计数（显式 expose=http）
        if n["expose"] == "http":
            http_count += 1
        # 5) 对外埠配額（显式 expose=tcp/udp/tls；WORKPKG-PA4：tls 計入——
        #    SNI passthrough 同样对外）
        if n["expose"] in ("tcp", "udp", "tls"):
            external_count += 1
        if isinstance(raw, int):
            int_ports.append(cp)

    # primary_port：保留埠檢查（不在清單內→部署端忽略改走通用規則，不擋）
    if primary_port is not None and primary_port in SSH_PORTS:
        errors.append(
            {
                "path": "run_options.primary_port",
                "message": f"保留埠 {primary_port}（SSH）不可作為主埠",
            }
        )

    # int 主埠也算一個 HTTP 暴露（部署端會標它 expose=http）
    if int_ports:
        int_primary = resolve_primary_port(int_ports, primary_port)
        if int_primary is not None:
            http_count += 1
    if http_count > 1:
        errors.append(
            {
                "path": "run_options.ports",
                "message": f"最多 1 個 HTTP 暴露埠（expose=http 或 int 主埠），现有 {http_count} 個",
            }
        )

    # 6) 对外 TCP/UDP/TLS 配額
    if max_external_ports is not None and external_count > max_external_ports:
        errors.append(
            {
                "path": "run_options.ports",
                "message": f"对外 TCP/UDP/TLS 埠数量 {external_count} 超過方案上限 {max_external_ports}",
            }
        )

    if errors:
        raise PortValidationError(errors)