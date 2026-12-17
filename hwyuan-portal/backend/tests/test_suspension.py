"""1.46 欠費停機狀態機：ACTIVE→LOW_BALANCE→GRACE_PERIOD→SUSPENDED→恢復。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.models import App, AppStatus, AuditLog
from app.services.suspension import BillingState, SuspensionService


def _utcnow():
    return datetime.now(timezone.utc)


def _make_app(db_session, tenant, name="web", replicas=2, subdomain=None):
    app = App(
        tenant_id=tenant.id,
        name=name,
        image="nginx:latest",
        status=AppStatus.RUNNING,
        replicas=replicas,
        subdomain=subdomain,
    )
    db_session.add(app)
    db_session.commit()
    return app


def test_initial_state_is_active(db_session, tenant):
    svc = SuspensionService()
    assert svc.record_for(tenant.id).state is BillingState.ACTIVE


def test_zero_balance_first_check_notifies_low_balance(db_session, tenant):
    svc = SuspensionService()
    state = svc.check(db_session, tenant, now=_utcnow())
    assert state is BillingState.LOW_BALANCE
    rec = svc.record_for(tenant.id)
    assert "low_balance_notice" in rec.notifications


def test_second_check_enters_grace_period(db_session, tenant):
    svc = SuspensionService()
    now = _utcnow()
    svc.check(db_session, tenant, now=now)
    state = svc.check(db_session, tenant, now=now)
    assert state is BillingState.GRACE_PERIOD
    assert svc.grace_deadline(tenant.id) == now + timedelta(hours=72)


def test_grace_period_expires_suspends_and_scales_to_zero(db_session, tenant):
    svc = SuspensionService(grace_hours=72)
    app = _make_app(db_session, tenant, replicas=3, subdomain=f"{tenant.namespace}-web")
    now = _utcnow()
    svc.check(db_session, tenant, now=now)          # LOW_BALANCE
    svc.check(db_session, tenant, now=now)          # GRACE_PERIOD
    state = svc.check(db_session, tenant, now=now + timedelta(hours=73))
    assert state is BillingState.SUSPENDED
    db_session.refresh(app)
    assert app.replicas == 0
    assert app.subdomain is None  # 撤路由


def test_grace_period_not_expired_stays_grace(db_session, tenant):
    svc = SuspensionService(grace_hours=72)
    now = _utcnow()
    svc.check(db_session, tenant, now=now)
    svc.check(db_session, tenant, now=now)
    state = svc.check(db_session, tenant, now=now + timedelta(hours=1))
    assert state is BillingState.GRACE_PERIOD


def test_suspend_writes_audit_notices(db_session, tenant):
    svc = SuspensionService(grace_hours=1)
    now = _utcnow()
    svc.check(db_session, tenant, now=now)
    svc.check(db_session, tenant, now=now)
    svc.check(db_session, tenant, now=now + timedelta(hours=2))
    logs = db_session.query(AuditLog).filter(AuditLog.action == "billing.notify").all()
    notices = [log.detail["notice"] for log in logs]
    assert notices == ["low_balance_notice", "grace_period_notice", "suspended_notice"]


def test_topup_after_suspend_restores_app_and_state(db_session, tenant):
    svc = SuspensionService(grace_hours=1)
    app = _make_app(db_session, tenant, replicas=2, subdomain=f"{tenant.namespace}-web")
    now = _utcnow()
    svc.check(db_session, tenant, now=now)
    svc.check(db_session, tenant, now=now)
    svc.check(db_session, tenant, now=now + timedelta(hours=2))
    assert svc.record_for(tenant.id).state is BillingState.SUSPENDED

    # 儲值入帳（走 payments.process_webhook 太重的路径，这里直接加余额）
    tenant.wallet.balance_cents += 500
    db_session.commit()
    state = svc.check(db_session, tenant, now=now + timedelta(hours=3))
    assert state is BillingState.ACTIVE
    db_session.refresh(app)
    assert app.replicas == 2          # 還原 replicas
    assert app.subdomain == f"{tenant.namespace}-web"  # 還原路由
    assert "resumed_notice" in svc.record_for(tenant.id).notifications


def test_positive_balance_never_suspends(db_session, tenant):
    svc = SuspensionService(grace_hours=1)
    tenant.wallet.balance_cents = 100
    db_session.commit()
    now = _utcnow()
    for i in range(5):
        state = svc.check(db_session, tenant, now=now + timedelta(hours=i))
    assert state is BillingState.ACTIVE
    assert svc.record_for(tenant.id).notifications == []


def test_check_without_wallet_raises(db_session, tenant):
    db_session.delete(tenant.wallet)
    db_session.commit()
    db_session.refresh(tenant)  # 讓 relationship 重新載入（wallet 已不存在）
    svc = SuspensionService()
    with pytest.raises(ValueError):
        svc.check(db_session, tenant)
