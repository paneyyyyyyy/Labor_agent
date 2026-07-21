from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.audit import verify_chain
from app.db import AuditLogEntry, get_db

router = APIRouter(prefix="/audit-log", tags=["Audit Log - 稽核軌跡"])


@router.get("")
def list_audit_log(db: Session = Depends(get_db)):
    """列出完整稽核軌跡（依序），前端 Demo 可直接呈現這條「可舉證的軌跡」。"""
    entries = db.query(AuditLogEntry).order_by(AuditLogEntry.seq.asc()).all()
    return [
        {
            "seq": e.seq,
            "actor": e.actor,
            "action": e.action,
            "detail": e.detail,
            "prev_hash": e.prev_hash,
            "entry_hash": e.entry_hash,
            "created_at": e.created_at,
            "principal_id": e.principal_id,
            "authorization_id": e.authorization_id,
        }
        for e in entries
    ]


@router.get("/verify")
def verify_audit_log(db: Session = Depends(get_db)):
    """重新計算整條雜湊鏈，確認稽核軌跡從頭到尾沒有被竄改過。"""
    return verify_chain(db)
