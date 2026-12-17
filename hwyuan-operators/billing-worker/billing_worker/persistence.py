"""計費狀態持久化（任務 1.45）：SQLite store ＋ worker 同步／還原。

解决 STATUS 記載的「無持久化」缺口：worker 重啟後餘額、帳務、狀態機
不再遺失。預設後端用標準函式庫 sqlite3（零依賴）；``BillingStore`` 以
Protocol 表達，正式部署可換 Postgres（asyncpg/SQLAlchemy）而介面不變。

同步方向：
- ``sync_worker_to_store(worker, store)``：worker → store（冪等，
  整個 transaction 內取代 tenants／ledger／machine state）。
- ``load_worker_from_store(store, opencost, card)``：store → worker，
  重建 TenantBilling、ledger 與狀態機（含 grace/suspend 時間戳），
  狀態機 hook 重新綁回 worker（停機時仍會觸發 scale_down hooks）。

金额以 TEXT 存 ``Decimal`` 字串；datetime 以 ISO-8601 TEXT。
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Protocol

from .rates import RateCard
from .reconcile import OpenCostClient
from .state import BillingState, BillingStateMachine
from .worker import BillingWorker, LedgerEntry, TenantBilling

D = Decimal

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tenants (
    tenant TEXT PRIMARY KEY,
    namespace TEXT NOT NULL,
    balance TEXT NOT NULL,
    cpu_cores TEXT NOT NULL,
    mem_gb TEXT NOT NULL,
    replicas INTEGER NOT NULL,
    gpu TEXT NOT NULL,
    dedicated_instances INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant TEXT,  -- 可為 NULL：LedgerEntry 未带 tenant 欄位時以 note 解析失敗
    at TEXT NOT NULL,
    kind TEXT NOT NULL,
    amount TEXT NOT NULL,
    balance_after TEXT NOT NULL,
    note TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS machine_state (
    tenant TEXT PRIMARY KEY,
    state TEXT NOT NULL,
    grace_hours INTEGER NOT NULL,
    grace_started_at TEXT,
    suspended_at TEXT,
    notifications TEXT NOT NULL
);
"""


class BillingStore(Protocol):
    """持久化後端介面（SQLite 或 Postgres 實作同一介面）。"""

    def replace_all(
        self,
        tenants: list[TenantBilling],
        ledger: list[tuple[str, LedgerEntry]],
        machines: list[tuple[str, BillingStateMachine]],
    ) -> None: ...

    def load(self) -> tuple[list[TenantBilling], list[LedgerEntry], list[tuple[str, BillingStateMachine]]]: ...


@dataclass
class SqliteBillingStore:
    """SQLite 持久化後端。

    - ``path=":memory:"``：共用單一连接（否则每次 connect 都是新空库，
      写入即丢）；适合测试与单进程内持久。
    - ``path=<file>``：跨进程持久（每次 replace_all 即 commit）。
    """

    path: str
    _conn: sqlite3.Connection | None = field(default=None, repr=False, compare=False)

    def _get_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            if self.path != ":memory:":
                Path(self.path).parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self.path)
            conn.executescript(_SCHEMA)
            self._conn = conn
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def replace_all(self, tenants, ledger, machines) -> None:
        conn = self._get_conn()
        with conn:  # transaction：commit on success
            conn.execute("DELETE FROM tenants")
            conn.execute("DELETE FROM ledger")
            conn.execute("DELETE FROM machine_state")
            conn.executemany(
                "INSERT INTO tenants VALUES (?,?,?,?,?,?,?,?)",
                [
                    (t.tenant, t.namespace, str(t.balance), str(t.cpu_cores),
                     str(t.mem_gb), t.replicas, str(t.gpu), t.dedicated_instances)
                    for t in tenants
                ],
            )
            conn.executemany(
                "INSERT INTO ledger (tenant, at, kind, amount, balance_after, note) "
                "VALUES (?,?,?,?,?,?)",
                [(name, e.at.isoformat(), e.kind, str(e.amount),
                  str(e.balance_after), e.note) for name, e in ledger],
            )
            # name 可能为 None（note 解析不到 tenant）→ 存 NULL
            conn.executemany(
                "INSERT INTO machine_state VALUES (?,?,?,?,?,?)",
                [
                    (name, m.state.value, m.grace_hours,
                     m.grace_started_at.isoformat() if m.grace_started_at else None,
                     m.suspended_at.isoformat() if m.suspended_at else None,
                     json.dumps(m.notifications_sent))
                    for name, m in machines
                ],
            )

    def load(self):
        conn = self._get_conn()
        tenants = [
            TenantBilling(
                tenant=r[0], namespace=r[1], balance=D(r[2]),
                cpu_cores=D(r[3]), mem_gb=D(r[4]), replicas=r[5],
                gpu=D(r[6]), dedicated_instances=r[7],
            )
            for r in conn.execute("SELECT * FROM tenants")
        ]
        ledger = [
            LedgerEntry(
                at=datetime.fromisoformat(r[2]), kind=r[3], amount=D(r[4]),
                balance_after=D(r[5]), note=r[6],
            )
            for r in conn.execute(
                "SELECT id, tenant, at, kind, amount, balance_after, note "
                "FROM ledger ORDER BY id"
            )
        ]
        machines = [
            (r[0], _machine_from_row(r))
            for r in conn.execute("SELECT * FROM machine_state")
        ]
        return tenants, ledger, machines


