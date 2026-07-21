import datetime as dt

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import schemas
from app.audit import append_log
from app.db import Authorization, Principal, get_db, utcnow

router = APIRouter(prefix="/authorizations", tags=["Authorization - 被授權做什麼"])

ALLOWED_SCOPES = {
    "collect_evidence",
    "verify_integrity",
    "draft_application",
    "submit_application",
}


@router.post("", response_model=schemas.AuthorizationOut)
def create_authorization(payload: schemas.AuthorizationCreate, db: Session = Depends(get_db)):
    """
    勞工本人授權 Agent 可以做什麼，以及授權多久後自動失效 (Expiry)。
    即使 scope 包含 submit_application，實際送件動作仍受 Policy Gate 管控，
    需要送件前再次由本人明確確認。
    """
    principal = db.query(Principal).filter(Principal.id == payload.principal_id).first()
    if not principal:
        raise HTTPException(status_code=404, detail="Principal not found")

    invalid = [s for s in payload.scope if s not in ALLOWED_SCOPES]
    if invalid:
        raise HTTPException(status_code=400, detail=f"未知的授權範圍: {invalid}")

    expires_at = utcnow() + dt.timedelta(hours=payload.valid_hours)
    auth = Authorization(
        principal_id=payload.principal_id,
        scope=",".join(payload.scope),
        expires_at=expires_at,
    )
    db.add(auth)
    db.commit()
    db.refresh(auth)

    append_log(
        db,
        actor="human",
        action="authorization_granted",
        detail={
            "authorization_id": auth.id,
            "scope": payload.scope,
            "expires_at": expires_at.isoformat(),
        },
        principal_id=principal.id,
        authorization_id=auth.id,
    )
    return auth


@router.get("/{authorization_id}", response_model=schemas.AuthorizationOut)
def get_authorization(authorization_id: str, db: Session = Depends(get_db)):
    auth = db.query(Authorization).filter(Authorization.id == authorization_id).first()
    if not auth:
        raise HTTPException(status_code=404, detail="Authorization not found")
    return auth


@router.post("/{authorization_id}/revoke", response_model=schemas.AuthorizationOut)
def revoke_authorization(
    authorization_id: str, payload: schemas.RevokeRequest, db: Session = Depends(get_db)
):
    """勞工可隨時撤銷 Agent 的授權；撤銷後 Agent 立刻無法執行任何動作 (Revocation)。"""
    auth = db.query(Authorization).filter(Authorization.id == authorization_id).first()
    if not auth:
        raise HTTPException(status_code=404, detail="Authorization not found")

    auth.revoked = True
    auth.revoked_at = utcnow()
    auth.revoked_reason = payload.reason
    db.commit()
    db.refresh(auth)

    append_log(
        db,
        actor="human",
        action="authorization_revoked",
        detail={"authorization_id": auth.id, "reason": payload.reason},
        principal_id=auth.principal_id,
        authorization_id=auth.id,
    )
    return auth


def require_active_authorization(db: Session, authorization_id: str, permission: str) -> Authorization:
    """共用檢查：授權必須存在、未撤銷、未過期，且包含所需權限，否則直接擋下 (Policy Gate 的第一道關卡)。"""
    auth = db.query(Authorization).filter(Authorization.id == authorization_id).first()
    if not auth:
        raise HTTPException(status_code=404, detail="Authorization not found")
    if auth.revoked:
        raise HTTPException(status_code=403, detail="此授權已被撤銷，Agent 不得執行任何動作")
    if utcnow() >= auth.expires_at:
        raise HTTPException(status_code=403, detail="此授權已過期，Agent 不得執行任何動作")
    if not auth.has_scope(permission):
        raise HTTPException(status_code=403, detail=f"此授權範圍不包含「{permission}」")
    return auth
