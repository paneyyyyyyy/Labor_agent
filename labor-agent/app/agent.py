"""
Agent 產生申請書草稿。

使用 Anthropic API 將「爭議描述 + 證據清單」整理成正式的勞資爭議調解/申訴
申請書草稿。若沒有設定 ANTHROPIC_API_KEY（例如評審臨時想跑 demo 但沒帶 key），
會退回到本地模板，確保 Demo 不會因為缺 key 而中斷。

這個模組對應信任要素中的 Tool / Action：
Agent 能呼叫的工具只有「產生草稿文字」，不涉及任何送出或簽署動作；
送出與否永遠由後面的 Policy Gate（人工確認）決定。
"""
from __future__ import annotations

import os
from typing import List

SYSTEM_PROMPT = """你是一個協助勞工準備勞資爭議申訴/調解申請書的助理。
你只負責「草擬文件」，不會自行送出任何文件，也不會做出法律結論或保證勝訴。
請根據使用者提供的爭議描述與證據清單，產出一份正式、結構清楚的申請書草稿，包含：
1. 申請人資訊（留空白供使用者填寫）
2. 爭議事實摘要
3. 引用的證據清單與其對應的爭議事實
4. 具體請求事項
5. 附註：本文件由 AI Agent 協助草擬，正式送出前須經申請人本人確認。
請用繁體中文、正式但易讀的語氣撰寫。"""


def _fallback_template(dispute_summary: str, evidence_descriptions: List[str]) -> str:
    evidence_lines = "\n".join(f"- {e}" for e in evidence_descriptions) or "（無證據項目）"
    return f"""【勞資爭議申訴／調解申請書（草稿）】

一、申請人資訊
姓名：＿＿＿＿＿＿　身分證字號：＿＿＿＿＿＿　聯絡電話：＿＿＿＿＿＿

二、爭議事實摘要
{dispute_summary}

三、佐證證據清單
{evidence_lines}

四、具體請求事項
請求勞動主管機關依相關法令進行調解／處理，並要求雇主說明上述爭議事項。

五、附註
本文件由 AI Agent 依申請人授權範圍協助草擬，內容尚未經法律專業審閱，
正式送出前須經申請人本人確認（Policy Gate），且所有生成與確認行為皆已記錄於稽核軌跡。

（本段為系統 fallback 模板，未呼叫 LLM API）
"""


def draft_application(dispute_summary: str, evidence_descriptions: List[str]) -> str:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        return _fallback_template(dispute_summary, evidence_descriptions)

    try:
        import anthropic

        client = anthropic.Anthropic(api_key=api_key)
        evidence_block = "\n".join(f"- {e}" for e in evidence_descriptions) or "（無證據項目）"
        user_message = f"""爭議描述：
{dispute_summary}

證據清單：
{evidence_block}

請產出申請書草稿。"""

        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=1500,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_message}],
        )
        text_blocks = [b.text for b in response.content if getattr(b, "type", "") == "text"]
        return "\n".join(text_blocks) if text_blocks else _fallback_template(
            dispute_summary, evidence_descriptions
        )
    except Exception as e:  # noqa: BLE001 - demo 環境下優雅降級
        return _fallback_template(dispute_summary, evidence_descriptions) + f"\n\n（LLM 呼叫失敗，已使用備援模板：{e}）"
