# Governance Gap Memo（一頁治理／信任設計說明）

**作品名稱**：勞資爭議代辦 Agent（Labor Dispute Filing Agent）
**一句話**：Agent 代表勞工蒐集證據、驗證完整性、產生申請書並協助送件，全程留下可舉證的稽核軌跡。

---

## 1. Principal（代表誰）

Agent 永遠綁定一個明確的 `Principal`（勞工本人），透過 email 建立身分。所有後續動作（授權、蒐證、草擬、送件）
都必須帶著 `principal_id` / `authorization_id` 才能執行，Agent 不可能「代表一個不存在的人」行動。

## 2. Authorization（被授權做什麼）

授權以 `scope`（權限清單：`collect_evidence` / `verify_integrity` / `draft_application` / `submit_application`）
+ `expires_at`（有效期限）的組合表示。勞工可以選擇只給「蒐證+草擬」權限而不給「送件」權限，
把最後送出的決定權留在自己手上。

## 3. Tool / Action（能呼叫什麼工具、邊界在哪）

Agent 只有三種工具可用：上傳證據並計算雜湊、重新驗證雜湊、呼叫 LLM 產生申請書文字。
沒有任何工具讓 Agent 能直接對外送出正式文件——送件這個動作被獨立設計成另一個受控端點（見第 4 點）。

## 4. Policy Gate（高風險動作如何被擋）

這是本設計的核心：`POST /applications/{id}/submit` 在程式碼層級寫死了前置條件檢查——
申請書狀態必須是 `approved`，而狀態要變成 `approved` 唯一的路徑是 `POST /applications/{id}/approve`，
且該端點要求傳入 `principal_confirmation`（模擬本人簽名/OTP）。
即使 Agent 的 Authorization 裡有 `submit_application` 權限，只要沒經過這一關，送件請求一律回傳 403。
測試 `test_flow.py::test_full_flow_happy_path` 中第 6 步刻意驗證「未確認就送件會被拒絕」。

## 5. Audit Log（如何追溯行動）

每一個關鍵動作（建立授權、蒐證、驗證、草擬、確認、送件、撤銷）都寫入一條稽核紀錄，
每筆紀錄包含「前一筆紀錄雜湊值」與自身內容的 SHA256，形成單向雜湊鏈。
`GET /audit-log/verify` 會重新計算整條鏈，只要有任何一筆被竄改，之後所有雜湊都會對不上，
系統會回報第一個異常發生的位置。這一機制在 `tests/test_flow.py::test_tampered_audit_log_is_detected` 中被直接測試驗證。

## 6. Expiry / Revocation（何時失效、如何撤銷）

`Authorization.expires_at` 讓每一次授權都有天生的截止時間；`POST /authorizations/{id}/revoke`
讓勞工能隨時主動撤銷。無論是自然過期或主動撤銷，`require_active_authorization()` 這個共用檢查
會在**每一個工具呼叫之前**執行，過期或撤銷後的 Agent 對任何動作的呼叫都會立即得到 403，
不存在「撤銷了但 Agent 還能跑完當下這次動作」的灰色地帶。

---

## 目前尚未完全解決的治理落差（Gap）

- **細粒度授權**：目前 scope 是動作層級（能不能蒐證/送件），還沒做到欄位層級（例如「能讀出勤但不能讀對話內容」）。
- **稽核軌跡的外部可信度**：雜湊鏈目前只存在本地資料庫，理論上資料庫管理者仍可整條重建；
  之後可導入外部時間戳服務或上鏈存證，讓「連系統管理者都無法悄悄重建」成立。
- **法律效力**：本作品產出之申請書為輔助草稿，不構成法律意見，正式送出前仍建議諮詢工會或法律扶助資源。
