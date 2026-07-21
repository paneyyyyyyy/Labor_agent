# 勞資爭議代辦 Agent（Labor Dispute Filing Agent）

> Trustworthy AI Hackathon 2026 參賽作品
> 一句話：**當勞工遇到爭議時，Agent 代表他蒐集證據、驗證完整性、產生申請書並協助送件，全程留下可舉證的稽核軌跡。**

## 為什麼做這個

勞工在面對加班費、資遣、職災等爭議時，往往因為不熟悉行政流程、不知道怎麼整理證據而放棄爭取權益。
這個專案讓 AI Agent 代表勞工完成「蒐集證據 → 驗證完整性 → 草擬申請書 → 送件」的流程，
但同時嚴格限制 Agent 的行動邊界：**任何送出/簽署等高風險動作，都必須經過勞工本人明確確認**，
且每一步都留下不可竄改的稽核紀錄。

## 對應 Hackathon 六大信任要素

| 要素 | 在本專案的實作 |
|---|---|
| **Principal**（代表誰） | `Principal` 資料表，勞工本人身分，見 `app/routers/principals.py` |
| **Authorization**（被授權做什麼） | `Authorization` 表：`scope`（權限清單）+ `expires_at`（有效期限），見 `app/routers/authorizations.py` |
| **Tool / Action**（能呼叫什麼工具） | `evidence.py`（蒐集/驗證證據）、`applications.py`（草擬申請書），每個工具呼叫前都檢查授權範圍 |
| **Policy Gate**（高風險動作把關） | `/applications/{id}/submit` 強制要求先呼叫 `/applications/{id}/approve`（本人確認），沒確認過一律 403 |
| **Audit Log**（如何追溯行動） | `app/audit.py`：雜湊鏈式稽核日誌，每筆紀錄含前一筆的 hash，任何竄改都可被 `/audit-log/verify` 偵測到 |
| **Expiry / Revocation**（何時失效撤銷） | `Authorization.expires_at` 自動過期；`/authorizations/{id}/revoke` 可隨時撤銷，撤銷後 Agent 立即無法執行任何動作 |

## 系統流程

```
勞工 (Principal)
   │  1. 建立帳號
   ▼
Authorization  ── scope + 有效期限 ─────────────► 過期/撤銷後全部動作被拒
   │  2. 授權 Agent 可做什麼
   ▼
Agent 蒐集證據 (chat_log / attendance)
   │  3. 上傳時立即計算 SHA256 雜湊
   ▼
驗證證據完整性
   │  4. 重新計算雜湊比對，證明未被竄改
   ▼
Agent 產生申請書草稿 (LLM，僅產生文字，不可送出)
   │  5.
   ▼
Policy Gate：本人確認 ◄──────────── 沒有這一步，送件永遠被擋
   │  6.
   ▼
Agent 協助送件 (模擬)
   │  7.
   ▼
稽核軌跡 (Audit Log) ── 全程雜湊鏈紀錄，任何一步都可回溯查證
```

每一步都會寫入稽核軌跡（`/audit-log`），並可用 `/audit-log/verify` 驗證整條鏈有沒有被動過手腳。

## 快速開始

```bash
git clone <your-repo-url>
cd labor-agent
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # 選填：填入 ANTHROPIC_API_KEY 以啟用 LLM 生成申請書，不填會自動退回本地模板

uvicorn app.main:app --reload
```

啟動後：
- API 文件：http://localhost:8000/docs
- Demo 網頁介面：http://localhost:8000/demo
- 系統總覽：http://localhost:8000/

## Demo 操作順序（對應 `/demo` 頁面上的 7 個步驟）

1. 建立 Principal（勞工本人）
2. 建立 Authorization（勾選授權範圍與有效時數）
3. 上傳證據（`data/sample_evidence/` 裡有現成的合成測試檔案可直接用）
4. 驗證證據完整性
5. 產生申請書草稿
6. Policy Gate：本人確認（貼上申請書 id 並輸入確認字串）
7. 送出申請
8. 到「稽核軌跡」區塊查看完整雜湊鏈，並可點「驗證整條鏈」確認未遭竄改

也可以直接跑：撤銷授權（步驟 2 的按鈕）後，再嘗試上傳證據，會看到系統回傳 403，
展示 Expiry/Revocation 的強制效果。

## 測試

```bash
pip install pytest httpx
pytest tests/test_flow.py -v
```

測試涵蓋：
- 端到端 happy path（建立 Principal → 授權 → 蒐證 → 驗證 → 草擬 → Policy Gate → 送件 → 稽核軌跡驗證）
- 撤銷授權後 Agent 是否被立即擋下
- 授權過期後 Agent 是否被立即擋下
- **竄改稽核紀錄後，`/audit-log/verify` 是否能偵測到**（這是本專案「可舉證」的核心保證）

## 專案結構

```
labor-agent/
├── app/
│   ├── main.py              # FastAPI 進入點，掛載所有 router
│   ├── db.py                 # 資料模型：Principal / Authorization / Evidence / Application / AuditLogEntry
│   ├── audit.py               # 雜湊鏈稽核軌跡核心邏輯
│   ├── agent.py                # LLM 申請書生成 (含 fallback 模板)
│   ├── schemas.py              # Pydantic 請求/回應結構
│   └── routers/
│       ├── principals.py       # Principal CRUD
│       ├── authorizations.py    # 授權建立 / 撤銷 / 有效性檢查
│       ├── evidence.py          # 證據上傳 / 完整性驗證
│       ├── applications.py       # 申請書草擬 / Policy Gate 確認 / 送件
│       └── audit.py              # 稽核軌跡查詢 / 驗證
├── static/index.html            # 單頁 Demo UI（純 HTML/JS，直接呼叫 API）
├── data/sample_evidence/         # 合成測試資料（假對話紀錄、假出勤表）
├── tests/test_flow.py             # 端到端測試
├── docs/governance_gap_memo.md     # 一頁治理／信任設計說明（比賽交付項目）
├── requirements.txt
├── .env.example
└── .gitignore
```

## 資料與安全聲明

- 本專案所有 Demo 資料皆為**合成測試資料**，`data/sample_evidence/` 中的對話紀錄與出勤表均為虛構，不涉及任何真實個人資料。
- 送件流程為**模擬**（產生模擬送件編號），未串接任何真實政府機關系統，符合競賽「不得使用真實敏感資料」之規範。
- LLM 呼叫僅用於「產生文件草稿」，不會被用來自動核准或送出任何文件。

## 已知限制 / 之後可以做的事

- 目前的雜湊鏈稽核日誌儲存在本地 SQLite，尚未接外部時間戳服務或區塊鏈，可視需求升級為鏈上存證。
- Authorization 目前是單一 scope 字串比對，尚未做細粒度的欄位級（例如「只能讀出勤資料，不能讀對話」）授權。
- 送件目前是模擬，真正落地需要對接勞動部 / 地方勞動局的申訴系統或提供標準表單匯出（PDF）。
- 尚未做多語系與無障礙設計。

## 授權

MIT License（比賽用途，作品智慧財產權依主辦方規則歸屬本隊）。
