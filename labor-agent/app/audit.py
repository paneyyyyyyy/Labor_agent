"""
稽核軌跡（Audit Log）雜湊鏈實作。

設計理念：
每一筆稽核紀錄都對「上一筆紀錄的 hash + 自己的內容」做 SHA256，
形成一條單向鏈。任何人事後想竄改某一筆紀錄（例如假裝某個高風險動作
沒有經過人工確認），都會導致該筆之後的所有 entry_hash 兜不起來，
verify_chain() 會立刻抓到不一致的位置。

這是本專案回應 Hackathon 六大信任要素中
「Audit Log（如何追溯行動）」的具體實作。
"""
from __future__ import annotations

import hashlib
import json

from sqlalchemy.orm import Session

from app.db import AuditLogEntry, utcnow

GENESIS_HASH = "0" * 64


def _hash_entry(prev_hash: str, seq: str, actor: str, action: str, detail: str, created_at: str) -> str:
    payload = json.dumps(
        {
            "prev_hash": prev_hash,
            "seq": seq,
            "actor": actor,
            "action": action,
            "detail": detail,
            "created_at": created_at,
        },
        sort_keys=True,
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def append_log(
    db: Session,
    actor: str,
    action: str,
    detail: dict,
    principal_id: str | None = None,
    authorization_id: str | None = None,
) -> AuditLogEntry:
    last = db.query(AuditLogEntry).order_by(AuditLogEntry.seq.desc()).all()
    # seq stored as string; sort numerically
    last_sorted = sorted(last, key=lambda e: int(e.seq)) if last else []
    prev_hash = last_sorted[-1].entry_hash if last_sorted else GENESIS_HASH
    seq = str(int(last_sorted[-1].seq) + 1) if last_sorted else "1"

    created_at = utcnow()
    detail_str = json.dumps(detail, ensure_ascii=False, sort_keys=True)
    entry_hash = _hash_entry(prev_hash, seq, actor, action, detail_str, created_at.isoformat())

    entry = AuditLogEntry(
        seq=seq,
        principal_id=principal_id,
        authorization_id=authorization_id,
        actor=actor,
        action=action,
        detail=detail_str,
        prev_hash=prev_hash,
        entry_hash=entry_hash,
        created_at=created_at,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


def verify_chain(db: Session) -> dict:
    """從頭到尾重算每一筆 hash，確認稽核軌跡沒有被竄改。"""
    entries = db.query(AuditLogEntry).all()
    entries_sorted = sorted(entries, key=lambda e: int(e.seq))

    expected_prev = GENESIS_HASH
    for entry in entries_sorted:
        if entry.prev_hash != expected_prev:
            return {
                "valid": False,
                "broken_at_seq": entry.seq,
                "reason": "prev_hash 與前一筆紀錄的 entry_hash 不一致",
            }
        recomputed = _hash_entry(
            entry.prev_hash,
            entry.seq,
            entry.actor,
            entry.action,
            entry.detail,
            entry.created_at.isoformat(),
        )
        if recomputed != entry.entry_hash:
            return {
                "valid": False,
                "broken_at_seq": entry.seq,
                "reason": "entry_hash 與內容重新計算結果不一致，內容可能遭竄改",
            }
        expected_prev = entry.entry_hash

    return {"valid": True, "total_entries": len(entries_sorted)}
