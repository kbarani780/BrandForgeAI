# BrandForge AI — WhatsApp Business Message Templates

Meta WhatsApp Cloud API requires **pre-approved Utility/Authentication/Marketing templates** whenever initiating a business-to-user message **outside an open 24-hour customer-service conversation window** (i.e., when the Primary Approver has not messaged your WhatsApp Business number in the last 24 hours).

Inside an active 24-hour customer-service window (after the approver replies or taps an interactive button), BrandForge AI can send interactive button messages (`Approve` / `Reject` / `Request Changes`) or free-form text confirmations without a template.

> **Important:** Templates must be submitted in Meta Business Manager (**WhatsApp Manager → Account tools → Message templates**) and approved by Meta before live use. They are **not** approved automatically.

---

## 1. `brandforge_post_approval`
- **Category:** `UTILITY`
- **Language:** `en` (English)
- **When required:** Business-initiated approval request (outside 24h window).
- **Variables:**
  - `{{1}}`: Brand name (e.g., `CareerLaunch`)
  - `{{2}}`: Target platform (e.g., `Instagram`)
  - `{{3}}`: Scheduled time in `Asia/Kolkata` (e.g., `2026-12-20 18:00 IST`)
  - `{{4}}`: Caption preview (truncated safely, no tokens/secrets)
- **Suggested Body Text:**
  ```text
  BrandForge AI — Post Approval Required

  Brand: {{1}}
  Platform: {{2}}
  Scheduled: {{3}}

  Preview:
  {{4}}

  Please review and choose an action below.
  ```
- **Suggested Quick-Reply Buttons (up to 3):**
  1. `Approve`
  2. `Reject`
  3. `Request Changes`

---

## 2. `brandforge_post_approved`
- **Category:** `UTILITY`
- **Language:** `en`
- **When required:** Confirmation if sent outside the 24h window (inside 24h window, a standard text confirmation is sufficient).
- **Variables:**
  - `{{1}}`: Brand name
  - `{{2}}`: Target platform
  - `{{3}}`: Post status after approval (e.g., `approved` or `scheduled`)
- **Suggested Body Text:**
  ```text
  BrandForge AI: The {{2}} post for {{1}} has been approved (status: {{3}}). Publishing will follow the configured schedule and publishing rules.
  ```

---

## 3. `brandforge_post_rejected`
- **Category:** `UTILITY`
- **Language:** `en`
- **When required:** Confirmation if sent outside the 24h window.
- **Variables:**
  - `{{1}}`: Brand name
  - `{{2}}`: Target platform
- **Suggested Body Text:**
  ```text
  BrandForge AI: The {{2}} post for {{1}} was rejected and will not be published.
  ```

---

## 4. `brandforge_post_changes_requested`
- **Category:** `UTILITY`
- **Language:** `en`
- **When required:** Confirmation if sent outside the 24h window.
- **Variables:**
  - `{{1}}`: Brand name
  - `{{2}}`: Target platform
  - `{{3}}`: Requested changes note
- **Suggested Body Text:**
  ```text
  BrandForge AI: Changes were requested for the {{2}} post on {{1}}.
  Note: {{3}}
  ```
