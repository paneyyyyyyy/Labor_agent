"""
資料庫層 (SQLite + SQLAlchemy)
六大信任要素在這裡對應到具體資料表：
- Principal        -> 代表誰 (勞工)
- Authorization    -> 授權範圍 / 失效時間 / 撤銷狀態
- Evidence         -> Agent 蒐集到的證據 (含雜湊)
- Application      -> Agent 產生的申請書草稿與送件狀態
- AuditLogEntry    -> 雜湊鏈稽核軌跡 (tamper-evident log)
"""
from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    String,
    Text,
    create_engine,
)
from sqlalchemy.orm import DeclarativeBase, Session, relationship, sessionmaker


class Base(DeclarativeBase):
    pass


def gen_id() -> str:
    return str(uuid.uuid4())


def utcnow() -> dt.datetime:
    return dt.datetime.utcnow()


class Principal(Base):
    """代表誰 (Principal)：勞工本人。"""

    __tablename__ = "principals"

    id = Column(String, primary_key=True, default=gen_id)
    name = Column(String, nullable=False)
    email = Column(String, nullable=False)
    created_at = Column(DateTime, default=utcnow)

    authorizations = relationship("Authorization", back_populates="principal")


class Authorization(Base):
    """Agent 被授權做什麼 (Authorization)。

    scope 是逗號分隔的權限字串，例如：
      collect_evidence, verify_integrity, draft_application, submit_application
    submit_application 這類高風險動作即使被授權，實際執行前仍會被 Policy Gate 擋下，
    需要 Principal 本人於送件前再次確認 (見 routers/applications.py)。
    """

    __tablename__ = "authorizations"

    id = Column(String, primary_key=True, default=gen_id)
    principal_id = Column(String, ForeignKey("principals.id"), nullable=False)
    agent_name = Column(String, default="labor-dispute-agent")
    scope = Column(String, nullable=False)  # comma separated permissions
    issued_at = Column(DateTime, default=utcnow)
    expires_at = Column(DateTime, nullable=False)
    revoked = Column(Boolean, default=False)
    revoked_at = Column(DateTime, nullable=True)
    revoked_reason = Column(Text, nullable=True)

    principal = relationship("Principal", back_populates="authorizations")

    def is_active(self) -> bool:
        if self.revoked:
            return False
        return utcnow() < self.expires_at

    def has_scope(self, permission: str) -> bool:
        return permission in [s.strip() for s in self.scope.split(",")]


class Evidence(Base):
    """Agent 蒐集到的證據 (對話紀錄 / 出勤資料等)。"""

    __tablename__ = "evidence"

    id = Column(String, primary_key=True, default=gen_id)
    authorization_id = Column(String, ForeignKey("authorizations.id"), nullable=False)
    kind = Column(String, nullable=False)  # chat_log | attendance | other
    filename = Column(String, nullable=False)
    sha256 = Column(String, nullable=False)
    size_bytes = Column(String, nullable=False)
    storage_path = Column(String, nullable=False)
    uploaded_at = Column(DateTime, default=utcnow)


class Application(Base):
    """Agent 產生的申請書草稿與送件狀態。"""

    __tablename__ = "applications"

    id = Column(String, primary_key=True, default=gen_id)
    authorization_id = Column(String, ForeignKey("authorizations.id"), nullable=False)
    title = Column(String, nullable=False)
    content = Column(Text, nullable=False)
    evidence_ids = Column(Text, nullable=False)  # comma separated evidence ids used
    status = Column(String, default="draft")  # draft -> approved -> submitted
    approved_at = Column(DateTime, nullable=True)
    approved_by = Column(String, nullable=True)  # principal confirmation string
    submitted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow)


class AuditLogEntry(Base):
    """雜湊鏈稽核軌跡 (Audit Log)。

    每一筆紀錄都包含上一筆的 hash (prev_hash)，並對自身內容算出 entry_hash。
    只要中間任何一筆被竄改，後面所有 entry_hash 都會對不上，
    形成可驗證、不可否認的行動軌跡 —— 這是本專案「可舉證」的核心機制。
    """

    __tablename__ = "audit_log"

    id = Column(String, primary_key=True, default=gen_id)
    seq = Column(String, nullable=False)  # sequence number as string for simplicity
    principal_id = Column(String, nullable=True)
    authorization_id = Column(String, nullable=True)
    actor = Column(String, nullable=False)  # "agent" | "human" | "system"
    action = Column(String, nullable=False)
    detail = Column(Text, nullable=False)
    prev_hash = Column(String, nullable=False)
    entry_hash = Column(String, nullable=False)
    created_at = Column(DateTime, default=utcnow)


DATABASE_URL = "sqlite:///./labor_agent.db"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def init_db():
    Base.metadata.create_all(bind=engine)


def get_db():
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()
