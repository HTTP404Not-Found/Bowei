"""1.45 cron／排程入口：預估＋對帳循環，含 SQLite 持久化（工作包 IU）。

WORKPKG-CQ 留下的未解決事項「cron 排程（每 5 分鐘預估／每小時對帳）…
部署端接線」由此模块落实：

- ``estimate`` 模式：``BillingWorker.estimate_tick`` 依 requests 預估扣款
- ``reconcile`` 模式：``BillingWorker.reconcile_tick`` 以 OpenCost 實際成本
  對帳（多退少補）
- 每个循环结束 ``sync_worker_to_store`` 写 SQLite：余额、ledger、状态机
  重启不丢（persistence.py，任务 1.45 已有）

Cron 範例（部署端，零第三方依赖）：

    */5 * * * * cd /opt/billing-worker && python3 -m billing_worker.cron --db data/billing.sqlite --opencost-url http://opencost.opencost.svc:9003 --modes estimate
    0  * * * * cd /opt/billing-worker && python3 -m billing_worker.cron --db data/billing.sqlite --opencost-url http://opencost.opencost.svc:9003 --modes reconcile

边界：
- 对账窗口只支持相对窗口（OpenCost 对绝对时间戳回 400 ``illegal window``，
  CQ 实测），默认 ``1h``。
- 本模块零集群写操作：停机 hooks（缩 0／撤路由）属 1.46
  ``suspension.attach_suspension``，默认不挂接。
- 租戶配置来自 ``--tenants-file``／``--tenants-json``；store 内既有租戶
  不被配置覆盖（余额延续），新租戶按配置注册。
  【不確定】正式租戶来源应为 portal DB（tenants／apps 表），接线时机未定。
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from .opencost_client import HttpOpenCostClient
from .persistence import (
    SqliteBillingStore,
    load_worker_from_store,
    sync_worker_to_store,
)
from .rates import RateCard
from .worker import BillingWorker, TenantBilling

D = Decimal

DEFAULT_OPPENCOST_URL = "http://127.0.0.1:9003"  # 集群内：http://opencost.opencost.svc:9003
VALID_MODES = ("estimate", "reconcile")


@dataclass(frozen=True)
class TenantSpec:
    """一个租戶的计费配置（JSON 来源）。"""

    tenant: str
    namespace: str
    balance: D = D("0")
    cpu_cores: D = D("1")
    mem_gb: D = D("2")
    replicas: int = 1
    gpu: D = D("0")
    dedicated_instances: int = 0

    @classmethod
    def from_dict(cls, raw: dict) -> "TenantSpec":
        missing = [k for k in ("tenant", "namespace") if not raw.get(k)]
        if missing:
            raise ValueError(f"tenant 配置缺少必填欄位: {missing}")
        return cls(
            tenant=str(raw["tenant"]),
            namespace=str(raw["namespace"]),
            balance=D(str(raw.get("balance", "0"))),
            cpu_cores=D(str(raw.get("cpu_cores", "1"))),
            mem_gb=D(str(raw.get("mem_gb", "2"))),
            replicas=int(raw.get("replicas", 1)),
            gpu=D(str(raw.get("gpu", "0"))),
            dedicated_instances=int(raw.get("dedicated_instances", 0)),
        )


def load_tenant_specs(source: str) -> list[TenantSpec]:
    """读取租戶配置：文件路径（存在则读文件）或 inline JSON。

    格式：``[{...}, ...]`` 或 ``{"tenants": [{...}, ...]}``。
    """
    p = Path(source)
    text = p.read_text(encoding="utf-8") if p.exists() else source
    data = json.loads(text)
    if isinstance(data, dict):
        data = data.get("tenants", [])
    if not isinstance(data, list):
        raise ValueError('tenant 配置须为 list 或 {"tenants": [...]}')
    return [TenantSpec.from_dict(item) for item in data]


def build_worker(
    store: SqliteBillingStore,
    opencost_url: str,
    specs=(),
    card: RateCard | None = None,
    fetch=None,
    cluster_id: str | None = None,
) -> BillingWorker:
    """从 store 重建 worker 并注册配置中的新租戶。

    既有租戶保留 store 内余额（不重复注册、余额不重置）；
    ``fetch`` 可注入（测试用 fake，预设真实 HTTP）。
    """
    opencost = (
        HttpOpenCostClient(opencost_url, cluster_id=cluster_id, fetch=fetch)
        if fetch
        else HttpOpenCostClient(opencost_url, cluster_id=cluster_id)
    )
    worker = load_worker_from_store(store, opencost, card)
    for s in specs:
        if s.tenant in worker.tenants:
            continue
        worker.register_tenant(
            TenantBilling(
                tenant=s.tenant,
                namespace=s.namespace,
                balance=s.balance,
                cpu_cores=s.cpu_cores,
                mem_gb=s.mem_gb,
                replicas=s.replicas,
                gpu=s.gpu,
                dedicated_instances=s.dedicated_instances,
            )
        )
    return worker


def run_pass(
    worker: BillingWorker,
    store: SqliteBillingStore,
    now: datetime,
    modes=VALID_MODES,
    hour_window: str = "1h",
) -> dict:
    """跑一轮 estimate／reconcile 并持久化；回传 summary（日志／断言用）。"""
    modes = tuple(modes)
    invalid = [m for m in modes if m not in VALID_MODES]
    if invalid:
        raise ValueError(f"未知 modes: {invalid}")
    estimate_entries = (
        worker.estimate_tick(now) if "estimate" in modes else []
    )
    reconcile_entries = (
        worker.reconcile_tick(hour_window, now) if "reconcile" in modes else []
    )
    sync_worker_to_store(worker, store)
    return {
        "now": now.isoformat(),
        "modes": list(modes),
        "hour_window": hour_window,
        "estimate_entries": len(estimate_entries),
        "reconcile_entries": len(reconcile_entries),
        "balances": {
            name: str(tb.balance)
            for name, tb in sorted(worker.tenants.items())
        },
        "states": {
            name: m.state.value
            for name, m in sorted(worker.machines.items())
        },
        "ledger_size": len(worker.ledger),
    }


def run_cli(argv=None, fetch=None, now: datetime | None = None) -> int:
    """CLI 入口；回传 process exit code（0 成功、2 无租戶）。"""
    parser = argparse.ArgumentParser(
        prog="billing_worker.cron",
        description="1.45 billing-worker cron／排程入口（estimate＋reconcile，SQLite 持久化）",
    )
    parser.add_argument(
        "--db", default="data/billing.sqlite",
        help="SQLite 路径（:memory: 亦可；默认 data/billing.sqlite）",
    )
    parser.add_argument("--opencost-url", default=DEFAULT_OPPENCOST_URL,
                        help=f"OpenCost API 位址（默认 {DEFAULT_OPPENCOST_URL}）")
    parser.add_argument("--cluster-id", default=None, help="OpenCost cluster 参数（选用）")
    parser.add_argument("--tenants-file", default=None, help="租戶配置 JSON 文件")
    parser.add_argument("--tenants-json", default=None, help="租戶配置 inline JSON")
    parser.add_argument(
        "--modes", default="both",
        help="estimate | reconcile | both（逗号分隔；默认 both）",
    )
    parser.add_argument(
        "--hour-window", default="1h",
        help="对账相对窗口（OpenCost 不支持绝对时间戳；默认 1h）",
    )
    parser.add_argument(
        "--now", default=None,
        help="ISO-8601 时间戳（回放／测试用；默认当前 UTC）",
    )
    args = parser.parse_args(argv)

    mode_str = (args.modes or "both").strip().lower()
    modes = (
        VALID_MODES
        if mode_str in ("both", "all", "")
        else tuple(m.strip() for m in mode_str.split(","))
    )
    if any(m not in VALID_MODES for m in modes):
        parser.error(f"未知 modes: {args.modes}（支持 estimate/reconcile/both）")

    source = args.tenants_file or args.tenants_json
    specs = load_tenant_specs(source) if source else []

    if now is not None:
        now_dt = now
    elif args.now:
        now_dt = datetime.fromisoformat(args.now)
    else:
        now_dt = datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)

    store = SqliteBillingStore(args.db)
    try:
        worker = build_worker(
            store, args.opencost_url, specs, fetch=fetch, cluster_id=args.cluster_id
        )
        if not worker.tenants:
            print(
                "error: 无租戶（store 为空且未提供 --tenants-file/--tenants-json）",
                file=sys.stderr,
            )
            return 2
        summary = run_pass(
            worker, store, now_dt, modes=modes, hour_window=args.hour_window
        )
        for name, tb in sorted(worker.tenants.items()):
            print(
                f"[{name}] ns={tb.namespace} balance={tb.balance} "
                f"state={worker.machines[name].state.value}"
            )
        for e in worker.ledger[-6:]:
            print(
                f"  ledger {e.at.isoformat()} {e.kind} amount={e.amount} "
                f"-> {e.balance_after}  {e.note}"
            )
        print(json.dumps(summary, ensure_ascii=False))
        return 0
    finally:
        store.close()


def main() -> None:
    raise SystemExit(run_cli())


if __name__ == "__main__":
    main()
