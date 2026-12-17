"""1.47 金流（mock provider）：結帳建立、驗章、回呼入帳、冪等。"""
from __future__ import annotations

import pytest

from app.models import AuditLog, Wallet
from app.services.payments import (
    MockProvider,
    PaymentError,
    PaymentProvider,
    checkout_topup,
    process_webhook,
)


def test_mock_provider_implements_protocol():
    provider = MockProvider()
    assert isinstance(provider, PaymentProvider)


def test_create_checkout_returns_session(db_session, tenant):
    provider = MockProvider()
    session = checkout_topup(db_session, tenant, 500, provider)
    assert session.tenant_id == tenant.id
    assert session.amount_cents == 500
    assert session.checkout_url.startswith("https://mock.pay/checkout/")
    assert session.status == "pending"


def test_create_checkout_rejects_non_positive_amount(db_session, tenant):
    provider = MockProvider()
    with pytest.raises(PaymentError):
        provider.create_checkout(tenant_id=tenant.id, amount_cents=0)


def test_webhook_signature_valid_credits_wallet(db_session, tenant):
    provider = MockProvider()
    session = provider.create_checkout(tenant_id=tenant.id, amount_cents=300)
    payload, signature = provider.simulate_paid(session.order_id)

    result = process_webhook(db_session, provider, payload=payload, signature=signature)
    assert result.wallet.balance_cents == 300


def test_webhook_bad_signature_rejected(db_session, tenant):
    provider = MockProvider()
    session = provider.create_checkout(tenant_id=tenant.id, amount_cents=300)
    payload, _ = provider.simulate_paid(session.order_id)
    with pytest.raises(PaymentError):
        process_webhook(db_session, provider, payload=payload, signature="deadbeef")
    db_session.refresh(tenant.wallet)
    assert tenant.wallet.balance_cents == 0


def test_webhook_amount_mismatch_rejected(db_session, tenant):
    provider = MockProvider()
    session = provider.create_checkout(tenant_id=tenant.id, amount_cents=300)
    payload, signature = provider.simulate_paid(session.order_id)
    payload["amount_cents"] = 999  # 篡改金額（簽章已失效，直接驗章失敗）
    with pytest.raises(PaymentError):
        process_webhook(db_session, provider, payload=payload, signature=signature)


def test_webhook_unknown_order_rejected(db_session, tenant):
    provider = MockProvider()
    payload = {"order_id": "ord-nope", "tenant_id": tenant.id, "amount_cents": 1, "status": "paid"}
    with pytest.raises(PaymentError):
        provider.verify_webhook(payload=payload, signature="x")


def test_webhook_idempotent_on_replay(db_session, tenant):
    provider = MockProvider()
    session = provider.create_checkout(tenant_id=tenant.id, amount_cents=200)
    payload, signature = provider.simulate_paid(session.order_id)

    process_webhook(db_session, provider, payload=payload, signature=signature)
    process_webhook(db_session, provider, payload=payload, signature=signature)  # 重複送達
    db_session.refresh(tenant.wallet)
    assert tenant.wallet.balance_cents == 200  # 只入帳一次


def test_webhook_credited_writes_audit_log(db_session, tenant):
    provider = MockProvider()
    session = provider.create_checkout(tenant_id=tenant.id, amount_cents=150)
    payload, signature = provider.simulate_paid(session.order_id)
    process_webhook(db_session, provider, payload=payload, signature=signature)

    logs = db_session.query(AuditLog).filter(AuditLog.action == "billing.webhook_credited").all()
    assert len(logs) == 1
    assert logs[0].detail["amount_cents"] == 150


def test_checkout_topup_writes_audit_log(db_session, tenant):
    provider = MockProvider()
    checkout_topup(db_session, tenant, 100, provider)
    logs = db_session.query(AuditLog).filter(AuditLog.action == "billing.checkout_created").all()
    assert len(logs) == 1
