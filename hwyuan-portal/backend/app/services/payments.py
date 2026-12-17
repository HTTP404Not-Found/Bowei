"""1.47 金流串接：服務商介面 + Mock provider + 儲值回呼入帳＋退款。

設計：
- ``PaymentProvider`` 是金流服務商的 Protocol（create_checkout／
  verify_webhook／refund；未來接真實 provider 只需實作同介面）。
  **服務商選擇保留給使用者決定**（tasks.md 1.47［待確認服務商］），
  本檔不接任何真實廠商。
- ``MockProvider`` 為本地開發／測試用的沙箱模擬服務商：建立結帳頁、
  簽章 webhook、驗章、退款。簽章密鑰為 execution-time 隨機產生，
  **不寫入任何檔案或 repo**。
- ``process_webhook`` 為回呼入帳入口：驗章 → 找到訂單 → 錢包入帳 → 寫 AuditLog。
  以 ``event_id`` 做冪等（同一回呼重複送達不會重複入帳）。
  失敗（驗章／訂單／金額／租戶）一律先寫 ``billing.webhook_failed``
  AuditLog 再擲錯（DoD：失败流程有紀錄）。
- ``process_refund``：退款自錢包餘額扣除，寫 ``billing.refund_processed``。
- ``set_payment_provider``／``get_payment_provider``：路由層注入點。

不真接外部金流（全域規則）。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Protocol, runtime_checkable

from sqlalchemy.orm import Session

from app.models import AuditLog, Tenant


class PaymentError(Exception):
    """金流相關錯誤（驗章失敗、訂單不存在、金額不符等）。"""


@dataclass
class CheckoutSession:
    order_id: str
    tenant_id: str
    amount_cents: int
    checkout_url: str
    status: str = "pending"
    created_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )


@dataclass
class WebhookEvent:
    event_id: str
    order_id: str
    tenant_id: str
    amount_cents: int
    status: str = "paid"


@dataclass
class RefundResult:
    order_id: str
    amount_cents: int
    status: str = "refunded"
    refunded_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )


@runtime_checkable
class PaymentProvider(Protocol):
    """金流服務商介面。真實 provider（如藍新、綠界）實作同三个方法即可替換。

    **服務商選擇保留給使用者決定**（任務 1.47 標記［待確認服務商］）：
    本 skeleton 只定义介面與 MockProvider，不接任何真實廠商。
    """

    def create_checkout(
        self, *, tenant_id: str, amount_cents: int, order_id: str | None = None
    ) -> CheckoutSession: ...

    def verify_webhook(self, *, payload: dict, signature: str) -> WebhookEvent: ...

    def refund(self, *, order_id: str, amount_cents: int) -> RefundResult: ...


class MockProvider:
    """本地模擬金流服務商（測試／開發用）。

    - ``create_checkout``：建立訂單並回傳結帳 URL。
    - ``simulate_paid``：模擬使用者完成付款，回傳 (payload, signature) 供 webhook 測試。
    - ``verify_webhook``：以 HMAC-SHA256 驗章；金額與訂單比對；未知訂單拒絕。
    """

    def __init__(self) -> None:
        # execution-time 隨機密鑰；不落盤、不進版控
        self._secret = secrets.token_hex(32)
        self._orders: dict[str, CheckoutSession] = {}
        self._refunded_cents: dict[str, int] = {}

    # -- provider interface ---------------------------------------------

    def refund(self, *, order_id: str, amount_cents: int) -> RefundResult:
        """模擬退款：訂單需已付款；累計退款不得超過訂單金額。"""
        order = self._orders.get(order_id)
        if order is None:
            raise PaymentError("未知訂單")
        if order.status != "paid":
            raise PaymentError("僅已付款訂單可退款")
        if amount_cents <= 0:
            raise PaymentError("退款金額必須為正整數")
        already = self._refunded_cents.get(order_id, 0)
        if already + amount_cents > order.amount_cents:
            raise PaymentError("累計退款金額超過訂單金額")
        self._refunded_cents[order_id] = already + amount_cents
        return RefundResult(order_id=order_id, amount_cents=amount_cents)

    def get_order(self, order_id: str) -> CheckoutSession | None:
        """查詢订单（供退款路由核对归属）。"""
        return self._orders.get(order_id)

    def create_checkout(
        self, *, tenant_id: str, amount_cents: int, order_id: str | None = None
    ) -> CheckoutSession:
        if amount_cents <= 0:
            raise PaymentError("儲值金額必須為正整數")
        order_id = order_id or f"ord-{secrets.token_hex(8)}"
        session = CheckoutSession(
            order_id=order_id,
            tenant_id=tenant_id,
            amount_cents=amount_cents,
            checkout_url=f"https://mock.pay/checkout/{order_id}",
        )
        self._orders[order_id] = session
        return session

    def verify_webhook(self, *, payload: dict, signature: str) -> WebhookEvent:
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        expected = hmac.new(
            self._secret.encode(), canonical.encode(), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(expected, signature or ""):
            raise PaymentError("webhook 簽章驗證失敗")

        order_id = payload.get("order_id")
        order = self._orders.get(order_id)
        if order is None:
            raise PaymentError("未知訂單")
        if payload.get("amount_cents") != order.amount_cents:
            raise PaymentError("回呼金額與訂單金額不符")
        if payload.get("tenant_id") != order.tenant_id:
            raise PaymentError("回呼租戶與訂單租戶不符")
        return WebhookEvent(
            event_id=payload.get("event_id") or f"evt-{order_id}",
            order_id=order_id,
            tenant_id=order.tenant_id,
            amount_cents=order.amount_cents,
            status=payload.get("status", "paid"),
        )

    # -- test helpers（模拟服务端的另一侧） --------------------------------

    def simulate_paid(self, order_id: str) -> tuple[dict, str]:
        """模擬付款完成：回傳 webhook payload 與正確簽章。"""
        order = self._orders.get(order_id)
        if order is None:
            raise PaymentError("未知訂單")
        order.status = "paid"
        payload = {
            "event_id": f"evt-{order_id}-{secrets.token_hex(4)}",
            "order_id": order_id,
            "tenant_id": order.tenant_id,
            "amount_cents": order.amount_cents,
            "status": "paid",
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        signature = hmac.new(
            self._secret.encode(), canonical.encode(), hashlib.sha256
        ).hexdigest()
        return payload, signature


def checkout_topup(
    db: Session, tenant: Tenant, amount_cents: int, provider: PaymentProvider
) -> CheckoutSession:
    """建立儲值結帳（前端導向 checkout_url），並記錄 audit。"""
    if tenant.wallet is None:
        raise PaymentError("租戶錢包尚未建立")
    session = provider.create_checkout(
        tenant_id=tenant.id, amount_cents=amount_cents
    )
    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor="system",
            action="billing.checkout_created",
            target=session.order_id,
            detail={"amount_cents": amount_cents},
        )
    )
    db.commit()
    return session


def _event_already_processed(db: Session, event_id: str) -> bool:
    """冪等檢查：同一 event_id 是否已入帳（以 AuditLog 為準）。"""
    logs = db.query(AuditLog).filter(AuditLog.action == "billing.webhook_credited").all()
    return any((log.detail or {}).get("event_id") == event_id for log in logs)


def _record_webhook_failure(db: Session, payload: dict, exc: PaymentError) -> None:
    """失敗流程有紀錄（DoD 1.47）：驗章／訂單／金額失敗均寫 AuditLog。"""
    db.add(
        AuditLog(
            tenant_id=None,
            actor="system",
            action="billing.webhook_failed",
            target=payload.get("order_id"),
            detail={"reason": str(exc)},
        )
    )
    db.commit()


def process_webhook(
    db: Session, provider: PaymentProvider, *, payload: dict, signature: str
) -> Tenant:
    """webhook 回呼入帳：驗章 → 找租戶 → 入帳 → audit。冪等（event_id）。

    任何失敗（驗章、未知訂單、金額不符、租戶不存在）先寫
    ``billing.webhook_failed`` AuditLog 再擲 ``PaymentError``（DoD：
    失败流程有紀錄）。
    """
    try:
        event = provider.verify_webhook(payload=payload, signature=signature)
        if event.status != "paid":
            raise PaymentError(f"回呼事件狀態非 paid：{event.status}")

        tenant = db.query(Tenant).filter(Tenant.id == event.tenant_id).one_or_none()
        if tenant is None or tenant.wallet is None:
            raise PaymentError("租戶不存在或錢包尚未建立")
    except PaymentError as exc:
        _record_webhook_failure(db, payload, exc)
        raise

    if _event_already_processed(db, event.event_id):
        return tenant  # 重複送達：不再入帳

    tenant.wallet.balance_cents += event.amount_cents
    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor="system",
            action="billing.webhook_credited",
            target=event.order_id,
            detail={
                "event_id": event.event_id,
                "amount_cents": event.amount_cents,
                "balance_cents": tenant.wallet.balance_cents,
            },
        )
    )
    db.commit()
    db.refresh(tenant.wallet)
    return tenant


def process_refund(
    db: Session, provider: PaymentProvider, tenant: Tenant, *,
    order_id: str, amount_cents: int, reason: str,
) -> Tenant:
    """退款流程（DoD 1.47：退款有紀錄）。

    1. 訂單归属核对（provider 有 ``get_order`` 時）：訂單须属該租户。
    2. 錢包餘額够扣（退款從儲值入帳的餘額扣除；不另設退款池）。
    3. ``provider.refund``（服務商端退款）。
    4. 寫 AuditLog ``billing.refund_processed``（含 reason）。
    """
    if hasattr(provider, "get_order"):
        order = provider.get_order(order_id)
        if order is not None and order.tenant_id != tenant.id:
            raise PaymentError("訂單不屬於該租戶")
    if tenant.wallet is None:
        raise PaymentError("租戶錢包尚未建立")
    if tenant.wallet.balance_cents < amount_cents:
        raise PaymentError("錢包餘額不足以退款")

    result = provider.refund(order_id=order_id, amount_cents=amount_cents)
    tenant.wallet.balance_cents -= result.amount_cents
    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor="system",
            action="billing.refund_processed",
            target=order_id,
            detail={
                "amount_cents": result.amount_cents,
                "reason": reason,
                "balance_cents": tenant.wallet.balance_cents,
            },
        )
    )
    db.commit()
    db.refresh(tenant.wallet)
    return tenant


# ---------- provider 注入（路由層用） ----------

_provider: PaymentProvider | None = None


def set_payment_provider(provider: PaymentProvider | None) -> None:
    """注入服務商實作（測試／部署用）；``None`` 重設為延遲建立 MockProvider。"""
    global _provider
    _provider = provider


def get_payment_provider() -> PaymentProvider:
    """未注入時延遲建立 ``MockProvider``（沙箱模擬；**不接真實廠商**，
    服務商選擇保留給使用者決定——任務 1.47［待確認服務商］）。"""
    global _provider
    if _provider is None:
        _provider = MockProvider()
    return _provider
