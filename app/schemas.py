from __future__ import annotations

import datetime as dt
from typing import List, Optional

from pydantic import BaseModel, EmailStr, Field


# ---------- Principal ----------
class PrincipalCreate(BaseModel):
    name: str
    email: EmailStr


class PrincipalOut(BaseModel):
    id: str
    name: str
    email: str

    class Config:
        from_attributes = True


# ---------- Authorization ----------
class AuthorizationCreate(BaseModel):
    principal_id: str
    scope: List[str] = Field(
        default_factory=lambda: [
            "collect_evidence",
            "verify_integrity",
            "draft_application",
        ],
        description="Agent 被授權的行為清單，例如 collect_evidence, verify_integrity, "
        "draft_application, submit_application",
    )
    valid_hours: int = Field(default=72, description="授權有效時數，過期自動失效")


class AuthorizationOut(BaseModel):
    id: str
    principal_id: str
    agent_name: str
    scope: str
    issued_at: dt.datetime
    expires_at: dt.datetime
    revoked: bool

    class Config:
        from_attributes = True


class RevokeRequest(BaseModel):
    reason: str = "使用者主動撤銷"


# ---------- Evidence ----------
class EvidenceOut(BaseModel):
    id: str
    authorization_id: str
    kind: str
    filename: str
    sha256: str
    size_bytes: str
    uploaded_at: dt.datetime

    class Config:
        from_attributes = True


class VerifyResult(BaseModel):
    id: str
    filename: str
    recorded_sha256: str
    current_sha256: str
    intact: bool


# ---------- Application ----------
class ApplicationDraftRequest(BaseModel):
    authorization_id: str
    evidence_ids: List[str]
    dispute_summary: str = Field(
        ..., description="勞工對於爭議事件的簡短描述，Agent 會結合證據生成正式申請書"
    )


class ApplicationOut(BaseModel):
    id: str
    authorization_id: str
    title: str
    content: str
    status: str
    created_at: dt.datetime
    approved_at: Optional[dt.datetime] = None
    submitted_at: Optional[dt.datetime] = None

    class Config:
        from_attributes = True


class ApproveRequest(BaseModel):
    principal_confirmation: str = Field(
        ..., description="Principal 本人的明確確認字串（模擬簽名/OTP 確認），Policy Gate 必要條件"
    )


class SubmitResponse(BaseModel):
    application_id: str
    status: str
    submission_reference: str
    submitted_at: dt.datetime
