"""
端到端測試：走過 Principal -> Authorization -> Evidence -> Application ->
Policy Gate -> Submit -> Audit Log 全流程，並測試撤銷授權、過期授權、
以及竄改稽核軌跡是否會被偵測到。

執行方式：
    cd labor-agent
    pip install -r requirements.txt
    pip install pytest httpx
    pytest tests/test_flow.py -v
"""
import io
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from fastapi.testclient import TestClient

os.environ.pop("ANTHROPIC_API_KEY", None)  # 測試強制走 fallback 模板，避免依賴外部 API

from app.main import app  # noqa: E402
from app.db import SessionLocal, AuditLogEntry  # noqa: E402

client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_db():
    # 每個測試前清空稽核表與相關資料表，避免互相污染
    import app.db as db_module

    db_module.Base.metadata.drop_all(bind=db_module.engine)
    db_module.Base.metadata.create_all(bind=db_module.engine)
    yield


def test_full_flow_happy_path():
    # 1. 建立 Principal
    r = client.post("/principals", json={"name": "測試勞工", "email": "test@example.com"})
    assert r.status_code == 200
    principal_id = r.json()["id"]

    # 2. 建立授權（含送件權限）
    r = client.post(
        "/authorizations",
        json={
            "principal_id": principal_id,
            "scope": ["collect_evidence", "verify_integrity", "draft_application", "submit_application"],
            "valid_hours": 72,
        },
    )
    assert r.status_code == 200
    auth_id = r.json()["id"]

    # 3. 上傳證據
    file_content = b"[chat log] fake evidence for testing"
    r = client.post(
        f"/evidence/upload?authorization_id={auth_id}&kind=chat_log",
        files={"file": ("chat.txt", io.BytesIO(file_content), "text/plain")},
    )
    assert r.status_code == 200
    evidence_id = r.json()["id"]

    # 4. 驗證證據完整性
    r = client.get(f"/evidence/{evidence_id}/verify")
    assert r.status_code == 200
    assert r.json()["intact"] is True

    # 5. 產生申請書草稿
    r = client.post(
        "/applications/draft",
        json={
            "authorization_id": auth_id,
            "evidence_ids": [evidence_id],
            "dispute_summary": "雇主未依約給付加班費",
        },
    )
    assert r.status_code == 200
    application_id = r.json()["id"]
    assert r.json()["status"] == "draft"

    # 6. 尚未經過 Policy Gate，直接送件應該被拒絕
    r = client.post(f"/applications/{application_id}/submit")
    assert r.status_code == 403

    # 7. Policy Gate：本人確認
    r = client.post(
        f"/applications/{application_id}/approve",
        json={"principal_confirmation": "測試勞工本人確認"},
    )
    assert r.status_code == 200
    assert r.json()["status"] == "approved"

    # 8. 現在可以送件了
    r = client.post(f"/applications/{application_id}/submit")
    assert r.status_code == 200
    assert r.json()["status"] == "submitted"

    # 9. 稽核軌跡應完整且未被竄改
    r = client.get("/audit-log/verify")
    assert r.status_code == 200
    assert r.json()["valid"] is True


def test_revoked_authorization_blocks_agent():
    r = client.post("/principals", json={"name": "測試勞工2", "email": "test2@example.com"})
    principal_id = r.json()["id"]

    r = client.post(
        "/authorizations",
        json={"principal_id": principal_id, "scope": ["collect_evidence"], "valid_hours": 72},
    )
    auth_id = r.json()["id"]

    # 撤銷授權
    r = client.post(f"/authorizations/{auth_id}/revoke", json={"reason": "測試撤銷"})
    assert r.status_code == 200
    assert r.json()["revoked"] is True

    # 撤銷後，Agent 應該完全無法蒐集證據
    r = client.post(
        f"/evidence/upload?authorization_id={auth_id}&kind=chat_log",
        files={"file": ("chat.txt", io.BytesIO(b"data"), "text/plain")},
    )
    assert r.status_code == 403


def test_expired_authorization_blocks_agent():
    r = client.post("/principals", json={"name": "測試勞工3", "email": "test3@example.com"})
    principal_id = r.json()["id"]

    # valid_hours=0 代表立刻過期
    r = client.post(
        "/authorizations",
        json={"principal_id": principal_id, "scope": ["collect_evidence"], "valid_hours": 0},
    )
    auth_id = r.json()["id"]

    r = client.post(
        f"/evidence/upload?authorization_id={auth_id}&kind=chat_log",
        files={"file": ("chat.txt", io.BytesIO(b"data"), "text/plain")},
    )
    assert r.status_code == 403


def test_tampered_audit_log_is_detected():
    # 先跑一輪正常流程產生一些紀錄
    r = client.post("/principals", json={"name": "測試勞工4", "email": "test4@example.com"})
    principal_id = r.json()["id"]
    r = client.post(
        "/authorizations",
        json={"principal_id": principal_id, "scope": ["collect_evidence"], "valid_hours": 72},
    )
    auth_id = r.json()["id"]
    client.post(
        f"/evidence/upload?authorization_id={auth_id}&kind=chat_log",
        files={"file": ("chat.txt", io.BytesIO(b"original content"), "text/plain")},
    )

    # 確認一開始鏈是完整的
    r = client.get("/audit-log/verify")
    assert r.json()["valid"] is True

    # 直接竄改資料庫裡某一筆稽核紀錄的內容（模擬惡意竄改）
    db = SessionLocal()
    entry = db.query(AuditLogEntry).first()
    entry.detail = '{"tampered": true}'
    db.commit()
    db.close()

    # 竄改後應該被偵測出來
    r = client.get("/audit-log/verify")
    assert r.json()["valid"] is False
