"""濫用防護路由。

- ``POST /v1/abuse/reports``            公開檢舉入口（任務 1.49，既有）。
- ``GET  /v1/abuse/high-risk-images``   高風險映像清單查詢（任務 2.3，工作包 Z）。
- ``POST /v1/abuse/check-image``        部署精靈pre-check：映像是否命中清單（任務 2.3）。
- ``POST /v1/abuse/alerts/check``       出網流量／CPU 滿載告警門檻檢制（任務 2.3）。
- ``POST /v1/account/verification/phone/start``  手機驗證：發 OTP（skeleton，不真送 SMS）。
- ``POST /v1/account/verification/phone/verify`` 手機驗證：驗 OTP。
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import CurrentPrincipal
from app.db import get_db
from app.models import AbuseReport, App, AuditLog, Tenant
from app.schemas import (
    AbuseReportCreate,
    AbuseReportOut,
    AlertCheckOut,
    AlertCheckRequest,
    CheckImageOut,
    CheckImageRequest,
    HighRiskImageOut,
    PhoneStartOut,
    PhoneStartRequest,
    PhoneVerifyOut,
    PhoneVerifyRequest,
)
from app.services import abuse as abuse_svc

router = APIRouter(prefix="/v1/abuse", tags=["abuse"])
verification_router = APIRouter(prefix="/v1/account/verification", tags=["account"])


@router.post("/reports", response_model=AbuseReportOut, status_code=201)
def create_report(body: AbuseReportCreate, db: Session = Depends(get_db)):
    """公開檢舉入口（任務 1.49；工作包 IM 收尾）。

    - ``target_app_id`` 有值時驗證應用存在（404），並記入被檢舉租戶。
    - 處理紀錄寫入 audit_logs（``abuse.report_created``，1.49 DoD）。
    - ``reporter_contact`` 可選（前端表單聯絡欄），只存 abuse_reports。
    """
    target_tenant_id = None
    if body.target_app_id:
        app = db.query(App).filter(App.id == body.target_app_id).one_or_none()
        if app is None:
            raise HTTPException(status_code=404, detail="目標應用不存在")
        target_tenant_id = app.tenant_id

    report = AbuseReport(
        reporter=body.reporter_contact,
        target_tenant_id=target_tenant_id,
        target_app_id=body.target_app_id,
        reason=body.reason,
        status="open",
    )
    db.add(report)
    db.flush()  # 取 report.id
    db.add(AuditLog(
        tenant_id=target_tenant_id,
        actor="public",
        action="abuse.report_created",
        target=report.id,
        detail={
            "target_app_id": body.target_app_id,
            "has_contact": body.reporter_contact is not None,
        },
    ))
    db.commit()
    db.refresh(report)
    return report


# ---------- 2.3 高風險映像清單（設定檔＋查詢 API） ----------

@router.get("/high-risk-images", response_model=list[HighRiskImageOut])
def list_high_risk_images():
    """回傳 ``data/abuse.yaml`` 的高風險映像清單（deny list）。

    公開端點：清單內容為通用工具名稱，供部署精靈顯示與前端提示；
    實際擋線在 ``POST /v1/apps`` 與准入層（Kyverno／image-inspector）。
    """
    return [HighRiskImageOut(**e) for e in abuse_svc.list_high_risk_images()]


@router.post("/check-image", response_model=CheckImageOut)
def check_image(body: CheckImageRequest):
    """部署精靈 pre-check：映像引用是否命中高風險清單。"""
    matched = abuse_svc.check_high_risk_image(body.image)
    return CheckImageOut(
        image=body.image,
        high_risk=matched is not None,
        matched=HighRiskImageOut(**matched) if matched else None,
    )


# ---------- 2.3 告警门槛检制（出网流量／CPU 长時间满载） ----------

@router.post("/alerts/check", response_model=AlertCheckOut)
def check_alerts(
    body: AlertCheckRequest,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    """依 ``data/abuse.yaml`` 門檻檢制單租戶的流量／CPU 量測。

    - ``metric=egress``：``value`` 為每小時出網 GiB。
    - ``metric=cpu``：``value`` 為 CPU 使用率（%），``duration_minutes``
      為持續分鐘數（必填）。
    告警成立時寫 AuditLog（``abuse.alert_raised``）。
    物件归属：以認證 principal 对应的租戶為准（监控 ingest 可另開
    system 端點，見 WORKPKG-Z.md 未解決事項）。
    """
    tenant = db.query(Tenant).filter(
        Tenant.cognito_sub == principal.sub
    ).one_or_none()
    if tenant is None:
        raise HTTPException(status_code=404, detail="租戶尚未建立")

    if body.metric == "egress":
        decision = abuse_svc.evaluate_egress(tenant.id, body.value, db=db)
    elif body.metric == "cpu":
        if body.duration_minutes is None:
            raise HTTPException(
                status_code=422, detail="metric=cpu 時 duration_minutes 必填")
        decision = abuse_svc.evaluate_cpu(
            tenant.id, body.value, body.duration_minutes, db=db)
    else:
        raise HTTPException(
            status_code=422, detail="metric 需為 egress 或 cpu")
    return AlertCheckOut(**decision.to_dict())


# ---------- 2.3 手機驗證 skeleton（OTP；不真送 SMS） ----------

def _tenant_for(principal, db: Session) -> Tenant:
    tenant = db.query(Tenant).filter(
        Tenant.cognito_sub == principal.sub
    ).one_or_none()
    if tenant is None:
        raise HTTPException(status_code=404, detail="租戶尚未建立")
    return tenant


@verification_router.post("/phone/start", response_model=PhoneStartOut)
def phone_start(
    body: PhoneStartRequest,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    """開始手機驗證：產生 OTP 並經 ``SmsSender``（預設 Mock，**不真送 SMS**）送達。

    回應不含驗證碼；OTP 只存雜湊入庫（``phone_verifications``）。
    """
    tenant = _tenant_for(principal, db)
    try:
        pv = abuse_svc.start_phone_verification(db, tenant, body.phone)
    except abuse_svc.PhoneVerificationError as exc:
        raise HTTPException(status_code=422, detail=exc.reason) from exc
    cfg = abuse_svc.get_abuse_config()["otp"]
    return PhoneStartOut(
        verification_id=pv.id,
        phone=pv.phone_number,
        expires_in_seconds=cfg["ttl_seconds"],
        delivery="mock",
    )


@verification_router.post("/phone/verify", response_model=PhoneVerifyOut)
def phone_verify(
    body: PhoneVerifyRequest,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    """驗證 OTP。成功：``verified_at`` 落章，TrustLevel 由 new 升 standard。

    失敗（過期／錯誤／鎖定）回 400；尝试次數达上限時 ``detail`` 標明鎖定。
    """
    tenant = _tenant_for(principal, db)
    try:
        pv = abuse_svc.verify_phone_code(db, tenant, body.code)
    except abuse_svc.PhoneVerificationError as exc:
        raise HTTPException(
            status_code=429 if exc.locked else 400, detail=exc.reason) from exc
    db.refresh(tenant)
    return PhoneVerifyOut(
        verified=True,
        trust_level=tenant.trust_level.value,
        verified_at=pv.verified_at,
    )