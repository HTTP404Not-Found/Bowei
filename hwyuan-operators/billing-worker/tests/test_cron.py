"""1.45 cron／排程入口测试（工作包 IU）：零真实网络、零集群写、零真实 OpenCost。

Fake fetch 回传真实 OpenCost 形状 fixture（与 test_opencost_real_integration.py
同源）；sqlite 用 tmp_path 文件验证跨进程持久化语义（重启后余额／ledger／
状态机延续）。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from billing_worker.cron import (
    TenantSpec,
    build_worker,
    load_tenant_specs,
    run_cli,
    run_pass,
)
from billing_worker.opencost_client import sum_namespace_cost
from billing_worker.persistence import SqliteBillingStore
from billing_worker.rates import estimate_for_period, estimate_hourly_rate

D = Decimal
FIXTURES = Path(__file__).resolve().parent / "fixtures"
AGG_NS = json.loads(
    (FIXTURES / "opencost_allocation_aggregate_ns_real.json").read_text(encoding="utf-8")
)
NOW = datetime(2026, 12, 16, 12, 0, 0, tzinfo=timezone.utc)


def fake_fetch():
    body = json.dumps(AGG_NS)
    return lambda url: (200, body)


def demo_actual() -> D:
    return sum_namespace_cost(AGG_NS, "demo")


TENANT_JSON = json.dumps(
    [{"tenant": "demo-lab", "namespace": "demo", "balance": "10.00",
      "cpu_cores": "1", "mem_gb": "2", "replicas": 3}]
)


def hourly_est() -> D:
    return estimate_for_period(
        estimate_hourly_rate(D("1"), D("2"), 3, D("0")), 60
    )


# --- TenantSpec／配置读取 ---

def test_tenant_spec_defaults_and_required():
    s = TenantSpec.from_dict({"tenant": "a", "namespace": "t-a"})
    assert s.balance == D("0") and s.cpu_cores == D("1") and s.replicas == 1
    with pytest.raises(ValueError, match="tenant"):
        TenantSpec.from_dict({"namespace": "t-a"})


def test_load_tenant_specs_file_and_inline(tmp_path):
    p = tmp_path / "tenants.json"
    p.write_text(json.dumps({"tenants": [{"tenant": "a", "namespace": "t-a"}]}), encoding="utf-8")
    assert [s.tenant for s in load_tenant_specs(str(p))] == ["a"]
    assert [s.tenant for s in load_tenant_specs(TENANT_JSON)] == ["demo-lab"]


# --- build_worker／持久化 ---

def test_build_worker_persists_and_restores_balance(tmp_path):
    db = str(tmp_path / "billing.sqlite")
    store = SqliteBillingStore(db)
    w1 = build_worker(store, "http://opencost.test", load_tenant_specs(TENANT_JSON), fetch=fake_fetch())
    run_pass(w1, store, NOW, modes=("estimate",))
    balance_after_first = w1.tenants["demo-lab"].balance
    store.close()

    # 「重启」：新 store 实例读同一文件 → 余额延续、不重复注册
    store2 = SqliteBillingStore(db)
    w2 = build_worker(store2, "http://opencost.test", load_tenant_specs(TENANT_JSON), fetch=fake_fetch())
    assert w2.tenants["demo-lab"].balance == balance_after_first
    assert balance_after_first < D("10.00")  # estimate 已扣款
    store2.close()


# --- run_pass ---

def test_run_pass_estimate_only(tmp_path):
    store = SqliteBillingStore(str(tmp_path / "b.sqlite"))
    w = build_worker(store, "http://opencost.test", load_tenant_specs(TENANT_JSON), fetch=fake_fetch())
    summary = run_pass(w, store, NOW, modes=("estimate",))
    assert summary["estimate_entries"] == 1 and summary["reconcile_entries"] == 0
    expected = D("10.00") - estimate_for_period(estimate_hourly_rate(D("1"), D("2"), 3, D("0")), 5)
    assert w.tenants["demo-lab"].balance == expected
    # 持久化：重读 store 余额一致
    tenants, ledger, _ = store.load()
    assert tenants[0].balance == expected
    assert ledger[-1].kind == "estimate"
    store.close()


def test_run_pass_reconcile_uses_real_shape_fixture(tmp_path):
    store = SqliteBillingStore(str(tmp_path / "b.sqlite"))
    w = build_worker(store, "http://opencost.test", load_tenant_specs(TENANT_JSON), fetch=fake_fetch())
    summary = run_pass(w, store, NOW, modes=("reconcile",))
    assert summary["reconcile_entries"] == 1
    actual = demo_actual()
    adjustment = actual - hourly_est()
    assert w.tenants["demo-lab"].balance == D("10.00") - adjustment
    note = w.ledger[-1].note
    assert "reconcile 1h" in note and f"actual={actual}" in note
    store.close()


def test_run_pass_both_orders_estimate_then_reconcile(tmp_path):
    store = SqliteBillingStore(str(tmp_path / "b.sqlite"))
    w = build_worker(store, "http://opencost.test", load_tenant_specs(TENANT_JSON), fetch=fake_fetch())
    run_pass(w, store, NOW, modes=("estimate", "reconcile"))
    kinds = [e.kind for e in w.ledger]
    assert kinds == ["estimate", "reconcile"]
    store.close()


def test_run_pass_invalid_mode_raises(tmp_path):
    store = SqliteBillingStore(str(tmp_path / "b.sqlite"))
    w = build_worker(store, "http://opencost.test", load_tenant_specs(TENANT_JSON), fetch=fake_fetch())
    with pytest.raises(ValueError, match="modes"):
        run_pass(w, store, NOW, modes=("bogus",))
    store.close()


# --- run_cli ---

def test_run_cli_end_to_end(tmp_path, capsys):
    db = str(tmp_path / "cli.sqlite")
    rc = run_cli(
        ["--db", db, "--opencost-url", "http://opencost.test",
         "--tenants-json", TENANT_JSON, "--modes", "both", "--now", NOW.isoformat()],
        fetch=fake_fetch(),
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "[demo-lab]" in out and "estimate" in out and "reconcile" in out
    assert Path(db).exists()
    # summary JSON 末行可解析
    summary = json.loads(out.strip().splitlines()[-1])
    assert summary["modes"] == ["estimate", "reconcile"]
    assert summary["balances"]["demo-lab"]


def test_run_cli_no_tenants_returns_2(tmp_path, capsys):
    rc = run_cli(["--db", str(tmp_path / "empty.sqlite"), "--modes", "estimate"])
    assert rc == 2
    assert "无租戶" in capsys.readouterr().err


def test_run_cli_invalid_mode_exits(tmp_path):
    with pytest.raises(SystemExit):
        run_cli(["--db", str(tmp_path / "x.sqlite"), "--modes", "bogus",
                 "--tenants-json", TENANT_JSON])
