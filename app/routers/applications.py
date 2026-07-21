import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import schemas
from app.agent import draft_application
from app.audit import append_log
from app.db import Application, Evidence, get_db, utcnow
from app.routers.authorizations import require_active_authorization

router = APIRouter(prefix="/applications", tags=["Application - 申請書生成與送件"])


@router.post("/draft", response_model=schemas.ApplicationOut)
def create_draft(payload: schemas.ApplicationDraftRequest, db: Session = Depends(get_db)):
    """Agent 依證據與爭議描述產生申請書草稿。僅需 draft_application 權限，不涉及送出。"""
    auth = require_active_authorization(db, payload.authorization_id, "draft_application")

    evidences = (
        db.query(Evidence)
        .filter(Evidence.id.in_(payload.evidence_ids), Evidence.authorization_id == payload.authorization_id)
        .all()
    )
    if len(evidences) != len(payload.evidence_ids):
        raise HTTPException(status_code=400, detail="部分證據不存在或不屬於此授權範圍")

    evidence_descriptions = [f"[{e.kind}] {e.filename} (sha256:{e.sha256[:12]}...)" for e in evidences]
    content = draft_application(payload.dispute_summary, evidence_descriptions)

    application = Application(
        authorization_id=payload.authorization_id,
        title="勞資爭議申訴／調解申請書（草稿）",
        content=content,
        evidence_ids=",".join(payload.evidence_ids),
        status="draft",
    )
    db.add(application)
    db.commit()
    db.refresh(application)

    append_log(
        db,
        actor="agent",
        action="application_drafted",
        detail={"application_id": application.id, "evidence_ids": payload.evidence_ids},
        principal_id=auth.principal_id,
        authorization_id=auth.id,
    )
    return application


@router.get("/{application_id}", response_model=schemas.ApplicationOut)
def get_application(application_id: str, db: Session = Depends(get_db)):
    app_obj = db.query(Application).filter(Application.id == application_id).first()
    if not app_obj:
        raise HTTPException(status_code=404, detail="Application not found")
    return app_obj


@router.post("/{application_id}/approve", response_model=schemas.ApplicationOut)
def approve_application(
    application_id: str, payload: schemas.ApproveRequest, db: Session = Depends(get_db)
):
    """
    Policy Gate 核心關卡：無論 Agent 有沒有 submit_application 權限，
    送件前都必須先經過這一關 —— Principal 本人明確確認 (模擬簽名/OTP)。
    沒有經過這一步，/submit 端點會直接拒絕。
    """
    app_obj = db.query(Application).filter(Application.id == application_id).first()
    if not app_obj:
        raise HTTPException(status_code=404, detail="Application not found")
    if app_obj.status != "draft":
        raise HTTPException(status_code=400, detail=f"目前狀態為 {app_obj.status}，無法重複確認")

    app_obj.status = "approved"
    app_obj.approved_at = utcnow()
    app_obj.approved_by = payload.principal_confirmation
    db.commit()
    db.refresh(app_obj)

    append_log(
        db,
        actor="human",
        action="application_approved_by_principal",
        detail={
            "application_id": app_obj.id,
            "confirmation": payload.principal_confirmation,
        },
        authorization_id=app_obj.authorization_id,
    )
    return app_obj


@router.post("/{application_id}/submit", response_model=schemas.SubmitResponse)
def submit_application(application_id: str, db: Session = Depends(get_db)):
    """
    模擬送件到勞動主管機關窗口。
    前置條件：
    1. 授權需具備 submit_application 權限，且未過期/未撤銷
    2. 該申請書必須已經過 Policy Gate（approved 狀態），否則直接拒絕
    這裡刻意用真實 HTTP 层的檢查順序，確保「就算 Agent 有送件權限，
    沒有人工確認也送不出去」這件事在程式碼層級是硬性保證，而非口頭承諾。
    """
    app_obj = db.query(Application).filter(Application.id == application_id).first()
    if not app_obj:
        raise HTTPException(status_code=404, detail="Application not found")

    auth = require_active_authorization(db, app_obj.authorization_id, "submit_application")

    if app_obj.status != "approved":
        append_log(
            db,
            actor="system",
            action="submission_blocked",
            detail={
                "application_id": app_obj.id,
                "reason": "尚未經過 Policy Gate 人工確認",
                "current_status": app_obj.status,
            },
            authorization_id=auth.id,
        )
        raise HTTPException(
            status_code=403,
            detail="此申請書尚未經過人工確認 (Policy Gate)，Agent 不得送出",
        )

    reference = f"SUB-{uuid.uuid4().hex[:10].upper()}"
    app_obj.status = "submitted"
    app_obj.submitted_at = utcnow()
    db.commit()
    db.refresh(app_obj)

    append_log(
        db,
        actor="agent",
        action="application_submitted",
        detail={"application_id": app_obj.id, "submission_reference": reference},
        principal_id=auth.principal_id,
        authorization_id=auth.id,
    )

    return schemas.SubmitResponse(
        application_id=app_obj.id,
        status=app_obj.status,
        submission_reference=reference,
        submitted_at=app_obj.submitted_at,
    )
