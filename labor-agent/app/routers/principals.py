from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import schemas
from app.audit import append_log
from app.db import Principal, get_db

router = APIRouter(prefix="/principals", tags=["Principal - 代表誰"])


@router.post("", response_model=schemas.PrincipalOut)
def create_principal(payload: schemas.PrincipalCreate, db: Session = Depends(get_db)):
    """建立一個 Principal（勞工本人）。Agent 之後所有行動都必須綁定某個 Principal 的授權。"""
    principal = Principal(name=payload.name, email=payload.email)
    db.add(principal)
    db.commit()
    db.refresh(principal)

    append_log(
        db,
        actor="human",
        action="principal_created",
        detail={"principal_id": principal.id, "name": principal.name},
        principal_id=principal.id,
    )
    return principal


@router.get("/{principal_id}", response_model=schemas.PrincipalOut)
def get_principal(principal_id: str, db: Session = Depends(get_db)):
    principal = db.query(Principal).filter(Principal.id == principal_id).first()
    if not principal:
        raise HTTPException(status_code=404, detail="Principal not found")
    return principal