def _machine_from_row(row) -> BillingStateMachine:
    return BillingStateMachine(
        state=BillingState(row[1]),
        grace_hours=row[2],
        grace_started_at=datetime.fromisoformat(row[3]) if row[3] else None,
        suspended_at=datetime.fromisoformat(row[4]) if row[4] else None,
        notifications_sent=json.loads(row[5]),
    )


def _tenant_from_note(note: str) -> str | None:
    """從 ledger note 解析 tenant 名（best-effort）。

    estimate／reconcile 的 note 以 tenant 名開頭（如 "alice 5min estimate"）；
    topup 的 note 為空字串，無法解析回 None（调用端可補 note 或等
    LedgerEntry 加 tenant 欄位後改为直接归属）。
    """
    if not note:
        return None
    first = note.split(" ", 1)[0]
    return first or None


def sync_worker_to_store(worker: BillingWorker, store: BillingStore) -> None:
    """把 worker 目前狀態寫入 store（冪等：每次整批取代）。

    worker 的 LedgerEntry 未带 tenant 欄位（不改既有檔的前提下），
    tenant 归属採 note 前缀解析 best-effort；解析不到時存 NULL。
    """
    pairs = [( _tenant_from_note(e.note), e) for e in worker.ledger]
    store.replace_all(
        list(worker.tenants.values()),
        pairs,
        list(worker.machines.items()),
    )


def load_worker_from_store(
    store: BillingStore,
    opencost: OpenCostClient | None = None,
    card: RateCard | None = None,
) -> BillingWorker:
    """从 store 重建 BillingWorker（重啟後的恢复路径）。

    状态机恢复后 hook 重新绑定到重建的 worker，因此后续余额转负
    仍会触发 on_scale_down hooks（1.46 停機钩子不失效）。
    """
    tenants, ledger, machines = store.load()
    worker = BillingWorker(opencost=opencost, card=card)
    for tb in tenants:
        worker.tenants[tb.tenant] = tb
        worker.machines[tb.tenant] = BillingStateMachine(
            grace_hours=72,
            on_suspend=lambda t=tb.tenant: worker._suspend(t),
            on_resume=lambda t=tb.tenant: worker._resume(t),
        )
        worker.scale_down_hooks[tb.tenant] = []
    for name, saved in machines:
        m = worker.machines.get(name)
        if m is None:
            continue
        m.state = saved.state
        m.grace_hours = saved.grace_hours
        m.grace_started_at = saved.grace_started_at
        m.suspended_at = saved.suspended_at
        m.notifications_sent = list(saved.notifications_sent)
    worker.ledger = list(ledger)
    return worker
