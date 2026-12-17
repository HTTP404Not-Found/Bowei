"""HttpOpenCostClient（任務 1.45）：真实 OpenCost API client。

實作 `reconcile.OpenCostClient` 協定（`namespace_cost(namespace, hour)`），
走 OpenCost cost-model 的 Allocation API：

    GET {base_url}/allocation/compute?window={hour}&aggregate=namespace

回應形狀（2026-12-16 以 Lab 集群真实 API 取樣验证，見
`tests/fixtures/opencost_allocation_*_real.json`）：

    # /allocation/compute?aggregate=namespace（真实聚合形状）
    {"code": 200,
     "data": [{"demo": {"properties": {"namespace": "demo", ...},
                        "totalCost": 0.00377, "cpuCost": ..., ...},
               ...}]}

    # /allocation（无 aggregate，真实逐列形状）：data=[{allocation_name: row, ...}]
    # 旧 mock 形状（相容保留）：{"data": [{"properties": {...}, "costs": {"totalCost": "..."}}]}

``sum_namespace_cost`` 三种形状皆收（见函数 docstring）。

設計重點：
- HTTP 層以可注入的 ``fetch(url) -> (status, body_text)`` 表達；
  預設實作用標準函式庫 urllib（真实部署用），測試注入 fake fetch，
  元件本身不依賴 requests、不發真实網路呼叫。
- 非 200 回應拋 ``OpenCostError``；呼叫端（reconcile_tick）可据此 Retry／告警。
- namespace 查無資料回傳 ``Decimal("0")``（該小時無用量），不誤報成本。
- 金额一律以 ``Decimal`` 承接（字串解析），避免 float 舍入误差。

window 参数实测限制（2026-12-16，OpenCost chart 2.5.36／appVersion 1.121.5、
collectorDataSource 模式，Lab 集群）：``window`` 只接受相对窗口
（``1h``／``today``／``yesterday``／``7d`` 等）；绝对时间戳
（如 ``2026-12-16T06:00:00Z``）回 400 ``illegal window``。client 将
``hour`` 原样传递；呼叫端（每小時對帳排程）需换算为相对窗口，
或接受 ``OpenCostError`` 并告警重试。【不確定】其他 OpenCost 版本／
数据源模式是否支持绝对窗口，留待升级时复测。
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Callable, Iterator

D = Decimal

FetchFn = Callable[[str], "tuple[int, str]"]


class OpenCostError(RuntimeError):
    """OpenCost API 呼叫失敗（非 200、JSON 解析錯誤等）。"""


def default_fetch(url: str, timeout: float = 10.0) -> tuple[int, str]:
    """真实 HTTP 抓取（標準函式庫 urllib）。回傳 (status, body)。"""
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # nosec - 只讀 GET
            return resp.status, resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:  # OpenCost 错误也会带 JSON body
        return e.code, e.read().decode("utf-8", errors="replace")


@dataclass
class HttpOpenCostClient:
    """OpenCost Allocation API client（可注入 fetch，測試用 fake）。

    - ``base_url``：cost-model API 位址（gitops platform/opencost values.yaml
      的 ``exporter.apiPort: 9003``，集群内即 ``http://opencost-opencost:9003``）。
    - ``cluster_id``：可选，带 ``cluster`` query param（多集群部署时区分）。
    - ``fetch``：``(url) -> (status, body)``；预设为 urllib 真实 HTTP。
    """

    base_url: str
    cluster_id: str | None = None
    fetch: FetchFn = field(default=default_fetch)
    calls: list[str] = field(default_factory=list)  # 记录请求 URL（测试断言用）

    def allocation_url(self, hour: str) -> str:
        qs = {"window": hour, "aggregate": "namespace"}
        if self.cluster_id:
            qs["cluster"] = self.cluster_id
        return f"{self.base_url}/allocation/compute?{urllib.parse.urlencode(qs)}"

    def namespace_cost(self, namespace: str, hour: str) -> Decimal:
        url = self.allocation_url(hour)
        self.calls.append(url)
        status, body = self.fetch(url)
        if status != 200:
            raise OpenCostError(f"OpenCost {status} for {url}: {body[:200]}")
        try:
            payload = json.loads(body)
        except json.JSONDecodeError as e:
            raise OpenCostError(f"OpenCost bad JSON for {url}: {e}") from e
        return sum_namespace_cost(payload, namespace)


def _row_total_cost(row: dict) -> object:
    """取一列的 totalCost：旧形状在 ``costs.totalCost``，真实 API 在列顶层。"""
    costs = row.get("costs")
    if isinstance(costs, dict) and "totalCost" in costs:
        return costs["totalCost"]
    return row.get("totalCost", 0)


def _iter_allocation_rows(payload: dict) -> Iterator[tuple[dict, str | None]]:
    """迭代 Allocation 回应中的 (row, key_hint)。

    支援三种形状（2026-12-16 真实取样＋旧 mock 形状）：

    1. 真实聚合／逐列形状：``data`` 为 ``[{key: row, ...}, ...]``——
       list 内含一个（或多个）以 namespace／allocation 名称为键的容器 dict；
       容器键作为 ``key_hint`` 一并回传（名称即 namespace 时可用于匹配）。
    2. 旧 mock 形状：``data`` 直接为列 list，每列含 ``properties``／``costs``。
    3. 防御性：``data`` 为单个 dict 时视同形状 1 的容器。
    """
    data = payload.get("data", [])
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        return
    for item in data:
        if not isinstance(item, dict):
            continue
        if any(k in item for k in ("properties", "costs", "totalCost")):
            yield item, None  # 形状 2：item 本身就是列
        else:
            # 形状 1／3：容器 {key: row, ...}
            for key, row in item.items():
                if isinstance(row, dict):
                    yield row, str(key)


def sum_namespace_cost(payload: dict, namespace: str) -> Decimal:
    """从 Allocation 回应中加总指定 namespace 的 totalCost。

    - ``properties.namespace`` 可能是字串或清单（OpenCost 两种形状都收）；
      容器键（真实聚合形状的 namespace 键）也参与匹配（``key_hint``）。
    - ``totalCost`` 在列顶层（真实 API）或 ``costs.totalCost``（旧 mock 形状）。
    - 多列符合时加总（例如按 cluster/service 再细分的回应）。
    - 查无资料回传 ``Decimal("0")``。
    """
    total = D("0")
    for row, hint in _iter_allocation_rows(payload):
        props = row.get("properties") or {}
        ns = props.get("namespace")
        names = ns if isinstance(ns, list) else [ns]
        if hint is not None:
            names = list(names) + [hint]
        if namespace in names:
            raw = _row_total_cost(row)
            try:
                total += D(str(raw))
            except InvalidOperation:
                raise OpenCostError(f"OpenCost bad totalCost {raw!r}") from None
    return total