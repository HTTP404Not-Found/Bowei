"""DNS／Route 53 management endpoints (task 1.39 / 0.14, skeleton).

工作包 CO：portal 側的 Route 53 介面。三個委派 zona（apps／tcp／node）
的記錄管理；``*.apps.hwyuan.uk`` 是單一萬用記錄，子網域分配（1.39）
不需要在此 zona 建立 per-label 記錄（architecture.md）。實際 AWS 呼叫
由可注入的 client 承接（``services.route53.set_route53_client``），
骨架預設為 in-memory，程序本身不打 AWS。所有變更寫入 audit_logs。
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import require_operator
from app.db import get_db
from app.models import AuditLog
from app.schemas import Principal
from app.services import route53 as r53
from app.services.route53 import Route53Error

router = APIRouter(prefix="/v1/dns", tags=["dns"])


class RecordIn(BaseModel):
    zone: str
    name: str
    type: str = "A"
    values: list[str]
    ttl: int = 300


@router.get("/zones")
def list_zones():
    """Delegated zones and which of them are wildcard-served."""
    return {
        "zones": list(r53.DELEGATED_ZONES),
        "wildcard_zones": list(r53.WILDCARD_ZONES),
    }


@router.get("/records")
def list_records(
    zone: str = Query(...),
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    try:
        records = r53.get_route53_client().list_records(zone)
    except Route53Error as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return [
        {"name": r.name, "type": r.type, "values": r.values, "ttl": r.ttl}
        for r in records
    ]


@router.post("/records", status_code=201)
def upsert_record(
    body: RecordIn,
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    # name 可為裸 label（"svc-1"）或 FQDN（"svc-1.tcp.hwyuan.uk"）；
    # 統一存 FQDN，與 services.route53.upsert_subdomain_record 一致。
    fqdn = body.name if body.name.endswith(f".{body.zone}") else f"{body.name}.{body.zone}"
    try:
        r53.get_route53_client().upsert_record(
            body.zone,
            r53.DNSRecord(name=fqdn, type=body.type, values=body.values, ttl=body.ttl),
        )
    except Route53Error as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.add(
        AuditLog(
            tenant_id=None,
            actor=operator.sub,
            action="dns.record.upsert",
            target=fqdn,
            detail={"type": body.type, "values": body.values, "ttl": body.ttl},
        )
    )
    db.commit()
    return {"ok": True}


@router.delete("/records")
def delete_record(
    zone: str = Query(...),
    name: str = Query(...),
    record_type: str = Query("A", alias="type"),
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    fqdn = name if name.endswith(f".{zone}") else f"{name}.{zone}"
    try:
        r53.get_route53_client().delete_record(zone, fqdn, record_type)
    except Route53Error as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.add(
        AuditLog(
            tenant_id=None,
            actor=operator.sub,
            action="dns.record.delete",
            target=fqdn,
            detail={"type": record_type},
        )
    )
    db.commit()
    return {"ok": True}