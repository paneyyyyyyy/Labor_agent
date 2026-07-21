"""
勞資爭議代辦 Agent — FastAPI 主程式

Trustworthy AI Hackathon 2026 對應設計：
- Principal        -> app/db.py: Principal 表，routers/principals.py
- Authorization    -> app/db.py: Authorization 表 (scope + expires_at + revoked)，
                       routers/authorizations.py
- Tool / Action     -> routers/evidence.py（蒐集/驗證）、routers/applications.py（草擬）
- Policy Gate       -> routers/applications.py: /submit 端點強制要求先經過 /approve
- Audit Log         -> app/audit.py 雜湊鏈 + routers/audit.py
- Expiry/Revocation -> Authorization.expires_at / revoked，
                       routers/authorizations.py: require_active_authorization()
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.db import init_db
from app.routers import applications, audit, authorizations, evidence, principals

app = FastAPI(
    title="勞資爭議代辦 Agent API",
    description="Agent 代表勞工蒐集證據、驗證完整性、產生申請書並協助送件，"
    "全程留下可舉證的稽核軌跡。",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup():
    init_db()


app.include_router(principals.router)
app.include_router(authorizations.router)
app.include_router(evidence.router)
app.include_router(applications.router)
app.include_router(audit.router)

app.mount("/demo", StaticFiles(directory="static", html=True), name="demo")


@app.get("/")
def root():
    return {
        "name": "勞資爭議代辦 Agent API",
        "docs": "/docs",
        "demo_ui": "/demo",
        "trust_model": {
            "principal": "勞工本人 (見 /principals)",
            "authorization": "見 /authorizations，含 scope / expires_at / revoked",
            "tool_action": "見 /evidence, /applications",
            "policy_gate": "/applications/{id}/submit 強制要求先呼叫 /approve",
            "audit_log": "見 /audit-log 與 /audit-log/verify",
            "expiry_revocation": "Authorization 過期或被撤銷後，所有動作皆會被拒絕(403)",
        },
    }
