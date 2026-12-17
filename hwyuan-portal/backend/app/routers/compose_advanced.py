"""docker-compose advanced endpoints (task 2.6).

Extends the task 1.62 stack routes with the compose-converter rules
(hwyuan-operators/compose-converter, interface definition 17):

- POST /v1/stacks:convert-advanced  validate + convert; refuses services
  with ``build:`` (must go through task 2.7 ``POST /v1/builds`` first)
- POST /v1/stacks:validate          classification report only
  (mapped / adjusted / noted / blocked)

Compose OCI package support is an evaluation item (platform-approved
registries only); no OCI pull is implemented here — noted in the design
doc docs/phase2/2.6-compose-advanced.md.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import CurrentPrincipal
from app.db import get_db
from app.models import Tenant
from app.schemas import ComposeConvertOut, ComposeValidateOut
from app.services import compose_convert as cc_svc

router = APIRouter(tags=["stacks"])


def _get_tenant_for(principal, db: Session) -> Tenant:
    tenant = (
        db.query(Tenant).filter(Tenant.cognito_sub == principal.sub).one_or_none()
    )
    if tenant is None:
        raise HTTPException(status_code=404, detail="租戶尚未建立")
    return tenant


@router.post("/v1/stacks:validate", response_model=ComposeValidateOut)
def validate_compose(
    body: dict,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    _get_tenant_for(principal, db)
    try:
        result = cc_svc.validate_compose(body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ComposeValidateOut(
        services=result["entries"], blocked=result["blocked"], ok=result["ok"]
    )


@router.post("/v1/stacks:convert-advanced", response_model=ComposeConvertOut)
def convert_compose_advanced(
    body: dict,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    _get_tenant_for(principal, db)
    try:
        result = cc_svc.convert_compose_advanced(body)
    except ValueError as exc:
        # Blocked fields -> 400 with explicit remediation pointer.
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ComposeConvertOut(definition=result["definition"], entries=result["entries"])
