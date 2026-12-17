"""Subdomain endpoints (task 1.39)."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas import SubdomainCheckOut
from app.services import subdomains as sub_svc

router = APIRouter(prefix="/v1/subdomains", tags=["subdomains"])


@router.get("/check/{label}", response_model=SubdomainCheckOut)
def check_label(label: str, db: Session = Depends(get_db)):
    """Validate a <app>-<user> label and report availability."""
    vr = sub_svc.check_subdomain(db, label)
    return SubdomainCheckOut(label=label, available=vr.ok, reason=vr.reason)
