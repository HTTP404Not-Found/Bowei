"""Billing endpoints.

- ``GET  /v1/billing/balance``   錢包餘額（既有）。
- ``POST /v1/billing/topup``     直接入帳 stub（既有；正式路徑走 checkout＋webhook）。
- ``POST /v1/billing/checkout``  建立儲值結帳（工作包 Z／1.47）：回傳
  ``checkout_url``，前端導向服務商結帳頁。
- ``POST /v1/billing/webhook``   服務商回呼（**公開端點**，驗章在服務層）：
  入帳＋冪等；失敗寫 ``billing.webhook_failed`` AuditLog 回 400。
- ``POST /v1/billing/refund``    退款（工作包 Z／1.47）：自錢包扣除＋
  ``billing.refund_processed`` AuditLog。

Provider 注入：``app.services.payments.set_payment_provider``；預設
``MockProvider``（沙箱模擬，不接真實廠商——服務商選擇保留給使用者決定）。
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import CurrentPrincipal
from app.db import get_db
from app.models import Tenant, Wallet
from app.schemas import (
    BalanceOut,
    CheckoutOut,
    CheckoutRequest,
    RefundOut,
    RefundRequest,
    TopupRequest,
    WebhookOut,
    WebhookRequest,
)
from app.services import payments as pay_svc

router = APIRouter(prefix="/v1/billing", tags=["billing"])


def _tenant_for(principal: CurrentPrincipal, db: Session) -> Tenant:
    tenant = db.query(Tenant).filter(Tenant.cognito_sub == principal.sub).one_or_none()
    if tenant is None or tenant.wallet is None:
        raise HTTPException(status_code=404, detail="租戶尚未建立")
    return tenant


@router.get("/balance", response_model=BalanceOut)
def get_balance(principal: CurrentPrincipal, db: Session = Depends(get_db)):
    tenant = _tenant_for(principal, db)
    return BalanceOut(
        tenant_id=tenant.id,
        balance_cents=tenant.wallet.balance_cents,
        low_balance_alert_cents=tenant.wallet.low_balance_alert_cents,
    )


@router.post("/topup", response_model=BalanceOut)
def topup(body: TopupRequest, principal: CurrentPrincipal, db: Session = Depends(get_db)):
    """Stub: real top-up goes through the payment provider."""
    tenant = _tenant_for(principal, db)
    tenant.wallet.balance_cents += body.amount_cents
    db.commit()
    db.refresh(tenant.wallet)
    return BalanceOut(
        tenant_id=tenant.id,
        balance_cents=tenant.wallet.balance_cents,
        low_balance_alert_cents=tenant.wallet.low_balance_alert_cents,
    )


@router.post("/checkout", response_model=CheckoutOut)
def create_checkout(body: CheckoutRequest,
                    principal: CurrentPrincipal,
                    db: Session = Depends(get_db)):
    """建立儲值結帳（1.47）：回傳訂單與 ``checkout_url``。"""
    tenant = _tenant_for(principal, db)
    try:
        session = pay_svc.checkout_topup(
            db, tenant, body.amount_cents, pay_svc.get_payment_provider())
    except pay_svc.PaymentError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return CheckoutOut(
        order_id=session.order_id,
        checkout_url=session.checkout_url,
        amount_cents=session.amount_cents,
        status=session.status,
    )


@router.post("/webhook", response_model=WebhookOut)
def billing_webhook(body: WebhookRequest, db: Session = Depends(get_db)):
    """服務商回呼入帳（1.47）。公開端點：安全性由服務層驗章承担。

    成功入帳回 200＋新餘額；重複送達冪等（不再入帳）；任何失敗回 400
    （失敗已寫 ``billing.webhook_failed`` AuditLog）。
    """
    try:
        tenant = pay_svc.process_webhook(
            db, pay_svc.get_payment_provider(),
            payload=body.payload, signature=body.signature)
    except pay_svc.PaymentError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.refresh(tenant.wallet)
    return WebhookOut(
        credited=True,
        order_id=body.payload.get("order_id"),
        balance_cents=tenant.wallet.balance_cents,
    )


@router.post("/refund", response_model=RefundOut)
def refund(body: RefundRequest, principal: CurrentPrincipal,
           db: Session = Depends(get_db)):
    """退款（1.47）：自錢包餘額扣除，寫 ``billing.refund_processed``。"""
    tenant = _tenant_for(principal, db)
    try:
        pay_svc.process_refund(
            db, pay_svc.get_payment_provider(), tenant,
            order_id=body.order_id, amount_cents=body.amount_cents,
            reason=body.reason)
    except pay_svc.PaymentError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.refresh(tenant.wallet)
    return RefundOut(
        refunded=True,
        order_id=body.order_id,
        amount_cents=body.amount_cents,
        balance_cents=tenant.wallet.balance_cents,
    )