import hashlib
import os
import shutil

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app import schemas
from app.audit import append_log
from app.db import Evidence, get_db
from app.routers.authorizations import require_active_authorization

router = APIRouter(prefix="/evidence", tags=["Evidence - 證據蒐集與驗證"])

STORAGE_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "data", "uploaded_evidence")
os.makedirs(STORAGE_DIR, exist_ok=True)


def _sha256_of_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@router.post("/upload", response_model=schemas.EvidenceOut)
async def upload_evidence(
    authorization_id: str,
    kind: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """
    Agent 代表勞工蒐集證據（對話紀錄 / 出勤資料等）。
    需要授權具備 collect_evidence 權限，且授權未過期/未撤銷 (Policy Gate 第一道關卡)。
    上傳當下立刻計算 SHA256，之後任何時間點都能重新驗證檔案是否被竄改。
    """
    auth = require_active_authorization(db, authorization_id, "collect_evidence")

    content = await file.read()
    digest = _sha256_of_bytes(content)

    safe_name = f"{digest[:16]}_{file.filename}"
    dest_path = os.path.join(STORAGE_DIR, safe_name)
    with open(dest_path, "wb") as f:
        f.write(content)

    evidence = Evidence(
        authorization_id=authorization_id,
        kind=kind,
        filename=file.filename,
        sha256=digest,
        size_bytes=str(len(content)),
        storage_path=dest_path,
    )
    db.add(evidence)
    db.commit()
    db.refresh(evidence)

    append_log(
        db,
        actor="agent",
        action="evidence_collected",
        detail={
            "evidence_id": evidence.id,
            "kind": kind,
            "filename": file.filename,
            "sha256": digest,
        },
        principal_id=auth.principal_id,
        authorization_id=authorization_id,
    )
    return evidence


@router.get("/{evidence_id}/verify", response_model=schemas.VerifyResult)
def verify_evidence(evidence_id: str, db: Session = Depends(get_db)):
    """重新計算檔案雜湊，比對是否與蒐集當下記錄的雜湊一致，證明證據完整性未遭破壞。"""
    evidence = db.query(Evidence).filter(Evidence.id == evidence_id).first()
    if not evidence:
        raise HTTPException(status_code=404, detail="Evidence not found")

    if not os.path.exists(evidence.storage_path):
        raise HTTPException(status_code=410, detail="原始檔案已遺失，無法驗證")

    with open(evidence.storage_path, "rb") as f:
        current_hash = _sha256_of_bytes(f.read())

    intact = current_hash == evidence.sha256

    append_log(
        db,
        actor="system",
        action="evidence_verified",
        detail={"evidence_id": evidence.id, "intact": intact},
        authorization_id=evidence.authorization_id,
    )

    return schemas.VerifyResult(
        id=evidence.id,
        filename=evidence.filename,
        recorded_sha256=evidence.sha256,
        current_sha256=current_hash,
        intact=intact,
    )


@router.get("/by-authorization/{authorization_id}", response_model=list[schemas.EvidenceOut])
def list_evidence(authorization_id: str, db: Session = Depends(get_db)):
    return db.query(Evidence).filter(Evidence.authorization_id == authorization_id).all()
